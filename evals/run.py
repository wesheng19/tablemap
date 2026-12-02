"""Run the evals: cases x variants x repetitions, in parallel, then write a report.

  uv run python -m evals.run                         # all cases, variants A,B,C, 3 reps
  uv run python -m evals.run --variants C --reps 1   # quick
  uv run python -m evals.run --cases 05,08 --no-judge

Search is replayed from evals/snapshots (only the model varies); cases marked `live` use the real
Geoapify. Memory is in-process per run. Results: evals/results/<timestamp>/report.md, results.json,
and traces/.
"""

import argparse
import json
import statistics
import sys
import threading
import time
import traceback
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import yaml

from geo_agent.agent.llm import LLMError, make_llm
from geo_agent.agent.loop import Agent
from geo_agent.agent.prompt import build_system_prompt
from geo_agent.agent.trace import Tracer
from geo_agent.context.memory import Fact, InMemoryStore, save_conversation, write_fact
from geo_agent.context.roster import Household, load_household
from geo_agent.geo.geoapify import Geoapify
from geo_agent.search.find import find_restaurants

from .graders import Grade, TurnObs, grade_turn
from .judge import judge
from .replay import ReplayGeoapify

ROOT = Path(__file__).resolve().parent
CASES = ROOT / "cases"
RESULTS = ROOT / "results"
DATA_LIMITS = ("The place data (OpenStreetMap) has no ratings, and rarely has price, diet or spice information; "
               "cuisine is tagged only broadly.")


def load_cases(only: list[str] | None, live: bool) -> list[dict]:
    out = []
    for f in sorted(CASES.glob("*.yaml")):
        c = yaml.safe_load(f.read_text())
        c["id"] = f.stem
        if only and not any(f.stem.startswith(o) for o in only):
            continue
        if c.get("live") and not live:
            continue
        out.append(c)
    return out


def run_one(case: dict, variant: str, rep: int, llm, replay: Geoapify, live_geo, outdir: Path, use_judge: bool) -> dict:
    household = Household.model_validate(case["roster"]) if case.get("roster") else load_household()
    store = InMemoryStore()
    for m in case.get("memories", []):
        fact = Fact(text=m["text"], scope=m["scope"], about_member=m["member"], kind=m["kind"], key=m.get("key"), value=m.get("value"))
        write_fact(store, fact, user_id=m["member"], household_id=household.id)
    for i, c in enumerate(case.get("conversations", [])):   # past chats, saved as the app saves them
        save_conversation(store, c["member"], f"past{i}", c["text"])
    geo = live_geo() if case.get("live") else replay
    finds: list = []

    def find_fn(spec):
        result = find_restaurants(spec, geo)
        finds.append((spec, result))
        return result

    agent = Agent(household, store, llm=llm, variant=variant, geo=geo, find_fn=find_fn,
                  tracer_factory=lambda sid, meta: Tracer(sid, {**meta, "case": case["id"], "rep": rep}, directory=outdir / "traces"))
    user = case.get("user", "user_a")
    rt = agent.new_session(user)
    location = tuple(case["location"]) if case.get("location") else None
    memory_context = "; ".join(f"{m['member']}: {m['text']}" for m in case.get("memories", []) if m["kind"] == "constraint") or "none"

    g, turns, prev = Grade(), [], None
    for turn in case["turns"]:
        finds.clear()
        n_before = len(rt.session.transcript)
        facts_before = {f.doc_id for f in rt.session.state.facts}
        try:
            res = agent.run_turn(rt, turn["say"], location)
            agent.finish(rt)
        except Exception as e:  # noqa: BLE001
            g.add("run: turn completed", "behavior", False, f"{type(e).__name__}: {e}")
            turns.append({"say": turn["say"], "crash": traceback.format_exc(limit=3)})
            break
        new = rt.session.transcript[n_before:]
        calls, names_by_id = [], {}
        for m in new:
            for tc in m.get("tool_calls") or []:
                names_by_id[tc["id"]] = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                calls.append((tc["function"]["name"], args))
        errors = []
        for m in new:
            if m.get("role") == "tool":
                try:
                    body = json.loads(m["content"])
                except json.JSONDecodeError:
                    continue
                if isinstance(body, dict) and "error" in body:
                    errors.append((names_by_id.get(m["tool_call_id"], "?"), body["error"]))
        obs = TurnObs(message=turn["say"], reply=res.reply, finds=list(finds), tool_calls=calls, tool_errors=errors,
                      remembered=[f for f in rt.session.state.facts if f.doc_id not in facts_before],
                      map=res.map, stats=res.stats, cut_short=res.cut_short)
        expect = turn.get("expect") or {}
        n_checks = len(g.checks)
        if expect:
            grade_turn(expect, obs, prev, g)
            items = (expect.get("reply") or {}).get("judge") or []
            if items and use_judge:
                try:
                    verdicts = judge(items, turn["say"], res.reply, f"Household constraints in memory: {memory_context}. {DATA_LIMITS}")
                    for item, v in verdicts.items():
                        g.add(f"judge: {item}", "behavior", v["pass"], v["reason"])
                except Exception as e:  # noqa: BLE001
                    g.add("judge: ran", "behavior", False, f"{type(e).__name__}: {e}")
        turns.append({"say": turn["say"], "reply": res.reply, "tools": [n for n, _ in calls], "tool_errors": errors,
                      "cut_short": res.cut_short, "stats": res.stats, "graded": bool(expect),
                      "checks": [c.__dict__ for c in g.checks[n_checks:]],
                      "spec": obs.spec.model_dump(mode="json", exclude_defaults=True) if obs.spec else None,
                      "remembered": [f.model_dump() for f in obs.remembered],
                      "picks": [p.candidate.name for p in res.map.picks] if res.map else None})
        prev = obs

    # a turn that couldn't reach the model says nothing about the agent: count it apart, not as a failure
    infra = any(t.get("cut_short") == "llm_error" for t in turns)
    return {"case": case["id"], "category": case["category"], "variant": variant, "rep": rep, "passed": g.passed, "infra_error": infra,
            "checks": [c.__dict__ for c in g.checks], "hard_required": g.hard_required, "hard_found": g.hard_found,
            "hard_invented": g.hard_invented, "turns": turns}


