"""Tool executors: the harness code behind each tool the model can call (DESIGN.md section 1).

Rules (section 3):
- A failing tool returns {"error": ...} to the model so it can recover (D).
- Only the harness changes the working state, from tool results (E): state.spec after a successful
  find_restaurants (the resolved spec), state.picks after render_map, facts after remember.
- render_map only accepts places from the latest find_restaurants result, and turns memory ids it
  can verify into citations (section 4 A).
"""

import json
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from pydantic import ValidationError

from ..context.assemble import TurnInputs
from ..context.memory import Fact, MemoryStore
from ..context.roster import Household
from ..context.session import Pick, Session
from ..geo.geoapify import Geoapify, GeoapifyError
from ..geo.geometry import deg_offsets, haversine_m
from ..search.checks import COMPANION_RULES, Place, broad_cuisine_match, is_companion
from ..search.find import FindResult
from ..spec import Companion, Provenance, ResolvedSpec, Source
from ..web.mapview import Citation, MapPayload, MapReason, build_payload
from .build_spec import BuiltSpec, SpecError, Variant, build_spec
from .prompt import SystemPrompt
from .tools import (GeocodeInput, PlaceDetailsInput, RememberInput, RenderMapInput, SearchPlacesInput,
                    TravelTimeInput)
from .trace import Tracer


class ToolError(Exception):
    """Message goes back to the model."""


@dataclass
class AgentSession:
    """Per-session runtime: the Session (state + transcript) plus things the harness keeps for tools."""
    session: Session
    system: SystemPrompt
    tracer: Tracer
    variant: Variant
    last_find: FindResult | None = None
    last_spec: ResolvedSpec | None = None
    aliases: dict[str, str] = field(default_factory=dict)       # "r1" -> Geoapify place_id
    flush_thread: threading.Thread | None = None
    last_map: MapPayload | None = None                          # what the user's map shows now
    lock: threading.Lock = field(default_factory=threading.Lock)  # one turn at a time per session


@dataclass
class TurnScope:
    """Per-turn: what tools need and what they produced."""
    rt: AgentSession
    household: Household
    inputs: TurnInputs
    store: MemoryStore
    geo: Callable[[], Geoapify]
    find_fn: Callable[[ResolvedSpec], FindResult]
    emit: Callable[[str], None]
    searched: bool = False
    map: MapPayload | None = None
    chips: list[Fact] = field(default_factory=list)


def run_tool(name: str, arguments: str, t: TurnScope) -> dict:
    t0 = time.time()
    try:
        args = json.loads(arguments or "{}")
        fn = EXECUTORS.get(name)
        if fn is None:
            raise ToolError(f"Unknown tool '{name}'.")
        result, ok = fn(args, t), True
    except json.JSONDecodeError:
        result, ok = {"error": "Arguments were not valid JSON."}, False
    except ValidationError as e:
        msg = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:6])
        result, ok = {"error": f"Invalid arguments: {msg}"}, False
    except (ToolError, SpecError, LookupError, GeoapifyError) as e:
        result, ok = {"error": str(e)}, False
    except Exception as e:  # noqa: BLE001 - never crash the turn on a tool bug; tell the model and trace it
        result, ok = {"error": f"Internal error in {name} ({type(e).__name__}). Try another way or tell the user."}, False
    t.rt.tracer.event("tool_call", tool=name, arguments=arguments, ok=ok, ms=round((time.time() - t0) * 1000),
                      result=result if not ok or name != "find_restaurants" else {"candidates": len(result.get("candidates", []))})
    return result


# ---------- find_restaurants ----------

