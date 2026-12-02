"""App database (SQLite): accounts, households, members, relations, invites.

The household roster lives here (not in Supermemory): memory facts are tagged with these ids, so
identity must be exact. A member is either a user (member id == user id) or someone without an
account (e.g. a child). Relations are per speaker: what `speaker_id` calls `member_id`.
"""

import sqlite3
import threading
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "app.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS households (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS members (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL REFERENCES households(id),
    name TEXT NOT NULL,
    user_id TEXT UNIQUE REFERENCES users(id),      -- NULL: member without an account
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS members_household ON members(household_id);
CREATE TABLE IF NOT EXISTS relations (
    speaker_id TEXT NOT NULL REFERENCES members(id),
    member_id TEXT NOT NULL REFERENCES members(id),
    relation TEXT NOT NULL,
    PRIMARY KEY (speaker_id, member_id)
);
CREATE TABLE IF NOT EXISTS invites (
    code TEXT PRIMARY KEY,
    household_id TEXT NOT NULL REFERENCES households(id),
    created_by TEXT NOT NULL REFERENCES users(id),
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    used_by TEXT REFERENCES users(id),
    used_at REAL,
    relation TEXT                                  -- what the creator calls the invitee ("wife"); optional
);
"""


class Database:
    """One connection shared across threads (web requests), serialized by a lock."""

    def __init__(self, path: Path = DEFAULT_DB):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            # migration: databases created before invites carried a relationship
            if "relation" not in {r[1] for r in self.conn.execute("PRAGMA table_info(invites)")}:
                self.conn.execute("ALTER TABLE invites ADD COLUMN relation TEXT")
                self.conn.commit()

    def one(self, sql: str, args: tuple = ()) -> sqlite3.Row | None:
        with self.lock:
            return self.conn.execute(sql, args).fetchone()

    def all(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def transaction(self):
        """`with db.transaction() as c:` runs statements atomically."""
        return _Tx(self)


class _Tx:
    def __init__(self, db: Database):
        self.db = db

    def __enter__(self) -> sqlite3.Connection:
        self.db.lock.acquire()
        self.db.conn.execute("BEGIN")
        return self.db.conn

    def __exit__(self, exc_type, exc, tb):
        try:
            self.db.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            self.db.lock.release()
        return False
