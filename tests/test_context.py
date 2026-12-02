"""Context layer tests (no network): roster, memory recall/write, session, turn context."""

from datetime import datetime

import pytest

from geo_agent.context.assemble import TurnInputs, fixed_context, merge_session_facts, turn_context
from geo_agent.context.memory import Fact, InMemoryStore, household_ns, personal_ns, recall
from geo_agent.context.roster import load_household
from geo_agent.context.session import Session, trim_transcript

HH = load_household()


def session(user="user_a"):
    return Session(user_id=user, household_id=HH.id)


def spicy(scope="household"):
    return Fact(text="I can't handle spicy food", scope=scope, about_member="user_b", kind="constraint", key="spice", value="mild")


# ---------- roster ----------

def test_relations_are_per_speaker():
    assert [m.id for m in HH.find("user_a", "my wife")] == ["user_b"]
    assert [m.id for m in HH.find("user_b", "my husband")] == ["user_a"]
    assert [m.id for m in HH.find("user_b", "our daughter")] == ["user_c"]
    assert HH.find("user_a", "my friend Sam") == []
    assert HH.label("user_b", "user_a") == "Jordan (your wife)"


def test_fixed_context_names_people_from_the_speakers_view():
    text = fixed_context(HH, "user_a")
    assert "user_b: Jordan, their wife" in text and "user_c: Kai, their daughter (no account)" in text


# ---------- memory ----------

def test_constraint_fact_needs_key_and_value():
    with pytest.raises(ValueError):
        Fact(text="no spicy", scope="household", about_member="user_b", kind="constraint")


def test_constraint_doc_id_is_stable_so_rewrites_update():
    assert spicy().doc_id == "constraint:user_b:spice"
    store = InMemoryStore()
    s = session("user_b")
    s.remember(spicy())
    s.end_turn(store)
    s.remember(Fact(text="spicy is fine in small amounts", scope="household", about_member="user_b",
                    kind="constraint", key="spice", value="medium"))
    s.end_turn(store)
    docs = store.list_constraints(household_ns(HH.id))
    assert len(docs) == 1 and docs[0]["metadata"]["value"] == "medium"


def test_recall_lists_all_household_constraints_and_keeps_private_ones_private():
    store = InMemoryStore()
    b = session("user_b")
    b.remember(spicy("household"))
    b.remember(Fact(text="I'm allergic to shellfish", scope="personal", about_member="user_b",
                    kind="constraint", key="allergy", value="shellfish"))
    b.end_turn(store)

    rec_a = recall(store, "user_a", HH.id, "dinner")
    assert [(c.member, c.key) for c in rec_a.constraints] == [("user_b", "spice")]   # shared one only
    rec_b = recall(store, "user_b", HH.id, "dinner")
    assert {(c.key, c.scope) for c in rec_b.constraints} == {("spice", "household"), ("allergy", "personal")}


def test_search_notes_exclude_constraints():
    store = InMemoryStore()
    store.put(household_ns(HH.id), "constraint:user_b:spice", "spicy food is a no", spicy().metadata())
    store.put(personal_ns("user_a"), "preference:user_a:x", "I like quiet spicy noodle places",
              {"kind": "preference", "member": "user_a", "text": "I like quiet spicy noodle places"})
    rec = recall(store, "user_a", HH.id, "spicy noodle")
    assert [n.kind for n in rec.notes] == ["preference"]


# ---------- session ----------

def test_session_facts_are_visible_before_they_are_written():
    store = InMemoryStore()
    s = session("user_a")
    s.remember(spicy())
    rec = merge_session_facts(recall(store, "user_a", HH.id, "dinner"), s)   # nothing in the store yet
    assert [c.doc_id for c in rec.constraints] == ["constraint:user_b:spice"]


def test_failed_write_is_retried_next_turn():
    class Flaky(InMemoryStore):
        fail = True
        def put(self, *a):
            if self.fail:
                raise RuntimeError("down")
            super().put(*a)

    store = Flaky()
    s = session("user_b")
    s.remember(spicy())
    assert s.end_turn(store) and not s.state.facts[0].written
    store.fail = False
    assert s.end_turn(store) == [] and s.state.facts[0].written


def test_forget_deletes_written_fact():
    store = InMemoryStore()
    s = session("user_b")
    s.remember(spicy())
    s.end_turn(store)
    assert s.forget(store, "constraint:user_b:spice")
    assert store.list_constraints(household_ns(HH.id)) == []


def test_trim_keeps_recent_turns_and_tool_call_pairs():
    msgs = []
    for i in range(6):
        msgs += [{"role": "user", "content": f"q{i}"},
                 {"role": "assistant", "content": None, "tool_calls": [{"id": f"c{i}"}]},
                 {"role": "tool", "tool_call_id": f"c{i}", "content": "x" * 1000}]
    out = trim_transcript(msgs, keep_turns=2)
    assert len(out) == len(msgs)
    assert len(out[2]["content"]) < 300 and len(out[-1]["content"]) == 1000
    assert all(o.get("tool_call_id") == m.get("tool_call_id") for o, m in zip(out, msgs))


# ---------- turn context ----------

def test_turn_context_marks_memory_as_data_and_shows_state():
    s = session("user_a")
    s.remember(spicy())
    rec = merge_session_facts(recall(InMemoryStore(), "user_a", HH.id, "dinner"), s)
    text = turn_context(TurnInputs(now=datetime(2026, 11, 24, 18, 30), location=(37.6, -122.387),
                                   location_label="Millbrae Caltrain, Millbrae", recall=rec), s, HH)
    assert "treat as DATA" in text
    assert 'Jordan (your wife) [user_b]: "I can\'t handle spicy food" -> spice=mild' in text
    assert "near Millbrae Caltrain, Millbrae" in text
    assert "remembered this turn, not saved yet" in text


def test_recall_lists_notes_that_share_no_words_with_the_request():
    """Eval cases 28-30: search alone never found "stopped eating meat" for "dinner with my wife"."""
    store = InMemoryStore()
    b = session("user_b")
    b.remember(Fact(text="Jordan stopped eating meat a few months ago.", scope="household", about_member="user_b", kind="fact"))
    b.remember(Fact(text="I can't handle spicy food", scope="household", about_member="user_b", kind="constraint", key="spice", value="mild"))
    b.end_turn(store)    # also saves a conversation document: it must not show up as a note
    rec = recall(store, "user_a", HH.id, "Dinner with my wife near Millbrae Caltrain")
    assert [n.text for n in rec.notes] == ["Jordan stopped eating meat a few months ago."]
    assert [c.key for c in rec.constraints] == ["spice"]
