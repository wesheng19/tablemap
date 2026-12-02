"""Agent tests (no network): build_spec variants, tool executors, and the loop with a scripted model."""

import json

import pytest

from geo_agent.agent.build_spec import SpecError, build_spec
from geo_agent.agent.llm import LLMResponse
from geo_agent.agent.loop import Agent
from geo_agent.agent.trace import Tracer
from geo_agent.context.memory import HardConstraint, InMemoryStore, Recall, household_ns
from geo_agent.context.roster import load_household
from geo_agent.search.find import Candidate, FindResult, ResolvedAnchor

HH = load_household()
SPICY = HardConstraint(member="user_b", key="spice", value="mild", text="I can't handle spicy food",
                       scope="household", doc_id="constraint:user_b:spice")
RECALL = Recall(constraints=[SPICY])
HERE = (37.6003, -122.3867)


def B(args, recall=RECALL, location=HERE):
    return build_spec("B", args, user_id="user_a", household=HH, recall=recall, location=location)


# ---------- build_spec ----------

def test_b_fills_provenance_user_location_travel_and_memory():
    built = B({"party": [{"id": "user_b", "as_said": "my wife"}], "cuisines": [{"broad": ["chinese"], "specific": "sichuan"}]})
    s = built.spec
    assert [m.id for m in s.party] == ["user_a", "user_b"]
    assert s.anchors[0].lat == HERE[0] and s.anchors[0].provenance.source == "location"
    assert s.cuisines[0].provenance.source == "stated"
    hard = s.hard()
    assert len(hard) == 1 and hard[0].provenance.ref == "constraint:user_b:spice"
    assert any("merged from memory" in c.why for c in built.changes)


def test_b_only_applies_constraints_of_people_in_the_party():
    assert B({}).spec.hard() == []   # user_b isn't coming


def test_b_respects_overrides():
    built = B({"party": [{"id": "user_b"}], "overrides": [{"constraint_key": "spice", "member": "user_b", "text": "ignore it tonight"}]})
    assert built.spec.hard() == []


def test_b_default_travel_when_not_stated():
    s = B({"anchors": [{"text": "Millbrae Caltrain"}]}).spec
    assert s.anchors[0].travel.minutes == 15 and s.anchors[0].travel.provenance.source == "default"


def test_c_re_adds_a_dropped_hard_constraint_and_a_trusts_the_model():
    args = {"party": [{"id": "user_a", "provenance": {"source": "default"}}, {"id": "user_b", "provenance": {"source": "stated"}}],
            "anchors": [{"text": "Millbrae Caltrain", "provenance": {"source": "stated"},
                         "travel": {"minutes": 10, "provenance": {"source": "stated"}}}]}
    c = build_spec("C", args, user_id="user_a", household=HH, recall=RECALL, location=None)
    assert len(c.spec.hard()) == 1 and "dropped" in c.changes[0].why
    a = build_spec("A", args, user_id="user_a", household=HH, recall=RECALL, location=None)
    assert a.spec.hard() == [] and a.changes == []


def test_spec_errors_are_messages_for_the_model():
    with pytest.raises(SpecError, match="ask the user where"):
        B({}, location=None)
    with pytest.raises(SpecError, match="Unknown party member"):
        B({"party": [{"id": "user_zz"}]})


def test_empty_party_entries_are_dropped():
    assert [m.id for m in B({"party": [{}]}).spec.party] == ["user_a"]


# ---------- the loop, with a scripted model ----------

def candidate(pid, name):
    return Candidate(place_id=pid, name=name, lat=37.6, lon=-122.387, cuisines=["chinese"], address=None, opening_hours=None,
                     distance_m=[100], cuisine_match=None, cuisine_why=None, checks=[], companions=[], score=1.0, score_breakdown={})


def fake_find(spec):
    return FindResult(anchors=[ResolvedAnchor(label="Millbrae Caltrain", lat=37.6, lon=-122.387, reach_m=1200, area_method="radius")],
                      area={}, candidates=[candidate("geo-1", "Royal Feast"), candidate("geo-2", "Lai Lai")],
                      excluded=[], warnings=[], stats={})


