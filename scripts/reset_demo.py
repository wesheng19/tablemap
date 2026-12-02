"""Reset the demo to a clean slate, so sign-up, invite codes and memory can be shown from nothing.

1. Shows what will be removed and asks for confirmation (skip with --yes).
2. Backs up the app database to data/backups/.
3. Deletes every user's and household's documents in Supermemory (retrying documents that are
   still being processed, which can't be deleted yet).
4. Empties the account tables (users, households, members, relations, invites) in place, so a
   running server keeps working: anyone signed in just gets the sign-in screen again.

The place cache (data/cache.sqlite) and eval results are kept. Don't run scripts/seed_demo.py
afterwards if you want to show sign-up and the invite code live.

Usage: uv run python -m scripts.reset_demo [--yes]
"""

import argparse
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

from geo_agent.auth.db import DEFAULT_DB
from geo_agent.context.memory import MemoryStore, household_ns, personal_ns

BACKUPS = DEFAULT_DB.parent / "backups"
TABLES = ["relations", "invites", "members", "users", "households"]   # children before parents


def plan(db_path: Path) -> dict:
    """What a reset would remove: usernames, household ids, and the memory namespaces to clear."""
    if not db_path.exists():
        return {"users": [], "households": [], "namespaces": []}
    con = sqlite3.connect(db_path)
    try:
        users = con.execute("SELECT id, username FROM users ORDER BY created_at").fetchall()
        households = [h for (h,) in con.execute("SELECT id FROM households")]
    finally:
        con.close()
    namespaces = [personal_ns(uid) for uid, _ in users] + [household_ns(h) for h in households]
    return {"users": users, "households": households, "namespaces": namespaces}


def backup(db_path: Path, backups: Path = BACKUPS) -> Path:
    backups.mkdir(parents=True, exist_ok=True)
    dest = backups / f"app-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    src, dst = sqlite3.connect(db_path), sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        src.close(), dst.close()
    return dest


def clear_memory(store: MemoryStore, namespaces: list[str], wait_s: float = 60, pause_s: float = 3) -> dict[str, int]:
    """Delete every document in each namespace. Returns how many were deleted per namespace."""
    deleted = {}
    for ns in namespaces:
        ids = store.list_document_ids(ns)
        count, deadline = 0, time.time() + wait_s
        for i in range(0, len(ids), 100):
            batch = ids[i:i + 100]
            while True:
                try:
                    store.delete(ns, batch)
                    count += len(batch)
                    break
                except Exception as e:  # noqa: BLE001 - e.g. "Document is still processing"
                    if time.time() > deadline:
                        raise RuntimeError(f"couldn't delete documents in {ns}: {e}") from None
                    time.sleep(pause_s)
        deleted[ns] = count
    return deleted


def clear_accounts(db_path: Path) -> None:
    con = sqlite3.connect(db_path)
    try:
        with con:
            con.execute("PRAGMA foreign_keys = ON")
            for t in TABLES:
                con.execute(f"DELETE FROM {t}")
    finally:
        con.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    a = ap.parse_args()

    p = plan(DEFAULT_DB)
    if not p["users"] and not p["households"]:
        print("Nothing to reset: no accounts in", DEFAULT_DB)
        return
    print("This will remove:")
    print(f"  accounts:   {', '.join(name for _, name in p['users']) or 'none'}")
    print(f"  households: {len(p['households'])}")
    print(f"  memory in Supermemory for {len(p['namespaces'])} namespaces (personal and household)")
    if not a.yes and input("Continue? [y/N] ").strip().lower() != "y":
        sys.exit("Cancelled. Nothing changed.")

    from geo_agent.context.memory import SupermemoryStore   # needs SUPERMEMORY_API_KEY only when actually resetting
    dest = backup(DEFAULT_DB)
    print(f"Backed up the app database to {dest}")
    deleted = clear_memory(SupermemoryStore(), p["namespaces"])
    print(f"Deleted {sum(deleted.values())} memory documents")
    clear_accounts(DEFAULT_DB)
    print("Cleared accounts, households, relationships and invite codes.")
    print("\nNext: open http://localhost:8000, sign up as Jay, create an invite code in Household,"
          "\nthen sign up as Christina with that code in a private window.")


if __name__ == "__main__":
    main()