def x_find_restaurants(args: dict, t: TurnScope) -> dict:
    rt = t.rt
    t.emit("Working out what you're looking for…")
    tb = time.time()
    built = build_spec(rt.variant, args, user_id=rt.session.user_id, household=t.household,
                       recall=t.inputs.recall, location=t.inputs.location)
    build_ms = round((time.time() - tb) * 1000)
    where = ", ".join(a.text or "your location" for a in built.spec.anchors)
    t.emit(f"Searching near {where}…")
    ts = time.time()
    result = t.find_fn(built.spec)
    search_ms = round((time.time() - ts) * 1000)

    rt.last_find, rt.last_spec = result, built.spec
    rt.aliases = {f"r{i}": c.place_id for i, c in enumerate(result.candidates, 1)}
    rt.session.state.spec = built.spec          # harness updates state (section 3 E)
    t.searched = True
    rt.tracer.event("find", variant=rt.variant, model_args=args, resolved_spec=built.spec.model_dump(mode="json"),
                    spec_diff=[c.model_dump() for c in built.changes], find_stats=result.stats,
                    warnings=result.warnings, timings={"build_spec_ms": build_ms, "search_ms": search_ms})
    return compact_find(built, result, {v: k for k, v in rt.aliases.items()})


def compact_find(built: BuiltSpec, result: FindResult, alias_of: dict[str, str]) -> dict:
    """What the model sees: short place ids (r1, r2, ...) and one-line checks, to save tokens."""
    return {
        "resolved_spec": built.spec.model_dump(mode="json", exclude_defaults=True),
        "code_changes": [f"{c.op} {c.what} ({c.source}{' · ' + c.member if c.member else ''}): {c.why}" for c in built.changes],
        "anchors": [{"label": a.label, "resolved_as": a.resolved_as, "type": a.result_type, "confidence": a.confidence,
                     "area": a.area_method, "reach_m": round(a.reach_m)} for a in result.anchors],
        "warnings": result.warnings,
        "candidates": [
            {"place_id": alias_of[c.place_id], "name": c.name, "cuisines": c.cuisines, "distance_m": c.distance_m,
             **({"cuisine_match": f"{c.cuisine_match}: {c.cuisine_why}"} if c.cuisine_match else {}),
             "checks": [f"{ch.text}: {ch.verdict} ({ch.why})" + (f" [memory {ch.ref}]" if ch.ref else "") for ch in c.checks],
             "companions": [f"{h.category}: {h.name}, {h.distance_m} m" for h in c.companions],
             "opening_hours": c.opening_hours, "score": c.score}
            for c in result.candidates
        ],
        "excluded": [f"{e.name}: {e.reason}" for e in result.excluded],
        "stats": result.stats,
    }


# ---------- render_map ----------

def x_render_map(args: dict, t: TurnScope) -> dict:
    rt = t.rt
    inp = RenderMapInput.model_validate(args)
    if rt.last_find is None or rt.last_spec is None:
        raise ToolError("Nothing to show yet: call find_restaurants first.")
    known = {c.place_id for c in rt.last_find.candidates}
    memories = _citable_memories(t)
    picks, ignored = [], []
    for p in inp.picks:
        pid = rt.aliases.get(p.place_id, p.place_id)
        if pid not in known:
            raise ToolError(f"Unknown place_id '{p.place_id}'. Use place_ids from the latest find_restaurants result.")
        reasons = []
        for r in p.reasons:
            cites = []
            for mid in r.memory_ids:
                if mid in memories:
                    cites.append(memories[mid])
                else:
                    ignored.append(mid)
            reasons.append(MapReason(text=r.text, citations=cites))
        picks.append((pid, reasons))
    t.emit("Putting your picks on the map…")
    t.map = build_payload(rt.last_spec, rt.last_find, picks)
    rt.session.state.picks = [Pick(rank=mp.rank, place_id=mp.candidate.place_id, name=mp.candidate.name) for mp in t.map.picks]
    out = {"shown": [f"{mp.rank}. {mp.candidate.name}" for mp in t.map.picks]}
    if ignored:
        out["ignored_memory_ids"] = sorted(set(ignored))
        out["note"] = "Those ids aren't in this turn's memory; their citations were dropped."
    return out


def _citable_memories(t: TurnScope) -> dict[str, Citation]:
    me = t.rt.session.user_id
    out = {}
    for c in t.inputs.recall.constraints:
        out[c.doc_id] = Citation(memory_id=c.doc_id, who=t.household.label(c.member, me), text=c.text, scope=c.scope)
    for n in t.inputs.recall.notes:
        out[n.id] = Citation(memory_id=n.id, who=t.household.label(n.member, me) if n.member else "someone",
                             text=n.text, scope=n.scope)
    for f in t.rt.session.state.facts:
        out[f.doc_id] = Citation(memory_id=f.doc_id, who=t.household.label(f.about_member, me), text=f.text, scope=f.scope)
    return out


