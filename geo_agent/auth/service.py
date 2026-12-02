"""Accounts and households (DESIGN.md cross-cutting: identity and sign-in).

- Sign-up creates a household of one, or joins one with an invite code.
- Sign-in: one generic error message, repeated failures are slowed down, and a wrong username costs
  as much time as a wrong password.
- Invite codes: single use, expire after 7 days.
- `household_for(user_id)` builds the roster the agent uses (context.roster.Household).
"""

import re
import secrets
import time
from collections import defaultdict, deque

from pydantic import BaseModel

from ..context.roster import Household, Member
from .db import Database
from .passwords import DUMMY_HASH, hash_password, verify_password

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,32}$")
MIN_PASSWORD, MAX_PASSWORD = 8, 128
INVITE_TTL = 7 * 86400
INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0/O/1/I
MAX_FAILURES, FAILURE_WINDOW = 5, 15 * 60
# The reverse of a relationship, only where it's unambiguous. "daughter" could be "mom" or "dad"
# from the other side, so the new member sets those themselves.
RECIPROCAL = {"wife": "husband", "husband": "wife", "spouse": "spouse", "partner": "partner",
              "friend": "friend", "roommate": "roommate"}


class AuthError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


class User(BaseModel):
    id: str
    username: str
    display_name: str
    household_id: str


