"""System prompt and tool definitions (no network)."""

import json

import pytest
from pydantic import ValidationError

from geo_agent.agent.prompt import build_system_prompt
from geo_agent.agent.tools import RenderMapInput, tool_schemas
from geo_agent.context.roster import load_household
from geo_agent.spec import ResolvedSpec, SpecInput

HH = load_household()


@pytest.mark.parametrize("variant", ["A", "B", "C"])
def test_prompt_renders_without_placeholders(variant):
    p = build_system_prompt(variant, HH, "user_a")
    assert "{{" not in p.text
    assert "## Household" in p.text and "the user you are talking to" in p.text
    assert 600 < len(p.text.split()) < 1400   # roughly 1,000-1,500 tokens


def test_prompt_version_changes_only_with_spec_rules():
    a, b, c = (build_system_prompt(v, HH, "user_a").version for v in "ABC")
    assert a == c and a != b
    assert build_system_prompt("A", HH, "user_b").version == a   # roster is not part of the version


def test_spec_rules_per_variant():
    assert "Fill in the complete spec" in build_system_prompt("A", HH, "user_a").text
    assert "Fill in only what the user stated" in build_system_prompt("B", HH, "user_a").text


def test_tool_schemas_are_flat_and_complete():
    for variant in "ABC":
        tools = tool_schemas(variant)
        names = [t["function"]["name"] for t in tools]
        assert names == ["find_restaurants", "render_map", "remember", "geocode", "search_places", "travel_time", "place_details"]
        text = json.dumps(tools)
        assert "$ref" not in text and "$defs" not in text and '"title"' not in text


def test_variant_b_has_no_provenance():
    assert "provenance" not in json.dumps(tool_schemas("B")[0])
    assert "provenance" in json.dumps(tool_schemas("A")[0])


def test_spec_input_is_looser_than_resolved_spec():
    assert SpecInput.model_validate({}).anchors == []
    with pytest.raises(ValidationError):
        ResolvedSpec.model_validate({})


def test_render_map_needs_a_reason_per_pick():
    with pytest.raises(ValidationError):
        RenderMapInput.model_validate({"picks": [{"place_id": "x", "reasons": []}]})
    ok = RenderMapInput.model_validate({"picks": [{"place_id": "x", "reasons": [{"text": "close"}]}]})
    assert ok.picks[0].reasons[0].memory_ids == []


def test_variant_b_travel_is_optional():
    anchor = tool_schemas("B")[0]["function"]["parameters"]["properties"]["anchors"]["items"]
    assert "travel" not in anchor.get("required", [])
    anchor_a = tool_schemas("A")[0]["function"]["parameters"]["properties"]["anchors"]["items"]
    assert "travel" in anchor_a["required"]
