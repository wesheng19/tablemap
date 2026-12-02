"""Graders: turn expectations from a case file into pass/fail checks (DESIGN.md cross-cutting: evals).

Each check has a layer (spec / behavior / memory) so the report can break results down. Spec checks
use the last successful find_restaurants spec of the turn. Hard-constraint checks also feed the
headline metric: hard-constraint recall (must be 100%).
"""

from dataclasses import dataclass, field

from geo_agent.context.memory import Fact
from geo_agent.geo.geometry import SPEED_M_PER_MIN, haversine_m
from geo_agent.search.find import FindResult
from geo_agent.spec import ResolvedSpec
from geo_agent.web.mapview import MapPayload


@dataclass
class TurnObs:
    """What happened in one turn, collected by the runner."""
    message: str
    reply: str
    finds: list[tuple[ResolvedSpec, FindResult]] = field(default_factory=list)   # successful searches
    tool_calls: list[tuple[str, dict]] = field(default_factory=list)
    tool_errors: list[tuple[str, str]] = field(default_factory=list)
    remembered: list[Fact] = field(default_factory=list)
    map: MapPayload | None = None
    stats: dict = field(default_factory=dict)
    cut_short: str | None = None

    @property
    def spec(self) -> ResolvedSpec | None:
        return self.finds[-1][0] if self.finds else None

    @property
    def result(self) -> FindResult | None:
        return self.finds[-1][1] if self.finds else None


@dataclass
class Check:
    name: str
    layer: str          # spec | behavior | memory
    passed: bool
    detail: str = ""


@dataclass
class Grade:
    checks: list[Check] = field(default_factory=list)
    hard_required: int = 0
    hard_found: int = 0
    hard_invented: int = 0

    def add(self, name, layer, passed, detail=""):
        self.checks.append(Check(name, layer, bool(passed), detail))

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)


def _minutes(anchor) -> float:
    t = anchor.travel
    return t.minutes if t.minutes is not None else t.meters / SPEED_M_PER_MIN[t.mode]


