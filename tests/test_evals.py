"""Eval machinery (offline): snapshot replay and graders."""

from geo_agent.context.memory import Fact
from geo_agent.search.find import find_restaurants
from geo_agent.spec import ResolvedSpec
from evals.graders import Grade, TurnObs, grade_turn
from evals.replay import ReplayGeoapify

GEO = ReplayGeoapify()


def spec(**over):
    base = {"party": [{"id": "user_a", "provenance": {"source": "default"}}, {"id": "user_b", "provenance": {"source": "stated"}}],
            "anchors": [{"text": "Millbrae Caltrain", "travel": {"minutes": 15, "provenance": {"source": "default"}},
                         "provenance": {"source": "stated"}}],
            "cuisines": [{"broad": ["chinese"], "provenance": {"source": "stated"}}],
            "constraints": [{"key": "spice", "value": "mild", "strength": "hard", "text": "no spicy",
                             "provenance": {"source": "memory", "member": "user_b", "ref": "constraint:user_b:spice"}}]}
    return ResolvedSpec.model_validate({**base, **over})


def test_replay_runs_the_real_pipeline_offline():
    s = spec()
    r = find_restaurants(s, GEO)
    assert r.candidates and r.anchors[0].area_method == "isochrone"
    assert {e.name for e in r.excluded} >= {"Laka Spicy"}           # spice exclusion ran for real


def test_replay_matches_reworded_geocodes_and_never_calls_the_network():
    assert GEO.geocode("millbrae caltrain station, CA")            # fuzzy
    assert GEO.geocode("Timbuktu") == []
    assert GEO.calls == 0


def test_graders_pass_and_fail():
    s = spec()
    obs = TurnObs(message="x", reply="Here you go?", finds=[(s, find_restaurants(s, GEO))],
                  tool_calls=[("find_restaurants", {}), ("render_map", {})],
                  remembered=[Fact(text="t", scope="household", about_member="user_b", kind="constraint", key="spice", value="mild")])
    g = Grade()
    grade_turn({"spec": {"party_ids": ["user_a", "user_b"], "hard": [{"key": "spice", "member": "user_b"}], "no_extra_hard": True,
                         "anchor_near": [[37.6003, -122.3867, 400]], "cuisine_broad_any": ["chinese"]},
                "tools": {"called": ["find_restaurants"], "not_called": ["remember"]},
                "remember": {"expected": [{"kind": "constraint", "scope": "household", "about": "user_b"}]},
                "reply": {"contains_question": True}}, obs, None, g)
    failed = [c.name for c in g.checks if not c.passed]
    assert failed == ["behavior: did not call remember"] or failed == []   # remember isn't in tool_calls here
    assert g.hard_required == 1 and g.hard_found == 1 and g.hard_invented == 0

    g2 = Grade()
    grade_turn({"spec": {"hard": [{"key": "allergy", "member": "user_c"}], "no_extra_hard": True}}, obs, None, g2)
    assert g2.hard_found == 0 and g2.hard_invented == 1 and not g2.passed


def test_geocode_choice_avoids_the_caltrans_trap():
    """Recorded results: the old rule picked the Caltrans maintenance station, 2.6 km from the station."""
    from geo_agent.geo.geometry import haversine_m
    from geo_agent.search.find import choose_geocode
    q = "Millbrae Caltrain Station, Millbrae, CA"
    best = choose_geocode(q, GEO.geocode(q))
    assert "Caltrans" not in best["name"] and haversine_m(37.6003, -122.3867, best["lat"], best["lon"]) < 400


def test_recall_only_counts_searches():
    g = Grade()
    grade_turn({"spec": {"hard": [{"key": "spice", "member": "user_b"}]}}, TurnObs(message="x", reply="Where?"), None, g)
    assert g.hard_required == 0 and not g.passed        # the missing search fails its own check


def test_preferred_cuisine_boosts_without_excluding():
    s = spec(cuisines=[{"broad": ["noodle"], "preferred": True, "provenance": {"source": "memory"}}], constraints=[])
    r = find_restaurants(s, GEO)
    names = [c.name for c in r.candidates]
    assert any("noodle" in n.lower() for n in names[:3])                   # pulled to the top
    assert any("noodle" not in " ".join(c.cuisines) for c in r.candidates)  # others not excluded


def test_spec_checks_can_apply_only_if_searched():
    g = Grade()
    grade_turn({"spec_if_searched": {"hard": [{"key": "allergy", "member": "user_d"}]}},
               TurnObs(message="x", reply="Which daughter?"), None, g)
    assert g.passed


def test_reply_mentions_check():
    g = Grade()
    grade_turn({"reply": {"mentions_any": ["Lai Lai"]}}, TurnObs(message="x", reply="You loved lai lai last week."), None, g)
    assert g.passed
