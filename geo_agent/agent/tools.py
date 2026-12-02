"""Tool definitions the model sees (DESIGN.md section 1 + section 5: specifics live here, policy in
the prompt).

Each tool's input is a pydantic model: the same model validates the model's arguments at run time
and generates the JSON schema sent to the provider (OpenAI-style function tools; DeepSeek is
compatible). Schemas are flattened (no $ref) for provider compatibility.
"""

import copy
from typing import Literal

from pydantic import BaseModel, Field

from ..spec import Constraint, SpecInput
from .prompt import Variant


class Reason(BaseModel):
    text: str = Field(description="One short line shown to the user, e.g. \"4-min walk from the station\".")
    memory_ids: list[str] = Field(default=[], description="Ids of the memories this reason relies on (from the turn context). Empty if none.")


class MapPick(BaseModel):
    place_id: str = Field(description="A place_id from the latest find_restaurants candidates. Anything else is rejected.")
    reasons: list[Reason] = Field(min_length=1, max_length=3)


class RenderMapInput(BaseModel):
    picks: list[MapPick] = Field(min_length=1, max_length=20, description="In rank order, best first.")


class RememberInput(BaseModel):
    text: str = Field(description="The fact in the person's own words, e.g. \"I can't handle spicy food\".")
    scope: Literal["personal", "household"] = Field(description="personal = only this user sees it; household = shared with the family.")
    about_member: str = Field(description="Roster id of the person the fact is about.")
    kind: Literal["constraint", "preference", "visit", "fact"] = Field(
        description="constraint = must always hold (allergy, can't eat spicy); preference = nice to have; visit = went somewhere; fact = other.")
    key: Constraint.model_fields["key"].annotation | None = Field(  # type: ignore[valid-type]
        default=None, description="Constraints only: which spec constraint key this is.")
    value: str | int | bool | None = Field(default=None, description="Constraints only, e.g. \"mild\" for spice, \"nuts\" for allergy.")


class GeocodeInput(BaseModel):
    query: str = Field(description="A place name or address, e.g. \"Hillsdale Shopping Center, San Mateo\".")


class SearchPlacesInput(BaseModel):
    what: str = Field(description="A companion category (dessert, bubble_tea, ice_cream, bakery, cafe, bar) or an OpenStreetMap cuisine value (e.g. ramen).")
    lat: float
    lon: float
    radius_m: int = Field(800, ge=50, le=3000)
    limit: int = Field(10, ge=1, le=30)


class LatLon(BaseModel):
    lat: float
    lon: float


class TravelTimeInput(BaseModel):
    origins: list[LatLon] = Field(min_length=1, max_length=10)
    destinations: list[LatLon] = Field(min_length=1, max_length=10)
    mode: Literal["walk", "drive", "bicycle"] = "walk"


class PlaceDetailsInput(BaseModel):
    place_id: str


TOOLS: dict[str, tuple[type[BaseModel], str]] = {
    "find_restaurants": (SpecInput,
        "Search restaurants for a spec. Resolves anchors, computes the reachable area, filters on cuisine and "
        "hard constraints, finds companion places nearby, and scores what's left. Returns: the resolved spec, "
        "resolved anchors (with geocoding confidence), candidates (place_id, name, cuisines, distance, per-check "
        "verdicts with reasons, companions, score), excluded places with reasons, and warnings. Does not choose picks."),
    "render_map": (RenderMapInput,
        "Show picks on the user's map with reasons, replacing what is there. Use only place_ids from the latest "
        "find_restaurants result. Call once per search, after choosing."),
    "remember": (RememberInput,
        "Save a lasting fact about a household member to long-term memory. Constraints need key and value. "
        "Saying the same constraint again updates it. The user sees a chip and can undo a household share."),
    "geocode": (GeocodeInput,
        "Find coordinates for a place name or address. Returns up to 5 matches with type and confidence. "
        "For anchors a spec can't express on its own (e.g. a point between two places)."),
    "search_places": (SearchPlacesInput,
        "List places of one kind near a point, closest first, with distance. For questions outside a restaurant "
        "search (e.g. \"is there boba near #2?\")."),
    "travel_time": (TravelTimeInput,
        "Travel times and distances from each origin to each destination by walk, drive or bicycle."),
    "place_details": (PlaceDetailsInput,
        "All known data for one place (OpenStreetMap tags: hours, cuisine, address, website, diet tags if any)."),
}


def tool_schemas(variant: Variant) -> list[dict]:
    """OpenAI-style function tool definitions for the given build-spec variant."""
    out = []
    for name, (model, description) in TOOLS.items():
        params = flatten_schema(model.model_json_schema())
        if name == "find_restaurants" and variant == "B":
            params = drop_property(params, "provenance")  # B: the model states, code sets provenance
            params = unrequire(params, "travel")          # B: code adds the default travel limit
        out.append({"type": "function", "function": {"name": name, "description": description, "parameters": params}})
    return out


def flatten_schema(schema: dict) -> dict:
    """Inline $ref/$defs and drop titles and class docstrings (written for developers, not the model).
    Field descriptions are kept: those are written for the model."""
    defs = {k: {kk: vv for kk, vv in v.items() if kk != "description"} for k, v in schema.get("$defs", {}).items()}
    schema = {k: v for k, v in schema.items() if k != "description"}

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                ref = node["$ref"].split("/")[-1]
                merged = {**copy.deepcopy(defs[ref]), **{k: v for k, v in node.items() if k != "$ref"}}
                return walk(merged)
            return {k: walk(v) for k, v in node.items() if k not in ("$defs", "title")}
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(schema)


def drop_property(schema: dict, prop: str) -> dict:
    def walk(node):
        if isinstance(node, dict):
            node = {k: walk(v) for k, v in node.items()}
            if isinstance(node.get("properties"), dict) and prop in node["properties"]:
                node["properties"] = {k: v for k, v in node["properties"].items() if k != prop}
                if "required" in node:
                    node["required"] = [r for r in node["required"] if r != prop]
            return node
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(schema)


def unrequire(schema: dict, prop: str) -> dict:
    """Make `prop` optional wherever it is required."""
    def walk(node):
        if isinstance(node, dict):
            node = {k: walk(v) for k, v in node.items()}
            if isinstance(node.get("required"), list) and prop in node["required"]:
                node["required"] = [r for r in node["required"] if r != prop]
            return node
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(schema)
