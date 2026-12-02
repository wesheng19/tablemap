"""find_restaurants(spec): the common path (DESIGN.md section 1, step 4).

4a geocode anchors -> 4b reachable area -> 4c places from the area cache -> 4d filter
-> 4e companion join -> 4f score. Deterministic: no LLM. Returns candidates for the model to
pick from and explain, plus everything the map and the "what I understood" view need.

CLI: uv run python -m geo_agent.search.find specs/millbrae_sichuan.json
"""

import json
import re
import sys
from typing import Literal

from pydantic import BaseModel
from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union

from .checks import (
    VERDICT_SCORE,
    Place,
    Verdict,
    broad_cuisine_match,
    check_constraint,
    companion_supported,
    is_companion,
    specific_cuisine_verdict,
)
from ..geo.geometry import SPEED_M_PER_MIN, circle, expand_bbox, haversine_m
from ..geo.geoapify import Geoapify, GeoapifyError
from ..spec import Anchor, ResolvedSpec

ISOLINE_MAX_MIN = 15        # Geoapify free plan
ISOLINE_MAX_M = 10_000
MIN_GOOD_CONFIDENCE = 0.5
SPECIFICITY = {"amenity": 3, "building": 3, "street": 2, "postcode": 1, "suburb": 1, "district": 1,
               "city": 0, "county": -1, "state": -2, "country": -3}


# ---------- output ----------

class ResolvedAnchor(BaseModel):
    label: str
    lat: float
    lon: float
    resolved_as: str | None = None       # geocoder's formatted address
    result_type: str | None = None
    confidence: float | None = None
    alternatives: list[str] = []
    reach_m: float                       # straight-line equivalent of the travel limit
    area_method: Literal["isochrone", "radius"]


class Check(BaseModel):
    key: str
    text: str
    strength: str
    verdict: Verdict
    why: str
    member: str | None = None
    ref: str | None = None


class CompanionHit(BaseModel):
    category: str
    name: str
    lat: float
    lon: float
    distance_m: int


class Candidate(BaseModel):
    place_id: str
    name: str
    lat: float
    lon: float
    cuisines: list[str]
    address: str | None
    opening_hours: str | None
    distance_m: list[int]                # straight line, per anchor
    cuisine_match: Verdict | None        # specific cuisine ("sichuan"), when asked
    cuisine_why: str | None
    checks: list[Check]
    companions: list[CompanionHit]
    score: float
    score_breakdown: dict[str, float]


class Excluded(BaseModel):
    name: str
    reason: str


class FindResult(BaseModel):
    anchors: list[ResolvedAnchor]
    area: dict                           # GeoJSON geometry
    candidates: list[Candidate]
    excluded: list[Excluded]
    warnings: list[str]
    stats: dict


# ---------- 4a ----------

GENERIC_WORDS = {"station", "stop", "the", "of", "at", "in", "near", "ca", "california", "usa", "us"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in GENERIC_WORDS}


def name_match(query: str, r: dict) -> float:
    """Share of the query's distinctive words found in the result's name. Generic words ("station",
    "CA") and the result's own city don't count, so "Millbrae Caltrain Station, Millbrae, CA" is
    decided by "caltrain" (eval snapshot: the old rule picked the *Caltrans* maintenance station,
    2.6 km away)."""
    q = _words(query)
    distinctive = q - _words(str(r.get("city", ""))) or q
    if not distinctive:
        return 0.0
    return len(distinctive & _words(str(r.get("name") or ""))) / len(distinctive)


def choose_geocode(text: str, results: list[dict]) -> dict | None:
    """Pick the intended place: an area when the query IS an area name; otherwise the result whose
    name best matches the query's distinctive words, then the most specific, then the most confident.
    (The top hit is often a city centroid when the user named a landmark.)"""
    if not results:
        return None
    q = text.lower().split(",")[0].strip()
    for r in results:
        if r.get("result_type") in ("city", "suburb", "district") and q in {
            str(r.get(k, "")).lower() for k in ("city", "name", "suburb", "district")
        }:
            return r
    return max(results, key=lambda r: (round(name_match(text, r), 2), SPECIFICITY.get(r.get("result_type"), 0),
                                       (r.get("rank") or {}).get("confidence", 0)))


