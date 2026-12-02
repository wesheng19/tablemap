"""Chat with the agent in the terminal (build step 2: see the agent think, no UI in the way).

  uv run python -m geo_agent.agent.cli --username jay [--variant C] [--at 37.6003,-122.3867] [--memory local]
  uv run python -m geo_agent.agent.cli --user user_a ...   (test roster in household/roster.json)

Commands: /state (working state), /undo <memory id>, /quit. The last map is saved to
data/last_map.json; traces go to data/traces/<session>.jsonl.
"""

import argparse
import json
from pathlib import Path

from ..auth.db import Database
from ..auth.service import AuthService
from ..context.memory import InMemoryStore, SupermemoryStore
from ..context.roster import load_household
from .loop import Agent

DIM, BOLD, PURPLE, RESET = "\033[2m", "\033[1m", "\033[35m", "\033[0m"
LAST_MAP = Path(__file__).resolve().parents[2] / "data" / "last_map.json"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--username", help="an account in the app database (local dev tool: no password asked)")
    ap.add_argument("--user", default="user_a", help="a member id in the test roster (household/roster.json)")
    ap.add_argument("--variant", choices=["A", "B", "C"])
    ap.add_argument("--at", help="current location as lat,lon (default: not shared)")
    ap.add_argument("--memory", choices=["supermemory", "local"], default="supermemory")
    a = ap.parse_args()

    if a.username:
        db = Database()
        row = db.one("SELECT id FROM users WHERE username = ?", (a.username,))
        if row is None:
            raise SystemExit(f"No account '{a.username}'. Sign up in the app or run scripts.seed_demo.")
        a.user, household = row["id"], AuthService(db).household_for(row["id"])
    else:
        household = load_household()
    store = SupermemoryStore() if a.memory == "supermemory" else InMemoryStore()
    agent = Agent(household, store, variant=a.variant)
    rt = agent.new_session(a.user)
    location = tuple(float(x) for x in a.at.split(",")) if a.at else None
    me = household.member(a.user)
    print(f"{BOLD}Chatting as {me.name} ({a.user}){RESET} · variant {rt.variant} · prompt {rt.system.version} · "
          f"memory {a.memory} · location {'shared' if location else 'not shared'}")
    print(f"{DIM}trace: {rt.tracer.path}{RESET}\n")

    try:
        while True:
            try:
                msg = input(f"{BOLD}you>{RESET} ").strip()
            except EOFError:
                break
            if not msg:
                continue
            if msg in ("/quit", "/exit"):
                break
            if msg == "/state":
                print(json.dumps(rt.session.state.model_dump(mode="json", exclude_defaults=True), indent=1)[:3000])
                continue
            if msg.startswith("/undo "):
                agent.finish(rt)
                print("undone" if rt.session.forget(store, msg.split(maxsplit=1)[1]) else "no such memory in this session")
                continue

            res = agent.run_turn(rt, msg, location, on_progress=lambda p: print(f"{DIM}  · {p}{RESET}"))
            print(f"\n{BOLD}agent>{RESET} {res.reply}\n")
            for c in res.chips:
                label = "Shared with family" if c.scope == "household" else "Remembered"
                print(f"  {PURPLE}[{label}] {c.about}: “{c.text}” · /undo {c.doc_id}{RESET}")
            if res.map:
                LAST_MAP.write_text(res.map.model_dump_json())
                for p in res.map.picks:
                    print(f"  {BOLD}{p.rank}. {p.candidate.name}{RESET} {DIM}({'/'.join(p.candidate.cuisines)}, {p.candidate.distance_m[0]} m){RESET}")
                    for r in p.reasons:
                        print(f"     - {r.text}")
                        for c in r.citations:
                            print(f"       {PURPLE}because {c.who}: “{c.text}” ({c.scope}){RESET}")
                if res.map.excluded:
                    print(f"  {DIM}excluded: " + "; ".join(f"{e.name} ({e.reason})" for e in res.map.excluded) + RESET)
            for w in res.warnings:
                print(f"  ! {w}")
            print(f"{DIM}  [{res.stats['model_calls']} model calls · {res.stats['tokens']} tokens · {res.stats['ms'] / 1000:.1f}s"
                  f"{' · cut short: ' + res.cut_short if res.cut_short else ''}]{RESET}\n")
    finally:
        agent.finish(rt)


if __name__ == "__main__":
    main()
