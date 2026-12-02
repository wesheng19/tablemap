"""Create the demo household: Jay and Christina, sharing one household.

The password comes from DEMO_PASSWORD in .env (never from code or git). Safe to run again: existing
accounts are left as they are. Relations ("wife", "husband", ...) can be set later in the app.

Usage: uv run python -m scripts.seed_demo
"""

import os
import sys

from dotenv import load_dotenv

from geo_agent.auth.db import Database
from geo_agent.auth.service import AuthService

load_dotenv()
password = os.environ.get("DEMO_PASSWORD", "")
if len(password) < 8:
    sys.exit("Set DEMO_PASSWORD (at least 8 characters) in .env first.")

db = Database()
auth = AuthService(db)


def existing(username):
    row = db.one("SELECT id FROM users WHERE username = ?", (username,))
    return auth.user(row["id"]) if row else None


jay = existing("jay") or auth.signup("jay", password, "Jay")
christina = existing("christina")
if christina is None:
    code = auth.create_invite(jay)["code"]
    christina = auth.signup("christina", password, "Christina", invite_code=code)
with db.transaction() as c:
    c.execute("UPDATE households SET name = 'Demo family' WHERE id = ?", (jay.household_id,))

hh = auth.household_for(jay.id)
print(f"Household '{hh.name}' ({hh.id}): " + ", ".join(f"{m.name} ({m.id})" for m in hh.members))
if christina.household_id != jay.household_id:
    print("Note: christina is in a different household than jay.")