# ---------- report ----------

def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "–"


def report(all_results: list[dict], meta: dict) -> str:
    lost = [r for r in all_results if r.get("infra_error")]
    results = [r for r in all_results if not r.get("infra_error")]
    if not results:
        return f"# Eval report {meta['started']}\n\nNo usable runs: all {len(lost)} lost to model errors (unreachable).\n"
    variants = sorted({r["variant"] for r in results})
    by_v = {v: [r for r in results if r["variant"] == v] for v in variants}
    L = [f"# Eval report {meta['started']}", "",
         f"Variants {', '.join(variants)} · {meta['reps']} reps · {meta['cases']} cases · model {meta['model']} · "
         f"prompt versions {meta['prompt_versions']} · {meta['minutes']:.1f} min", "",
         "## Summary", "",
         "| | " + " | ".join(variants) + " |", "|---|" + "---|" * len(variants)]

    def row(label, fn):
        L.append(f"| {label} | " + " | ".join(fn(by_v[v]) for v in variants) + " |")

    row("Runs lost to model errors (excluded)", lambda rs, lost=lost: str(sum(1 for r in lost if r["variant"] == rs[0]["variant"])))
    row("**Cases passed** (all checks)", lambda rs: f"{pct(sum(r['passed'] for r in rs), len(rs))} ({sum(r['passed'] for r in rs)}/{len(rs)})")
    row("**Hard-constraint recall** (in searches)", lambda rs: f"{pct(sum(r['hard_found'] for r in rs), sum(r['hard_required'] for r in rs))} "
                                                 f"({sum(r['hard_found'] for r in rs)}/{sum(r['hard_required'] for r in rs)})")
    row("Invented hard constraints", lambda rs: str(sum(r["hard_invented"] for r in rs)))
    for layer in ("spec", "behavior", "memory"):
        row(f"{layer.capitalize()} checks passed", lambda rs, layer=layer: pct(
            sum(c["passed"] for r in rs for c in r["checks"] if c["layer"] == layer),
            sum(1 for r in rs for c in r["checks"] if c["layer"] == layer)))
    turns = lambda rs: [t for r in rs for t in r["turns"] if "stats" in t]  # noqa: E731
    row("Model calls per turn (mean / max)", lambda rs: f"{statistics.mean(t['stats']['model_calls'] for t in turns(rs)):.1f} / "
                                                        f"{max(t['stats']['model_calls'] for t in turns(rs))}")
    row("Turn time p50 / p95", lambda rs: (lambda ms: f"{ms[len(ms) // 2] / 1000:.1f}s / {ms[int(len(ms) * .95) - 1] / 1000:.1f}s")(
        sorted(t["stats"]["ms"] for t in turns(rs))))
    row("Tokens per turn (mean)", lambda rs: f"{statistics.mean(t['stats']['tokens'] for t in turns(rs)):,.0f}")
    row("Turns cut short", lambda rs: pct(sum(1 for t in turns(rs) if t["cut_short"]), len(turns(rs))))
    row("Turns with a tool error", lambda rs: pct(sum(1 for t in turns(rs) if t["tool_errors"]), len(turns(rs))))

    cats = sorted({r["category"] for r in results})
    L += ["", "## By category (cases passed)", "", "| category | " + " | ".join(variants) + " |", "|---|" + "---|" * len(variants)]
    for c in cats:
        L.append(f"| {c} | " + " | ".join(
            (lambda rs: f"{sum(r['passed'] for r in rs)}/{len(rs)}")([r for r in by_v[v] if r["category"] == c]) for v in variants) + " |")

    L += ["", "## By case (runs passed)", "", "| case | " + " | ".join(variants) + " |", "|---|" + "---|" * len(variants)]
    for case in sorted({r["case"] for r in results}):
        L.append(f"| {case} | " + " | ".join(
            (lambda rs: f"{sum(r['passed'] for r in rs)}/{len(rs)}")([r for r in by_v[v] if r["case"] == case]) for v in variants) + " |")

    L += ["", "## Failing checks", ""]
    fails = defaultdict(list)
    for r in results:
        for c in r["checks"]:
            if not c["passed"]:
                fails[(r["case"], c["name"])].append((r["variant"], c["detail"]))
    if not fails:
        L.append("None.")
    for (case, name), items in sorted(fails.items()):
        vs = Counter(v for v, _ in items)
        L.append(f"- **{case}** · {name} · " + ", ".join(f"{v}×{n}" for v, n in sorted(vs.items())) + f" — e.g. {items[0][1][:160]}")
    if meta.get("geo_misses"):
        L += ["", "## Snapshot misses (replayed search)", "", ", ".join(f"{k}: {n}" for k, n in meta["geo_misses"].items())]
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", default="A,B,C")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--cases", help="comma-separated case id prefixes, e.g. 05,08")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--no-live", action="store_true")
    ap.add_argument("--no-judge", action="store_true")
    a = ap.parse_args()

    variants = a.variants.split(",")
    cases = load_cases(a.cases.split(",") if a.cases else None, live=not a.no_live)
    if not cases:
        sys.exit("no cases matched")
    llm = make_llm()
    try:  # without the model every run "fails"; that would be a misleading report
        llm.chat([{"role": "user", "content": "Reply with: ok"}], [])
    except LLMError as e:
        sys.exit(f"Can't reach the model ({e}). Not running the evals: the results would be meaningless.")
    started = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    outdir = RESULTS / started
    outdir.mkdir(parents=True)
    replay = ReplayGeoapify()
    live_lock, live = threading.Lock(), {}

    def live_geo():
        with live_lock:
            live.setdefault("geo", Geoapify())
        return live["geo"]

    jobs = [(c, v, r) for c in cases for v in variants for r in range(1, a.reps + 1)]
    print(f"{len(jobs)} runs ({len(cases)} cases × {len(variants)} variants × {a.reps} reps), {a.workers} workers → {outdir}")
    t0, results = time.time(), []
    with ThreadPoolExecutor(a.workers) as pool:
        futures = {pool.submit(run_one, c, v, r, llm, replay, live_geo, outdir, not a.no_judge): (c["id"], v, r) for c, v, r in jobs}
        for i, fut in enumerate(as_completed(futures), 1):
            cid, v, r = futures[fut]
            try:
                res = fut.result()
            except Exception:  # noqa: BLE001
                res = {"case": cid, "category": "?", "variant": v, "rep": r, "passed": False, "hard_required": 0, "hard_found": 0,
                       "hard_invented": 0, "turns": [], "checks": [{"name": "run crashed", "layer": "behavior", "passed": False,
                                                                     "detail": traceback.format_exc(limit=3)}]}
            results.append(res)
            print(f"  [{i:3}/{len(jobs)}] {'PASS' if res['passed'] else 'fail'}  {cid} · {v} · rep {r}")

    hh = load_household()
    meta = {"started": started, "reps": a.reps, "cases": len(cases), "model": llm.model, "minutes": (time.time() - t0) / 60,
            "prompt_versions": ", ".join(f"{v}={build_system_prompt(v, hh, 'user_a').version}" for v in variants),
            "geo_misses": dict(replay.misses)}
    (outdir / "results.json").write_text(json.dumps({"meta": meta, "results": results}, indent=1, default=str))
    text = report(results, meta)
    (outdir / "report.md").write_text(text)
    print("\n" + text)


if __name__ == "__main__":
    main()