def resolve_anchor(a: Anchor, geo: Geoapify, warnings: list[str]) -> tuple[float, float, dict]:
    if a.lat is not None and a.lon is not None:
        return a.lat, a.lon, {"label": a.text or "your location", "confidence": 1.0}
    results = geo.geocode(a.text)
    best = choose_geocode(a.text, results)
    if best is None:
        raise LookupError(f"couldn't find '{a.text}'")
    conf = (best.get("rank") or {}).get("confidence")
    alts = [r.get("formatted", "") for r in results if r is not best][:3]
    if conf is None or conf < MIN_GOOD_CONFIDENCE or best is not results[0]:
        warnings.append(
            f"'{a.text}' resolved to {best.get('formatted')} ({best.get('result_type')}, confidence {conf}); "
            f"confirm with the user if unsure. Other matches: {'; '.join(alts) or 'none'}"
        )
    return best["lat"], best["lon"], {
        "label": a.text, "resolved_as": best.get("formatted"), "result_type": best.get("result_type"),
        "confidence": conf, "alternatives": alts,
    }


# ---------- 4b ----------

def reachable_area(a: Anchor, lat: float, lon: float, geo: Geoapify, warnings: list[str]):
    t = a.travel
    mode = t.mode
    reach_m = t.meters if t.meters is not None else SPEED_M_PER_MIN[mode] * t.minutes
    if t.minutes is not None and t.minutes > ISOLINE_MAX_MIN:
        warnings.append(f"{t.minutes}-min {mode}: free plan isochrones stop at {ISOLINE_MAX_MIN} min; using a ~{reach_m / 1000:.1f} km radius")
        return circle(lat, lon, reach_m), reach_m, "radius"
    if t.meters is not None and t.meters > ISOLINE_MAX_M:
        return circle(lat, lon, reach_m), reach_m, "radius"
    kind, value = ("time", t.minutes * 60) if t.minutes is not None else ("distance", t.meters)
    try:
        return shape(geo.isoline(lat, lon, mode, kind, value)), reach_m, "isochrone"
    except GeoapifyError as e:
        warnings.append(f"isochrone failed ({e}); using a ~{reach_m / 1000:.1f} km radius")
        return circle(lat, lon, reach_m), reach_m, "radius"


# ---------- pipeline ----------