class AuthService:
    def __init__(self, db: Database):
        self.db = db
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    # ---------- accounts ----------

    def signup(self, username: str, password: str, display_name: str, invite_code: str | None = None) -> User:
        username, display_name = username.strip(), display_name.strip()
        if not USERNAME_RE.match(username):
            raise AuthError("Username must be 3-32 characters: letters, digits, _ . -")
        if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
            raise AuthError(f"Password must be {MIN_PASSWORD}-{MAX_PASSWORD} characters.")
        if not 1 <= len(display_name) <= 40:
            raise AuthError("Display name must be 1-40 characters.")
        if self.db.one("SELECT 1 FROM users WHERE username = ?", (username,)):
            raise AuthError("That username is taken.", 409)

        uid, now = f"u_{secrets.token_hex(6)}", time.time()
        pw_hash = hash_password(password)
        with self.db.transaction() as c:
            c.execute("INSERT INTO users VALUES (?, ?, ?, ?, ?)", (uid, username, display_name, pw_hash, now))
            invite = self._use_invite(c, invite_code, uid, now) if invite_code else None
            if invite:
                hid = invite["household_id"]
            else:
                hid = f"h_{secrets.token_hex(6)}"
                c.execute("INSERT INTO households VALUES (?, ?, ?)", (hid, f"{display_name}'s household", now))
            c.execute("INSERT INTO members VALUES (?, ?, ?, ?, ?)", (uid, hid, display_name, uid, now))
            if invite:
                self._apply_invite_relation(c, invite, uid)
        return self.user(uid)

    def login(self, username: str, password: str, client: str = "") -> User:
        keys = [f"user:{username.strip().lower()}", f"client:{client}"]
        now = time.time()
        for k in keys:
            q = self._failures[k]
            while q and now - q[0] > FAILURE_WINDOW:
                q.popleft()
            if len(q) >= MAX_FAILURES:
                raise AuthError("Too many failed sign-in attempts. Try again in a few minutes.", 429)
        row = self.db.one("SELECT id, password_hash FROM users WHERE username = ?", (username.strip(),))
        ok = verify_password(password, row["password_hash"] if row else DUMMY_HASH)
        if not (row and ok):
            for k in keys:
                self._failures[k].append(now)
            raise AuthError("Invalid username or password.", 401)
        for k in keys:
            self._failures.pop(k, None)
        return self.user(row["id"])

    def user(self, uid: str) -> User | None:
        row = self.db.one(
            "SELECT u.id, u.username, u.display_name, m.household_id FROM users u JOIN members m ON m.user_id = u.id WHERE u.id = ?",
            (uid,))
        return User(**dict(row)) if row else None

    # ---------- households ----------

    def create_invite(self, user: User, relation: str | None = None) -> dict:
        """A single-use code. `relation` is what the creator calls the person invited ("wife"):
        set for both sides when they join (the reverse only where it's unambiguous)."""
        rel = _clean_relation(relation) if relation and relation.strip() else None
        code = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(8))
        now = time.time()
        with self.db.transaction() as c:
            c.execute("INSERT INTO invites (code, household_id, created_by, created_at, expires_at, relation) "
                      "VALUES (?, ?, ?, ?, ?, ?)", (code, user.household_id, user.id, now, now + INVITE_TTL, rel))
        return {"code": code, "expires_at": now + INVITE_TTL, "relation": rel, "reverse": RECIPROCAL.get(rel or "")}

    def join(self, user: User, invite_code: str) -> User:
        now = time.time()
        with self.db.transaction() as c:
            invite = self._use_invite(c, invite_code, user.id, now)
            hid = invite["household_id"]
            if hid == user.household_id:
                raise AuthError("You're already in that household.")
            old = user.household_id
            c.execute("DELETE FROM relations WHERE speaker_id = ? OR member_id = ?", (user.id, user.id))
            c.execute("UPDATE members SET household_id = ? WHERE id = ?", (hid, user.id))
            self._apply_invite_relation(c, invite, user.id)
            # an old household with nobody who has an account left is removed
            if not c.execute("SELECT 1 FROM members WHERE household_id = ? AND user_id IS NOT NULL", (old,)).fetchone():
                ids = [r[0] for r in c.execute("SELECT id FROM members WHERE household_id = ?", (old,))]
                for mid in ids:
                    c.execute("DELETE FROM relations WHERE speaker_id = ? OR member_id = ?", (mid, mid))
                c.execute("DELETE FROM members WHERE household_id = ?", (old,))
                c.execute("DELETE FROM invites WHERE household_id = ?", (old,))
                c.execute("DELETE FROM households WHERE id = ?", (old,))
        return self.user(user.id)

    def add_member(self, user: User, name: str, relation: str | None = None) -> str:
        """A household member without an account (e.g. a child)."""
        name = name.strip()
        if not 1 <= len(name) <= 40:
            raise AuthError("Name must be 1-40 characters.")
        mid = f"m_{secrets.token_hex(6)}"
        with self.db.transaction() as c:
            c.execute("INSERT INTO members VALUES (?, ?, ?, NULL, ?)", (mid, user.household_id, name, time.time()))
            if relation:
                c.execute("INSERT INTO relations VALUES (?, ?, ?)", (user.id, mid, relation.strip().lower()))
        return mid

    def set_relation(self, user: User, member_id: str, relation: str) -> None:
        """What this user calls another member ("wife", "daughter")."""
        row = self.db.one("SELECT household_id FROM members WHERE id = ?", (member_id,))
        if not row or row["household_id"] != user.household_id or member_id == user.id:
            raise AuthError("No such member in your household.", 404)
        relation = _clean_relation(relation)
        with self.db.transaction() as c:
            c.execute("INSERT OR REPLACE INTO relations VALUES (?, ?, ?)", (user.id, member_id, relation))

    def household_for(self, user_id: str) -> Household:
        """The roster the agent uses for this user's household."""
        u = self.user(user_id)
        if u is None:
            raise AuthError("No such user.", 404)
        h = self.db.one("SELECT id, name FROM households WHERE id = ?", (u.household_id,))
        members = self.db.all("SELECT id, name, user_id FROM members WHERE household_id = ? ORDER BY created_at", (u.household_id,))
        rels = self.db.all("SELECT r.speaker_id, r.member_id, r.relation FROM relations r JOIN members m ON m.id = r.member_id "
                           "WHERE m.household_id = ?", (u.household_id,))
        by_member: dict[str, dict[str, str]] = defaultdict(dict)
        for r in rels:
            by_member[r["member_id"]][r["speaker_id"]] = r["relation"]
        return Household(id=h["id"], name=h["name"], members=[
            Member(id=m["id"], name=m["name"], is_user=m["user_id"] is not None, relations=by_member.get(m["id"], {}))
            for m in members])

    # ---------- internals ----------

    def _use_invite(self, c, code: str, uid: str, now: float):
        code = code.strip().upper()
        row = c.execute("SELECT household_id, expires_at, used_by, created_by, relation FROM invites WHERE code = ?",
                        (code,)).fetchone()
        if not row or row["used_by"] or row["expires_at"] < now:
            raise AuthError("That invite code is invalid or expired.")
        c.execute("UPDATE invites SET used_by = ?, used_at = ? WHERE code = ?", (uid, now, code))
        return row

    def _apply_invite_relation(self, c, invite, uid: str) -> None:
        """Creator -> new member from the invite; new member -> creator only if unambiguous."""
        rel, creator = invite["relation"], invite["created_by"]
        if not rel:
            return
        row = c.execute("SELECT household_id FROM members WHERE id = ?", (creator,)).fetchone()
        if not row or row["household_id"] != invite["household_id"]:
            return  # the creator has since left that household
        c.execute("INSERT OR REPLACE INTO relations VALUES (?, ?, ?)", (creator, uid, rel))
        if rel in RECIPROCAL:
            c.execute("INSERT OR REPLACE INTO relations VALUES (?, ?, ?)", (uid, creator, RECIPROCAL[rel]))


def _clean_relation(relation: str) -> str:
    relation = relation.strip().lower()
    if not 1 <= len(relation) <= 30:
        raise AuthError("Relation must be 1-30 characters.")
    return relation