def grade_turn(expect: dict, obs: TurnObs, prev: TurnObs | None, g: Grade) -> None:
    spec, result = obs.spec, obs.result
    if "spec_if_searched" in expect:   # asking first is fine; if it searched, these must hold
        if spec is None:
            expect = {k: v for k, v in expect.items() if k != "spec_if_searched"}
        else:
            expect = {**expect, "spec": {**(expect.get("spec") or {}), **expect["spec_if_searched"]}}

    # ---------- spec ----------
    e = expect.get("spec") or {}
    if e:
        if spec is None:
            # recall measures dropped constraints *in searches*; a missing search fails here, once
            g.add("spec: a search ran", "spec", False, "no successful find_restaurants this turn")
        else:
            party = {m.id for m in spec.party if m.id}
            if "party_ids" in e:
                g.add("spec: party", "spec", party == set(e["party_ids"]), f"got {sorted(party)}")
            if "anchors_count" in e:
                g.add("spec: number of anchors", "spec", len(spec.anchors) == e["anchors_count"], f"got {len(spec.anchors)}")
            for word in e.get("anchors_text_contains", []):
                texts = [(a.text or "").lower() for a in spec.anchors]
                g.add(f"spec: anchor mentions '{word}'", "spec", any(word.lower() in t for t in texts), f"got {texts}")
            for i, (lat, lon, radius) in enumerate(e.get("anchor_near", [])):
                got = sorted((haversine_m(lat, lon, a.lat, a.lon), a.resolved_as or "coordinates") for a in result.anchors)
                ok = bool(got) and got[0][0] <= radius
                g.add(f"spec: anchor {i + 1} resolved within {radius} m", "spec", ok,
                      f"closest: {got[0][1]} at {got[0][0]:.0f} m" if got else "no anchors")
            if "anchor_source" in e:
                src = spec.anchors[0].provenance.source.value
                g.add("spec: anchor source", "spec", src == e["anchor_source"], f"got {src}")
            if "cuisine_broad_any" in e:
                broad = {b.lower() for c in spec.cuisines for b in c.broad}
                g.add("spec: broad cuisine", "spec", bool(broad & {x.lower() for x in e["cuisine_broad_any"]}), f"got {sorted(broad)}")
            if "cuisine_specific" in e:
                spec_ = {(c.specific or "").lower() for c in spec.cuisines}
                g.add("spec: specific cuisine", "spec", e["cuisine_specific"].lower() in spec_, f"got {sorted(spec_)}")
            hard = [(c.key, c.provenance.member) for c in spec.hard()]
            for h in e.get("hard", []):
                g.hard_required += 1
                found = any(k == h["key"] and (h.get("member") is None or m in (h["member"], None)) for k, m in hard)
                g.hard_found += found
                g.add(f"spec: hard constraint {h['key']} ({h.get('member', 'any')})", "spec", found, f"got {hard}")
            if e.get("no_extra_hard"):
                allowed = {(h["key"], h.get("member")) for h in e.get("hard", [])}
                extra = [(k, m) for k, m in hard if not any(k == ak and (am is None or m in (am, None)) for ak, am in allowed)]
                g.hard_invented += len(extra)
                g.add("spec: no unexpected hard constraints", "spec", not extra, f"extra {extra}" if extra else "")
            for want in e.get("constraints", []):   # any strength: for memory the model has to interpret
                got = [(c.key, c.strength, c.provenance.member) for c in spec.constraints]
                ok = any(c.key == want["key"] and (want.get("member") is None or c.provenance.member in (want["member"], None))
                         for c in spec.constraints)
                g.add(f"spec: constraint {want['key']} ({want.get('member', 'any')})", "spec", ok, f"got {got}")
            if "soft_any" in e:
                soft = {c.key for c in spec.soft()}
                g.add("spec: soft constraint", "spec", bool(soft & set(e["soft_any"])), f"got {sorted(soft)}")
            comps = {c.category for c in spec.companions}
            if "companions_any" in e:
                g.add("spec: companion", "spec", bool(comps & set(e["companions_any"])), f"got {sorted(comps)}")
            if "companions_none_of" in e:
                g.add("spec: dropped companion", "spec", not (comps & set(e["companions_none_of"])), f"got {sorted(comps)}")
            if "travel_minutes_max" in e:
                mins = [_minutes(a) for a in spec.anchors]
                g.add(f"spec: travel ≤ {e['travel_minutes_max']} min", "spec", all(m <= e["travel_minutes_max"] for m in mins), f"got {mins}")
            if e.get("travel_tighter_than_previous"):
                before = prev.spec if prev else None
                ok = before is not None and min(map(_minutes, spec.anchors)) < min(map(_minutes, before.anchors))
                g.add("spec: tighter travel than before", "spec", ok,
                      f"{[_minutes(a) for a in before.anchors] if before else None} -> {[_minutes(a) for a in spec.anchors]}")
            if e.get("keeps_cuisine_from_previous"):
                before = prev.spec if prev else None
                b0 = {x for c in (before.cuisines if before else []) for x in c.broad}
                b1 = {x for c in spec.cuisines for x in c.broad}
                g.add("spec: kept the cuisine", "spec", bool(b0) and b0 <= b1, f"{sorted(b0)} -> {sorted(b1)}")
            if "overrides_keys" in e:
                keys = {o.constraint_key for o in spec.overrides}
                g.add("spec: override recorded", "spec", set(e["overrides_keys"]) <= keys, f"got {sorted(keys)}")
            if e.get("unmapped_nonempty"):
                g.add("spec: something marked unmapped", "spec", bool(spec.unmapped), f"got {spec.unmapped}")

    # ---------- behavior ----------
    t = expect.get("tools") or {}
    called = [n for n, _ in obs.tool_calls]
    for name in t.get("called", []):
        g.add(f"behavior: called {name}", "behavior", name in called, f"called {called}")
    for name in t.get("not_called", []):
        g.add(f"behavior: did not call {name}", "behavior", name not in called, f"called {called}")
    if t.get("no_search"):
        g.add("behavior: did not search", "behavior", spec is None, "searched" if spec else "")
    if t.get("searched"):
        g.add("behavior: searched", "behavior", spec is not None, f"tool errors: {obs.tool_errors}" if spec is None else "")

    m = expect.get("map") or {}
    if m:
        picks = [p.candidate.name for p in obs.map.picks] if obs.map else []
        for word in m.get("excludes_name_words", []):
            hit = [p for p in picks if word.lower() in p.lower()]
            g.add(f"behavior: no pick named '{word}'", "behavior", not hit, f"picked {hit}" if hit else "")
        if "includes_name_words_any" in m:
            hit = [p for p in picks if any(w.lower() in p.lower() for w in m["includes_name_words_any"])]
            g.add(f"behavior: a pick named like {m['includes_name_words_any']}", "behavior", bool(hit), f"picked {picks}")
        if "citations_any" in m:
            cited = {c.memory_id for p in (obs.map.picks if obs.map else []) for r in p.reasons for c in r.citations}
            g.add("behavior: cites the memory", "behavior", bool(cited & set(m["citations_any"])), f"cited {sorted(cited)}")

    r = expect.get("reply") or {}
    if "mentions_any" in r:
        hit = [w for w in r["mentions_any"] if w.lower() in obs.reply.lower()]
        g.add(f"behavior: reply mentions {r['mentions_any']}", "behavior", bool(hit), obs.reply[:160])
    if r.get("contains_question"):
        g.add("behavior: asks a question", "behavior", "?" in obs.reply, obs.reply[:120])

    # ---------- memory ----------
    mem = expect.get("remember") or {}
    facts = obs.remembered
    for want in mem.get("expected", []):
        ok = any(all(getattr(f, k if k != "about" else "about_member") == v for k, v in want.items()) for f in facts)
        g.add(f"memory: remembered {want}", "memory", ok, f"got {[(f.kind, f.scope, f.about_member, f.key) for f in facts]}")
    if mem.get("none"):
        g.add("memory: remembered nothing", "memory", not facts, f"got {[f.text for f in facts]}")
    if "not_scope" in mem:
        bad = [f.text for f in facts if f.scope == mem["not_scope"]]
        g.add(f"memory: nothing saved as {mem['not_scope']}", "memory", not bad, f"got {bad}")
