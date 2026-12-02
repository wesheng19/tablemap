"""Accounts, sessions, households and invites."""

import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from geo_agent.auth.db import Database
from geo_agent.auth.passwords import hash_password, verify_password
from geo_agent.auth.service import MAX_FAILURES, AuthError, AuthService
from geo_agent.web.server import create_app

PW = "correct horse battery"


@pytest.fixture
def auth(tmp_path):
    return AuthService(Database(tmp_path / "app.sqlite"))


# ---------- passwords ----------

def test_password_hash_roundtrip_and_salt():
    h = hash_password(PW)
    assert verify_password(PW, h) and not verify_password("wrong password", h)
    assert h != hash_password(PW) and PW not in h
    assert not verify_password(PW, "garbage")


# ---------- accounts ----------

def test_signup_validates_input(auth):
    for args in [("ab", PW, "A"), ("alice", "short", "A"), ("alice", PW, ""), ("bad name!", PW, "A")]:
        with pytest.raises(AuthError):
            auth.signup(*args)


def test_usernames_are_unique_ignoring_case(auth):
    auth.signup("Alice", PW, "Alice")
    with pytest.raises(AuthError) as e:
        auth.signup("alice", PW, "Other")
    assert e.value.status == 409


def test_signup_creates_a_household_of_one(auth):
    u = auth.signup("alice", PW, "Alice")
    hh = auth.household_for(u.id)
    assert hh.name == "Alice's household" and [m.id for m in hh.members] == [u.id]


def test_login_has_one_message_for_bad_username_or_password(auth):
    auth.signup("alice", PW, "Alice")
    assert auth.login("alice", PW).username == "alice"
    msgs = set()
    for name, pw in [("alice", "wrong password"), ("nobody", PW)]:
        with pytest.raises(AuthError) as e:
            auth.login(name, pw, client="other")
        msgs.add((e.value.status, e.value.message))
    assert msgs == {(401, "Invalid username or password.")}


def test_repeated_failures_are_slowed_down(auth):
    auth.signup("alice", PW, "Alice")
    for _ in range(MAX_FAILURES):
        with pytest.raises(AuthError):
            auth.login("alice", "wrong password")
    with pytest.raises(AuthError) as e:
        auth.login("alice", PW)          # even the right password, for a while
    assert e.value.status == 429


# ---------- households ----------

def test_invite_code_joins_a_household_once(auth):
    a = auth.signup("alice", PW, "Alice")
    code = auth.create_invite(a)["code"]
    b = auth.signup("bob", PW, "Bob", invite_code=code.lower())   # codes are case-insensitive
    assert b.household_id == a.household_id
    with pytest.raises(AuthError):
        auth.signup("carol", PW, "Carol", invite_code=code)        # single use


def test_expired_invite_is_rejected(auth):
    a = auth.signup("alice", PW, "Alice")
    code = auth.create_invite(a)["code"]
    with auth.db.transaction() as c:
        c.execute("UPDATE invites SET expires_at = ? WHERE code = ?", (time.time() - 1, code))
    with pytest.raises(AuthError):
        auth.signup("bob", PW, "Bob", invite_code=code)


def test_joining_later_moves_the_user_and_removes_an_empty_household(auth):
    a = auth.signup("alice", PW, "Alice")
    b = auth.signup("bob", PW, "Bob")
    old = b.household_id
    b = auth.join(b, auth.create_invite(a)["code"])
    assert b.household_id == a.household_id
    assert auth.db.one("SELECT 1 FROM households WHERE id = ?", (old,)) is None


def test_relations_are_per_speaker_and_members_can_lack_accounts(auth):
    a = auth.signup("alice", PW, "Alice")
    b = auth.signup("bob", PW, "Bob", invite_code=auth.create_invite(a)["code"])
    auth.set_relation(a, b.id, "Husband")
    auth.set_relation(b, a.id, "wife")
    kid = auth.add_member(a, "Kai", "daughter")
    hh = auth.household_for(a.id)
    assert [m.id for m in hh.find(a.id, "my husband")] == [b.id]
    assert [m.id for m in hh.find(b.id, "my wife")] == [a.id]
    assert [m.id for m in hh.find(a.id, "our daughter")] == [kid]
    assert hh.member(kid).is_user is False


def test_cannot_touch_another_households_members(auth):
    a = auth.signup("alice", PW, "Alice")
    other = auth.signup("eve", PW, "Eve")
    with pytest.raises(AuthError) as e:
        auth.set_relation(a, other.id, "friend")
    assert e.value.status == 404


# ---------- HTTP: sessions ----------

@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "app.sqlite", session_secret="test-secret"))