# ---------- remember ----------

def x_remember(args: dict, t: TurnScope) -> dict:
    inp = RememberInput.model_validate(args)
    if t.household.member(inp.about_member) is None:
        raise ToolError(f"Unknown member '{inp.about_member}'. Use a roster id.")
    try:
        fact = Fact(text=inp.text, scope=inp.scope, about_member=inp.about_member, kind=inp.kind, key=inp.key, value=inp.value)
    except ValidationError as e:
        raise ToolError(f"Can't remember that: {e.errors()[0]['msg']}") from None
    t.rt.session.remember(fact)
    t.chips.append(fact)
    t.emit("Remembering that…")
    return {"remembered": fact.text, "scope": fact.scope, "id": fact.doc_id,
            "note": "Applies from now on in this session; saved to long-term memory at the end of this turn."}


# ---------- long tail ----------

def x_geocode(args: dict, t: TurnScope) -> dict:
    inp = GeocodeInput.model_validate(args)
    t.emit(f"Looking up {inp.query}…")
    results = t.geo().geocode(inp.query)
    return {"matches": [{"name": r.get("formatted"), "lat": r["lat"], "lon": r["lon"], "type": r.get("result_type"),
                         "confidence": (r.get("rank") or {}).get("confidence")} for r in results]}


def x_search_places(args: dict, t: TurnScope) -> dict:
    inp = SearchPlacesInput.model_validate(args)
    t.emit(f"Looking for {inp.what.replace('_', ' ')} nearby…")
    dlon, dlat = deg_offsets(inp.lat, inp.radius_m)
    raw = t.geo().places_in_bbox(inp.lon - dlon, inp.lat - dlat, inp.lon + dlon, inp.lat + dlat)
    what = inp.what.lower()
    if what in COMPANION_RULES:
        comp = Companion(category=what, provenance=Provenance(source=Source.STATED))
        match = lambda p: is_companion(comp, p)  # noqa: E731
    else:
        match = lambda p: broad_cuisine_match(p, [what])  # noqa: E731
    hits = []
    for p in map(Place.from_geoapify, raw):
        d = haversine_m(inp.lat, inp.lon, p.lat, p.lon)
        if d <= inp.radius_m and match(p):
            hits.append((d, p))
    hits.sort(key=lambda x: x[0])
    return {"places": [{"place_id": p.id, "name": p.name, "distance_m": round(d), "cuisines": p.cuisines,
                        "opening_hours": p.tags.get("opening_hours")} for d, p in hits[: inp.limit]]}


def x_travel_time(args: dict, t: TurnScope) -> dict:
    inp = TravelTimeInput.model_validate(args)
    t.emit("Checking travel times…")
    m = t.geo().route_matrix([(o.lat, o.lon) for o in inp.origins], [(d.lat, d.lon) for d in inp.destinations], inp.mode)
    return {"mode": inp.mode, "times": [
        {"from": i, "to": j, "minutes": round(x["time"] / 60, 1) if x.get("time") is not None else None,
         "distance_m": round(x["distance"]) if x.get("distance") is not None else None}
        for i, row in enumerate(m) for j, x in enumerate(row)]}


def x_place_details(args: dict, t: TurnScope) -> dict:
    inp = PlaceDetailsInput.model_validate(args)
    pid = t.rt.aliases.get(inp.place_id, inp.place_id)
    p = t.geo().place(pid)
    if p is None:
        raise ToolError(f"No place with id '{inp.place_id}'.")
    tags = (p.get("datasource") or {}).get("raw") or {}
    keep = {k: v for k, v in tags.items() if not k.startswith(("osm_", "brand:wikidata", "ref:", "source"))}
    return {"name": p.get("name"), "address": p.get("formatted"), "tags": keep}


EXECUTORS: dict[str, Callable[[dict, TurnScope], dict]] = {
    "find_restaurants": x_find_restaurants,
    "render_map": x_render_map,
    "remember": x_remember,
    "geocode": x_geocode,
    "search_places": x_search_places,
    "travel_time": x_travel_time,
    "place_details": x_place_details,
}
