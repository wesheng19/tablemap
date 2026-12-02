"""build_spec: the model's find_restaurants arguments -> ResolvedSpec (DESIGN.md section 1 phase B,
section 3 A). Runs inside the find_restaurants executor; the loop is the same for every variant.

- A (all-LLM): the model fills everything; code only adds the user / current location if missing.
- B (LLM parses, code merges): the model fills what the user stated; code sets provenance, adds the
  user, location, default travel and every party member's remembered hard constraints.
- C (all-LLM + code check): as A, then code re-adds any remembered hard constraint of the party the
  model dropped.

Every change code makes is returned as a SpecChange: the `spec_diff` in the trace.
"""

import copy
from typing import Literal, get_args

from pydantic import BaseModel, ValidationError

from ..context.memory import Recall
from ..context.roster import Household
from ..spec import Anchor, Constraint, PartyMember, Provenance, ResolvedSpec, Source, SpecInput, TravelLimit

Variant = Literal["A", "B", "C"]
CONSTRAINT_KEYS = set(get_args(Constraint.model_fields["key"].annotation))
DEFAULT_TRAVEL = {"mode": "walk", "minutes": 15}


class SpecError(ValueError):
    """The arguments can't become a spec. The message is written for the model, to fix and retry."""


class SpecChange(BaseModel):
    op: Literal["added", "set"]
    what: str
    source: str
    member: str | None = None
    why: str


class BuiltSpec(BaseModel):
    spec: ResolvedSpec
    changes: list[SpecChange]
    model_args: dict


def build_spec(
    variant: Variant,
    args: dict,
    *,
    user_id: str,
    household: Household,
    recall: Recall,
    location: tuple[float, float] | None,
) -> BuiltSpec:
    raw = copy.deepcopy(args)
    changes: list[SpecChange] = []
    # an entry with neither id nor mention is meaningless (usually "the user", who is added below anyway)
    if isinstance(raw.get("party"), list):
        raw["party"] = [m for m in raw["party"] if not isinstance(m, dict) or m.get("id") or m.get("as_said")]
    if variant == "B":
        raw = _fill_stated(raw, changes)
    _default_missing_limits(raw, changes)
    try:
        inp = SpecInput.model_validate(raw)
    except ValidationError as e:
        raise SpecError(_errors(e)) from None

    for m in inp.party:
        if m.id and household.member(m.id) is None:
            raise SpecError(f"Unknown party member id '{m.id}'. Use roster ids, or no id (with as_said) for guests.")

    party = list(inp.party)
    if variant in ("B", "C"):
        # An ambiguous mention ("my daughter" with two daughters) must never drop a person, or their
        # allergies with them: include everyone it could mean. Enforced here, not left to the model
        # (eval case 24: the model once picked one daughter and left the other's nut allergy out).
        for m in list(party):
            if not m.as_said:
                continue
            matches = household.find(user_id, m.as_said)
            if len(matches) > 1:
                present = {p.id for p in party}
                for x in matches:
                    if x.id not in present:
                        party.append(PartyMember(id=x.id, as_said=m.as_said, provenance=m.provenance))
                changes.append(SpecChange(
                    op="added", what=f"party: everyone '{m.as_said}' could mean ({', '.join(x.name for x in matches)})",
                    source="default", why="ambiguous mention: include all, so every hard constraint applies"))
    if user_id not in {m.id for m in party}:
        party.insert(0, PartyMember(id=user_id, provenance=Provenance(source=Source.DEFAULT)))
        changes.append(SpecChange(op="added", what=f"party: {user_id} (the user)", source="default", why="the user is always in the party"))

    anchors = list(inp.anchors)
    if not anchors:
        if location is None:
            raise SpecError("No place was given and the user's location isn't shared: ask the user where to search.")
        anchors = [Anchor(lat=location[0], lon=location[1],
                          travel=TravelLimit(**DEFAULT_TRAVEL, provenance=Provenance(source=Source.DEFAULT)),
                          provenance=Provenance(source=Source.LOCATION))]
        changes.append(SpecChange(op="added", what="anchor: the user's current location, 15-min walk", source="location",
                                  why="no place given"))

    constraints = list(inp.constraints)
    if variant in ("B", "C"):
        party_ids = {m.id for m in party if m.id}
        lifted = {(o.constraint_key, o.member) for o in inp.overrides}
        for hc in recall.constraints:
            if hc.member not in party_ids or (hc.key, hc.member) in lifted or (hc.key, None) in lifted:
                continue
            if any(_same(c, hc) for c in constraints):
                continue
            key = hc.key if hc.key in CONSTRAINT_KEYS else "other"
            constraints.append(Constraint(key=key, value=hc.value, strength="hard", text=hc.text,
                                          provenance=Provenance(source=Source.MEMORY, ref=hc.doc_id, member=hc.member)))
            changes.append(SpecChange(
                op="added", what=f"hard constraint {key}={hc.value}", source="memory", member=hc.member,
                why="merged from memory" if variant == "B" else "the model dropped a remembered hard constraint"))

    try:
        spec = ResolvedSpec(party=party, anchors=anchors, cuisines=inp.cuisines, constraints=constraints,
                            companions=inp.companions, max_results=inp.max_results, overrides=inp.overrides,
                            unmapped=inp.unmapped)
    except ValidationError as e:
        raise SpecError(_errors(e)) from None
    return BuiltSpec(spec=spec, changes=changes, model_args=args)


def _same(c: Constraint, hc) -> bool:
    """Is remembered constraint `hc` already in the spec? Same key and value, same (or unstated) member."""
    return (c.key == hc.key and str(c.value).lower() == str(hc.value).lower()
            and c.provenance.member in (hc.member, None))


def _fill_stated(raw: dict, changes: list[SpecChange]) -> dict:
    """Variant B: the schema has no provenance, so everything the model sent was stated. Anchors
    without a travel limit get the default."""
    stated = {"source": "stated"}
    for field in ("party", "cuisines", "constraints", "companions"):
        for item in raw.get(field) or []:
            if isinstance(item, dict):
                item.setdefault("provenance", stated)
    for a in raw.get("anchors") or []:
        if not isinstance(a, dict):
            continue
        a.setdefault("provenance", stated)
        if not a.get("travel"):
            a["travel"] = {**DEFAULT_TRAVEL, "provenance": {"source": "default"}}
            changes.append(SpecChange(op="set", what=f"travel limit for '{a.get('text') or 'anchor'}': 15-min walk",
                                      source="default", why="no travel limit stated"))
        elif isinstance(a["travel"], dict):
            a["travel"].setdefault("provenance", stated)
    return raw


def _default_missing_limits(raw: dict, changes: list[SpecChange]) -> None:
    """"We'll drive" gives a mode but no limit: use the default limit for that mode, not a validation error."""
    for a in raw.get("anchors") or []:
        t = a.get("travel") if isinstance(a, dict) else None
        if isinstance(t, dict) and t.get("minutes") is None and t.get("meters") is None:
            t["minutes"] = DEFAULT_TRAVEL["minutes"]
            t["provenance"] = {"source": "default"}
            changes.append(SpecChange(op="set", what=f"travel limit for '{a.get('text') or 'anchor'}': "
                                      f"{DEFAULT_TRAVEL['minutes']}-min {t.get('mode', 'walk')}",
                                      source="default", why="a travel mode but no limit"))


def _errors(e: ValidationError) -> str:
    parts = [f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:6]]
    return "Invalid spec. Fix and call again: " + "; ".join(parts)