def test_api_requires_a_session(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/specs").status_code == 401
    assert client.post("/api/find", json={}).status_code == 401


def test_signup_signs_in_with_an_httponly_cookie_and_logout_ends_it(client):
    r = client.post("/api/auth/signup", json={"username": "alice", "password": PW, "display_name": "Alice"})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    me = client.get("/api/auth/me").json()
    assert me["user"]["username"] == "alice" and me["household"]["members"][0]["is_me"]
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401


def test_tampered_cookie_is_rejected(client):
    client.post("/api/auth/signup", json={"username": "alice", "password": PW, "display_name": "Alice"})
    value = client.cookies.get("geo_session")
    client.cookies.set("geo_session", value[:-4] + "AAAA")
    assert client.get("/api/auth/me").status_code == 401


def test_identity_never_comes_from_the_body(client, tmp_path):
    client.post("/api/auth/signup", json={"username": "alice", "password": PW, "display_name": "Alice"})
    other = TestClient(client.app)
    other.post("/api/auth/signup", json={"username": "bob", "password": PW, "display_name": "Bob"})
    bob_id = other.get("/api/auth/me").json()["user"]["id"]
    # alice tries to act as bob: the body's user id is ignored, the cookie decides
    r = client.put("/api/household/relations", json={"member_id": bob_id, "relation": "x", "user_id": bob_id})
    assert r.status_code == 404
    assert client.get("/api/auth/me").json()["user"]["username"] == "alice"


def test_invite_flow_over_http(client):
    client.post("/api/auth/signup", json={"username": "alice", "password": PW, "display_name": "Alice"})
    code = client.post("/api/household/invites").json()["code"]
    bob = TestClient(client.app)
    r = bob.post("/api/auth/signup", json={"username": "bob", "password": PW, "display_name": "Bob", "invite_code": code})
    assert len(r.json()["household"]["members"]) == 2
    assert bob.post("/api/auth/login", json={"username": "bob", "password": "nope nope"}).status_code == 401


# ---------- invites that carry a relationship ----------

def test_invite_for_my_wife_sets_both_sides(auth):
    jay = auth.signup("jay", PW, "Jay")
    inv = auth.create_invite(jay, "Wife")
    assert (inv["relation"], inv["reverse"]) == ("wife", "husband")
    christina = auth.signup("christina", PW, "Christina", invite_code=inv["code"])
    hh = auth.household_for(jay.id)
    assert [m.id for m in hh.find(jay.id, "my wife")] == [christina.id]
    assert [m.id for m in hh.find(christina.id, "my husband")] == [jay.id]


def test_ambiguous_relationship_sets_only_the_creators_side(auth):
    mom = auth.signup("mom", PW, "Mom")
    kid = auth.signup("kid", PW, "Kid", invite_code=auth.create_invite(mom, "daughter")["code"])
    hh = auth.household_for(mom.id)
    assert [m.id for m in hh.find(mom.id, "my daughter")] == [kid.id]
    assert hh.member(mom.id).relations == {}          # the kid sets "mom"/"dad" herself


def test_joining_later_with_a_code_applies_the_relationship(auth):
    jay = auth.signup("jay", PW, "Jay")
    christina = auth.signup("christina", PW, "Christina")       # her own household first
    christina = auth.join(christina, auth.create_invite(jay, "wife")["code"])
    hh = auth.household_for(jay.id)
    assert [m.id for m in hh.find(christina.id, "my husband")] == [jay.id]


def test_invite_without_a_relationship_sets_none(auth):
    jay = auth.signup("jay", PW, "Jay")
    auth.signup("christina", PW, "Christina", invite_code=auth.create_invite(jay)["code"])
    assert all(m.relations == {} for m in auth.household_for(jay.id).members)


def test_existing_databases_get_the_new_column(tmp_path):
    path = tmp_path / "old.sqlite"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE invites (code TEXT PRIMARY KEY, household_id TEXT, created_by TEXT, created_at REAL, "
                "expires_at REAL, used_by TEXT, used_at REAL)")
    con.commit(); con.close()
    db = Database(path)
    assert "relation" in {r[1] for r in db.conn.execute("PRAGMA table_info(invites)")}


def test_invite_relationship_over_http(client):
    client.post("/api/auth/signup", json={"username": "jay", "password": PW, "display_name": "Jay"})
    inv = client.post("/api/household/invites", json={"relation": "wife"}).json()
    assert inv["reverse"] == "husband"
    christina = TestClient(client.app)
    me = christina.post("/api/auth/signup", json={"username": "christina", "password": PW, "display_name": "Christina",
                                                  "invite_code": inv["code"]}).json()
    assert [m["relation"] for m in me["household"]["members"] if not m["is_me"]] == ["husband"]
    assert client.post("/api/household/invites").status_code == 200        # still works without a body
