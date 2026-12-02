"""MapPayload: what the map page draws (DESIGN.md section 4, `render_map`).

The model chooses the picks and writes the reasons, citing memory ids; the harness turns valid
citations into attributions ("because Jordan (your wife) can't handle spicy food"). Without the
model (/api/find, or a turn cut short) `default_reasons` writes plain reasons from the checks.
"""

from pydantic import BaseModel

from ..geo.geometry import SPEED_M_PER_MIN
from ..search.find import Candidate, Excluded, FindResult, ResolvedAnchor
from ..spec import ResolvedSpec


class Citation(BaseModel):
    memory_id: str
    who: str                    # "Jordan (your wife)", "you"
    text: str                   # the remembered sentence
    scope: str                  # personal | household


class MapReason(BaseModel):
    text: str
    citations: list[Citation] = []


class MapPick(BaseModel):
    rank: int
    candidate: Candidate
    reasons: list[MapReason]


class MapPayload(BaseModel):
    spec: ResolvedSpec          # shown as "here's what I understood"
    anchors: list[ResolvedAnchor]
    area: dict                  # GeoJSON geometry
    picks: list[MapPick]
    excluded: list[Excluded]
    warnings: list[str]
    stats: dict


def build_payload(
    spec: ResolvedSpec,
    result: FindResult,
    picks: list[tuple[str, list[MapReason]]] | None = None,
) -> MapPayload:
    """`picks` = [(place_id, reasons)] in rank order; None = top candidates with default reasons."""
    by_id = {c.place_id: c for c in result.candidates}
    if picks is None:
        picks = [(c.place_id, default_reasons(c, spec, result)) for c in result.candidates[: spec.max_results]]
    out = [MapPick(rank=i, candidate=by_id[pid], reasons=reasons)
           for i, (pid, reasons) in enumerate(((p, r) for p, r in picks if p in by_id), 1)]
    return MapPayload(spec=spec, anchors=result.anchors, area=result.area, picks=out,
                      excluded=result.excluded, warnings=result.warnings, stats=result.stats)


def default_reasons(c: Candidate, spec: ResolvedSpec, result: FindResult) -> list[MapReason]:
    out = []
    for d, a, sa in zip(c.distance_m, result.anchors, spec.anchors):
        mode = sa.travel.mode
        out.append(f"~{max(1, round(d / SPEED_M_PER_MIN[mode]))} min {mode} from {a.label} ({d} m straight line)")
    if c.cuisine_match == "likely":
        out.append(f"Likely the cuisine you asked for: {c.cuisine_why}")
    for cat in dict.fromkeys(h.category for h in c.companions):
        h = min((h for h in c.companions if h.category == cat), key=lambda h: h.distance_m)
        out.append(f"{cat.replace('_', ' ').capitalize()} nearby: {h.name} ({h.distance_m} m)")
    for ch in c.checks:
        if ch.strength == "hard":
            who = f" ({ch.member})" if ch.member else ""
            out.append(f"{ch.text}{who}: {ch.verdict}, {ch.why}")
    return [MapReason(text=t) for t in out]
