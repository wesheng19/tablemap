"""ResolvedSpec: the fixed interface between "build the spec" (step 3) and the search (step 4).

Whatever builds the spec (all-LLM, LLM + code merge, or LLM + code check) must output this.
The search pipeline only reads it. The UI shows it as "here's what I understood".

Design rules:
- Every value carries its source, so a wrong default or a misread is visible and fixable.
- The spec says WHAT is wanted, not HOW to check it. The pipeline decides how (OSM tag, LLM
  judgment from name and tags) and reports a verdict per place: pass / likely / unknown / fail.
- A "stated spec" (variant B: model output before the merge) uses the same schema with every
  source = "stated".
"""

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Source(str, Enum):
    STATED = "stated"      # the user said it in this conversation
    MEMORY = "memory"      # recalled from Supermemory (personal or household)
    LOCATION = "location"  # the user's current location
    DEFAULT = "default"    # a built-in default (see DESIGN.md step 0)


class Provenance(BaseModel):
    source: Source
    ref: str | None = Field(None, description="Memory id, when source is memory.")  # for citations ("because ...")
    member: str | None = Field(None, description="Roster id of whose memory or constraint this is.")


# ---------- who ----------

class PartyMember(BaseModel):
    """Someone in this outing. Mentions are resolved against the household roster.

    id = roster id (memory facts are tagged with it); None = guest outside the household
    ("my friend Sam"), who has no memory.
    """
    id: str | None = Field(None, description="Roster id. Omit for guests outside the household.")
    as_said: str | None = Field(None, description="How the user mentioned them, e.g. \"my wife\".")
    provenance: Provenance          # stated, or default (= just the user)

    @model_validator(mode="after")
    def id_or_mention(self):
        if self.id is None and self.as_said is None:
            raise ValueError("a party member needs an id or how they were mentioned")
        return self


# ---------- where ----------

class TravelLimit(BaseModel):
    mode: Literal["walk", "drive", "bicycle"] = "walk"
    minutes: int | None = Field(None, ge=1, le=60, description="Set exactly one of minutes or meters.")
    meters: int | None = Field(None, ge=50, le=50_000)
    provenance: Provenance

    @model_validator(mode="after")
    def one_of(self):
        if (self.minutes is None) == (self.meters is None):
            raise ValueError("set exactly one of minutes or meters")
        return self


class Anchor(BaseModel):
    """A place the restaurant must be reachable from. Geocoding happens later (step 4a)."""
    text: str | None = Field(None, description="The place as the user said it, e.g. \"Millbrae Caltrain\". The tool geocodes it.")
    lat: float | None = Field(None, description="With lon, instead of text: the user's current location or exact coordinates.")
    lon: float | None = None
    travel: TravelLimit
    provenance: Provenance

    @model_validator(mode="after")
    def text_or_coords(self):
        if self.text is None and (self.lat is None or self.lon is None):
            raise ValueError("an anchor needs text or lat/lon")
        return self


# ---------- what ----------

class Cuisine(BaseModel):
    """Two levels, because OSM only tags the broad level (probe: 16 x chinese, 0 x sichuan)."""
    broad: list[str] = Field(description="OpenStreetMap cuisine values to search, e.g. [\"chinese\"].")
    specific: str | None = Field(None, description="The finer cuisine asked for, e.g. \"sichuan\"; judged from names.")
    preferred: bool = Field(False, description="true = prefer places with this cuisine (ranking boost) without excluding "
                                               "others; false = only these cuisines.")
    provenance: Provenance


class Constraint(BaseModel):
    """One requirement on the restaurant. Hard = filter, soft = ranking boost.

    `key` comes from a small vocabulary so code can pick a checker; anything else is
    key="other" and is judged by the LLM from name + tags.
    """
    key: Literal[
        "open_at",          # value: ISO datetime
        "price_max",        # value: 1..4
        "diet",             # value: "vegetarian" | "vegan" | "halal" | "gluten_free" | ...
        "allergy",          # value: "nuts" | "shellfish" | ...
        "spice",            # value: "mild"
        "wheelchair",       # value: true
        "outdoor_seating",  # value: true
        "kid_friendly",     # value: true
        "vibe",             # value: "quiet" | "lively" | ...
        "other",            # value: free text
    ] = Field(description="Values: open_at = ISO datetime; price_max = 1-4; diet = vegetarian|vegan|halal|gluten_free; "
                          "allergy = nuts|shellfish|...; spice = mild; wheelchair, outdoor_seating, kid_friendly = true; "
                          "vibe = quiet|lively|...; other = free text.")
    value: str | int | bool | datetime
    strength: Literal["hard", "soft"] = Field(description="hard = must hold (rules places out); soft = nice to have (ranking only).")
    text: str = Field(description="The original phrasing, shown to the user.")
    provenance: Provenance


class Companion(BaseModel):
    """A place to find near each restaurant (dessert, boba, ...). Matched by a local spatial join."""
    category: Literal["dessert", "bubble_tea", "ice_cream", "bakery", "cafe", "bar", "park", "other"]
    other: str | None = Field(None, description="Free text when category is other.")
    within_m: int = Field(400, ge=50, le=3_000, description="Max straight-line distance from the restaurant, in meters.")
    required: bool = Field(False, description="true = drop restaurants without one; false = ranking boost only.")
    provenance: Provenance


class Override(BaseModel):
    """A learned hard constraint the user lifted for this request ("ignore the spicy thing tonight")."""
    constraint_key: str = Field(description="Key of the remembered constraint being lifted, e.g. spice.")
    member: str | None = Field(None, description="Roster id of whose constraint it is.")
    text: str = Field(description="What the user said, e.g. \"ignore the spicy thing tonight\".")


# ---------- the spec ----------

class ResolvedSpec(BaseModel):
    party: list[PartyMember] = Field(min_length=1)   # always includes the user
    anchors: list[Anchor] = Field(min_length=1)   # several = must be reachable from all (intersection)
    cuisines: list[Cuisine] = Field(default=[], description="Any of these. Empty = any cuisine.")
    constraints: list[Constraint] = []
    companions: list[Companion] = []
    max_results: int = Field(5, ge=1, le=20)
    overrides: list[Override] = Field(default=[], description="Remembered hard constraints the user lifted for this request.")
    unmapped: list[str] = Field(default=[], description="Parts of the request the spec can't express.")

    def member_ids(self) -> list[str]:
        """Roster ids in the party: whose memory and hard constraints apply."""
        return [m.id for m in self.party if m.id]

    def hard(self) -> list[Constraint]:
        return [c for c in self.constraints if c.strength == "hard"]

    def soft(self) -> list[Constraint]:
        return [c for c in self.constraints if c.strength == "soft"]


class SpecInput(ResolvedSpec):
    """What the model sends to `find_restaurants`. Looser than ResolvedSpec: party and anchors may be
    empty (variant B: the user didn't name anyone or any place). build_spec turns it into a
    ResolvedSpec by adding the user, the current location, memory and defaults."""
    party: list[PartyMember] = Field(default=[], description="People going.")
    anchors: list[Anchor] = Field(default=[], description="Places to be reachable from. Several = reachable from all.")