def find_restaurants(spec: ResolvedSpec, geo: Geoapify | None = None) -> FindResult:
    geo = geo or Geoapify()
    calls_before = geo.calls
    warnings: list[str] = []

    # 4a + 4b: one area per anchor; several anchors = reachable from all (intersection)
    anchors: list[ResolvedAnchor] = []
    areas = []
    for a in spec.anchors:
        lat, lon, info = resolve_anchor(a, geo, warnings)
        area, reach_m, method = reachable_area(a, lat, lon, geo, warnings)
        anchors.append(ResolvedAnchor(lat=lat, lon=lon, reach_m=reach_m, area_method=method, **info))
        areas.append(area)
    area = areas[0]
    for other in areas[1:]:
        area = area.intersection(other)
    if area.is_empty:
        warnings.append("the anchors' reachable areas don't overlap: no place is within reach of all of them")
        return FindResult(anchors=anchors, area={}, candidates=[], excluded=[], warnings=warnings,
                          stats={"api_calls": geo.calls - calls_before})

    # 4c: everything in the area, plus a margin so companions just outside it count
    for comp in spec.companions:
        if not companion_supported(comp):
            warnings.append(f"companion '{comp.other or comp.category}' isn't supported yet; ignored")
    companions = [c for c in spec.companions if companion_supported(c)]
    margin = max((c.within_m for c in companions), default=0)
    raw = geo.places_in_bbox(*expand_bbox(area.bounds, margin))
    places = [Place.from_geoapify(p) for p in raw]
    restaurants = [p for p in places if p.is_restaurant and area.contains(Point(p.lon, p.lat))]

    # 4d: cuisine (broad = filter, specific = judged, preferred = boost only) and hard constraints
    excluded: list[Excluded] = []
    required = [c for c in spec.cuisines if not c.preferred]
    preferred = [c for c in spec.cuisines if c.preferred]
    if required:
        matched = [r for r in restaurants if any(broad_cuisine_match(r, c.broad) for c in required)]
        cuisine_dropped = len(restaurants) - len(matched)
        restaurants = matched
    else:
        cuisine_dropped = 0

    candidates: list[Candidate] = []
    for r in restaurants:
        checks = []
        drop = None
        for c in spec.constraints:
            verdict, why = check_constraint(c, r)
            checks.append(Check(key=c.key, text=c.text, strength=c.strength, verdict=verdict, why=why,
                                member=c.provenance.member, ref=c.provenance.ref))
            if c.strength == "hard" and verdict in ("fail", "unlikely") and drop is None:
                who = f" ({c.provenance.member})" if c.provenance.member else ""
                drop = f"{c.text}{who}: {why}"
        if drop:
            excluded.append(Excluded(name=r.name, reason=drop))
            continue

        # 4e: local spatial join (no API calls)
        hits: list[CompanionHit] = []
        missing_required = None
        for comp in companions:
            near = sorted(
                (haversine_m(r.lat, r.lon, p.lat, p.lon), p) for p in places if p.id != r.id and is_companion(comp, p)
            )
            near = [(d, p) for d, p in near if d <= comp.within_m][:3]
            if not near and comp.required:
                missing_required = f"no {comp.category} within {comp.within_m} m"
            hits += [CompanionHit(category=comp.category, name=p.name or comp.category, lat=p.lat, lon=p.lon, distance_m=round(d))
                     for d, p in near]
        if missing_required:
            excluded.append(Excluded(name=r.name, reason=missing_required))
            continue

        # specific cuisine: best verdict across requested cuisines
        cm, cwhy = None, None
        for c in spec.cuisines:
            if c.specific:
                v, why = specific_cuisine_verdict(r, c.specific)
                if cm is None or VERDICT_SCORE[v] > VERDICT_SCORE[cm]:
                    cm, cwhy = v, why

        # 4f: score (no ratings in OSM: travel, cuisine fit, soft constraints, companions)
        dists = [haversine_m(a.lat, a.lon, r.lat, r.lon) for a in anchors]
        b = {
            "travel": round(sum(1 - min(d / a.reach_m, 1) for d, a in zip(dists, anchors)) / len(anchors), 3),
            "cuisine": 1.0 if cm == "likely" else 0.0,
            "preferred_cuisine": 1.0 if any(broad_cuisine_match(r, c.broad) for c in preferred) else 0.0,
            "soft": round(sum(0.5 * VERDICT_SCORE[ch.verdict] for ch in checks if ch.strength == "soft"), 3),
            "hard_unverified": round(-0.1 * sum(1 for ch in checks if ch.strength == "hard" and ch.verdict == "unknown"), 3),
            "companions": 0.0,
        }
        for comp in companions:
            ds = [h.distance_m for h in hits if h.category == comp.category]
            if ds:
                b["companions"] += round(0.5 + 0.3 * (1 - min(ds) / comp.within_m), 3)
        candidates.append(Candidate(
            place_id=r.id, name=r.name, lat=r.lat, lon=r.lon, cuisines=r.cuisines, address=r.address,
            opening_hours=r.tags.get("opening_hours"), distance_m=[round(d) for d in dists],
            cuisine_match=cm, cuisine_why=cwhy, checks=checks, companions=hits,
            score=round(sum(b.values()), 3), score_breakdown=b,
        ))

    candidates.sort(key=lambda c: c.score, reverse=True)
    for c in spec.cuisines:
        if c.specific and not any(x.cuisine_match == "likely" for x in candidates):
            warnings.append(f"no place clearly matches '{c.specific}'; showing {'/'.join(c.broad)} places instead")
    if not candidates:
        warnings.append("nothing matched; consider relaxing a constraint or widening the area")

    keep = max(spec.max_results * 2, 8)
    return FindResult(
        anchors=anchors,
        area=mapping(unary_union([area])),
        candidates=candidates[:keep],
        excluded=excluded,
        warnings=warnings,
        stats={
            "places_in_area": len(places),
            "restaurants_in_area": len(restaurants) + cuisine_dropped,
            "dropped_by_cuisine": cuisine_dropped,
            "excluded": len(excluded),
            "candidates": len(candidates),
            "api_calls": geo.calls - calls_before,
        },
    )


# ---------- CLI ----------

def _print(res: FindResult) -> None:
    for a in res.anchors:
        print(f"anchor: {a.label} -> {a.resolved_as or 'given coordinates'} [{a.result_type}] "
              f"({a.lat:.5f},{a.lon:.5f}) via {a.area_method}, reach ~{a.reach_m:.0f} m")
    for w in res.warnings:
        print(f"  ! {w}")
    print(f"\nstats: {res.stats}\n")
    for i, c in enumerate(res.candidates, 1):
        flags = ", ".join(f"{ch.key}:{ch.verdict}" for ch in c.checks)
        comps = ", ".join(f"{h.name} {h.distance_m}m" for h in c.companions[:2]) or "-"
        print(f"{i:2}. {c.score:5.2f}  {c.name[:30]:30} {'/'.join(c.cuisines)[:18]:18} {c.distance_m[0]:5} m  "
              f"specific={c.cuisine_match or '-':8} [{flags}]")
        print(f"      companions: {comps}")
    if res.excluded:
        print("\nexcluded:")
        for e in res.excluded:
            print(f"  - {e.name}: {e.reason}")


if __name__ == "__main__":
    spec = ResolvedSpec.model_validate(json.load(open(sys.argv[1])))
    result = find_restaurants(spec)
    if "--json" in sys.argv:
        print(result.model_dump_json(indent=2))
    else:
        _print(result)