def call(name, args, i=0):
    return {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class ScriptedLLM:
    def __init__(self, responses):
        self.responses, self.seen = list(responses), []

    def chat(self, messages, tools, deadline=None):
        self.seen.append(list(messages))  # snapshot: the loop keeps appending to the same list
        r = self.responses.pop(0)
        return LLMResponse(content=r.get("content"), tool_calls=r.get("tool_calls", []), usage={"total_tokens": 10}, ms=1)


class NoGeo:
    def geocode(self, query):
        return []

    def reverse_geocode(self, lat, lon):
        return {"name": "Millbrae Station", "city": "Millbrae"}


@pytest.fixture
def make_agent(tmp_path):
    def _make(responses, store=None, variant="B"):
        store = store or InMemoryStore()
        llm = ScriptedLLM(responses)
        agent = Agent(HH, store, llm=llm, variant=variant, geo=NoGeo(), find_fn=fake_find,
                      tracer_factory=lambda sid, meta: Tracer(sid, meta, directory=tmp_path))
        return agent, llm, store
    return _make


def test_search_turn_end_to_end(make_agent):
    store = InMemoryStore()
    store.put(household_ns(HH.id), SPICY.doc_id, SPICY.text,
              {"kind": "constraint", "member": "user_b", "key": "spice", "value": "mild", "strength": "hard", "text": SPICY.text})
    agent, llm, _ = make_agent([
        {"tool_calls": [call("find_restaurants", {"party": [{"id": "user_b", "as_said": "my wife"}],
                                                  "anchors": [{"text": "Millbrae Caltrain"}],
                                                  "cuisines": [{"broad": ["chinese"]}]})]},
        {"tool_calls": [call("render_map", {"picks": [{"place_id": "r2", "reasons": [
            {"text": "Mild dishes", "memory_ids": ["constraint:user_b:spice", "made-up-id"]}]}]}, 1)]},
        {"content": "Lai Lai is your best bet."},
    ], store=store)
    rt = agent.new_session("user_a")
    res = agent.run_turn(rt, "Chinese near Millbrae Caltrain with my wife", location=HERE)
    agent.finish(rt)

    assert res.reply == "Lai Lai is your best bet." and res.cut_short is None
    pick = res.map.picks[0]
    assert pick.candidate.name == "Lai Lai"                                   # r2 alias resolved
    assert [c.who for c in pick.reasons[0].citations] == ["Jordan (your wife)"]  # unknown id dropped
    assert rt.session.state.spec.hard()[0].provenance.ref == SPICY.doc_id     # harness updated state from the resolved spec
    assert [p.name for p in rt.session.state.picks] == ["Lai Lai"]
    assert rt.session.transcript[0] == {"role": "user", "content": "Chinese near Millbrae Caltrain with my wife"}
    assert "<turn_context>" in llm.seen[0][-1]["content"]                     # context only on the live message
    kinds = [json.loads(line)["kind"] for line in rt.tracer.path.read_text().splitlines()]
    assert {"recall", "model_call", "find", "tool_call", "turn_end", "end_turn"} <= set(kinds)


def test_render_map_rejects_unknown_places(make_agent):
    agent, llm, _ = make_agent([
        {"tool_calls": [call("find_restaurants", {"anchors": [{"text": "Millbrae"}]})]},
        {"tool_calls": [call("render_map", {"picks": [{"place_id": "r99", "reasons": [{"text": "x"}]}]}, 1)]},
        {"content": "Sorry."},
    ])
    rt = agent.new_session("user_a")
    res = agent.run_turn(rt, "food near Millbrae")
    tool_result = json.loads(llm.seen[2][-1]["content"])
    assert "Unknown place_id 'r99'" in tool_result["error"] and res.map is None


def test_remember_shows_a_chip_and_is_written_at_end_of_turn(make_agent):
    agent, _, store = make_agent([
        {"tool_calls": [call("remember", {"text": "I can't handle spicy food", "scope": "household", "about_member": "user_b",
                                          "kind": "constraint", "key": "spice", "value": "mild"})]},
        {"content": "Got it, shared with the family."},
    ])
    rt = agent.new_session("user_b")
    res = agent.run_turn(rt, "I can't handle spicy food")
    assert res.chips[0].scope == "household" and res.chips[0].about == "you"
    agent.finish(rt)
    assert store.list_constraints(household_ns(HH.id))[0]["id"] == "constraint:user_b:spice"


def test_repeated_tool_call_cuts_the_turn_short(make_agent):
    same = {"tool_calls": [call("geocode", {"query": "Hillsdale"})]}
    agent, _, _ = make_agent([same, same, same])
    rt = agent.new_session("user_a")
    res = agent.run_turn(rt, "near Hillsdale")
    assert res.cut_short == "repeat" and res.stats["model_calls"] == 2
    assert rt.session.transcript[-1]["role"] == "assistant"


def test_travel_mode_without_a_limit_gets_the_default():
    built = B({"anchors": [{"text": "Millbrae Caltrain", "travel": {"mode": "drive"}}]})
    t = built.spec.anchors[0].travel
    assert (t.mode, t.minutes, t.provenance.source) == ("drive", 15, "default")
    assert any("no limit" in c.why for c in built.changes)


def test_ambiguous_mention_includes_everyone_it_could_mean():
    """Eval case 24: the model once kept one daughter and dropped the other's nut allergy."""
    from geo_agent.context.roster import Household
    hh = Household.model_validate({"id": "h", "name": "H", "members": [
        {"id": "user_a", "name": "Alex"},
        {"id": "user_c", "name": "Kai", "is_user": False, "relations": {"user_a": "daughter"}},
        {"id": "user_d", "name": "Mia", "is_user": False, "relations": {"user_a": "daughter"}}]})
    nuts = HardConstraint(member="user_d", key="allergy", value="nuts", text="Mia is allergic to nuts",
                          scope="household", doc_id="constraint:user_d:allergy")
    args = {"party": [{"id": "user_c", "as_said": "my daughter", "provenance": {"source": "stated"}}],
            "anchors": [{"text": "Millbrae Caltrain", "provenance": {"source": "stated"},
                         "travel": {"minutes": 15, "provenance": {"source": "default"}}}]}
    c = build_spec("C", args, user_id="user_a", household=hh, recall=Recall(constraints=[nuts]), location=None)
    assert {m.id for m in c.spec.party} == {"user_a", "user_c", "user_d"}
    assert [(h.key, h.provenance.member) for h in c.spec.hard()] == [("allergy", "user_d")]
    a = build_spec("A", args, user_id="user_a", household=hh, recall=Recall(constraints=[nuts]), location=None)
    assert {m.id for m in a.spec.party} == {"user_a", "user_c"}      # A stays model-only, for a fair comparison
