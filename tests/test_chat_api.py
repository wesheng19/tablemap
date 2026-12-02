"""Chat endpoints over HTTP with a scripted model (no network)."""

import json

import pytest
from fastapi.testclient import TestClient

from geo_agent.agent.loop import Agent
from geo_agent.agent.trace import Tracer
from geo_agent.context.memory import InMemoryStore, personal_ns
from geo_agent.web.server import create_app
from tests.test_agent import NoGeo, ScriptedLLM, call, fake_find

PW = "correct horse battery"


def events(response) -> list[tuple[str, dict]]:
    out = []
    for chunk in response.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in chunk.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


@pytest.fixture
def setup(tmp_path):
    store = InMemoryStore()
    llm = ScriptedLLM([])

    def make_agent(household, st):
        return Agent(household, st, llm=llm, variant="B", geo=NoGeo(), find_fn=fake_find,
                     tracer_factory=lambda sid, meta: Tracer(sid, meta, directory=tmp_path / "traces"))

    app = create_app(tmp_path / "app.sqlite", session_secret="test", store=store, make_agent=make_agent)
    client = TestClient(app)
    client.post("/api/auth/signup", json={"username": "alice", "password": PW, "display_name": "Alice"})
    return client, llm, store


SEARCH = [
    {"tool_calls": [call("find_restaurants", {"anchors": [{"text": "Millbrae Caltrain"}]})]},
    {"tool_calls": [call("render_map", {"picks": [{"place_id": "r1", "reasons": [{"text": "Closest"}]}]}, 1)]},
    {"content": "Royal Feast is closest."},
]


def test_chat_streams_progress_then_result(setup):
    client, llm, _ = setup
    llm.responses = list(SEARCH)
    evs = events(client.post("/api/chat", json={"message": "Chinese near Millbrae Caltrain"}))
    kinds = [k for k, _ in evs]
    assert kinds[0] == "progress" and kinds[-1] == "result" and "error" not in kinds
    result = evs[-1][1]
    assert result["reply"] == "Royal Feast is closest." and result["map"]["picks"][0]["candidate"]["name"] == "Royal Feast"

    state = client.get("/api/chat/state").json()
    assert [m["role"] for m in state["messages"]] == ["user", "assistant"] and state["map"]["picks"]


def test_chat_requires_sign_in(tmp_path):
    client = TestClient(create_app(tmp_path / "app.sqlite", session_secret="t", store=InMemoryStore()))
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401


def test_chats_are_private_to_their_user(setup):
    client, llm, _ = setup
    llm.responses = list(SEARCH)
    client.post("/api/chat", json={"message": "Chinese near Millbrae Caltrain"})
    # bob reuses alice's chat id in his own (validly signed) session: he must not see her chat
    bob = TestClient(client.app)
    bob.post("/api/auth/signup", json={"username": "bob", "password": PW, "display_name": "Bob"})
    assert bob.get("/api/chat/state").json()["messages"] == []


def test_feedback_is_saved_as_personal_memory(setup):
    client, llm, store = setup
    llm.responses = list(SEARCH)
    result = events(client.post("/api/chat", json={"message": "Chinese near Millbrae Caltrain"}))[-1][1]
    place_id = result["map"]["picks"][0]["candidate"]["place_id"]
    r = client.post("/api/feedback", json={"rating": "up", "chosen_place_id": place_id})
    assert r.status_code == 200 and any("Chose Royal Feast" in t for t in r.json()["saved"])
    assert client.post("/api/feedback", json={"chosen_place_id": "not-a-pick"}).status_code == 400

    uid = client.get("/api/auth/me").json()["user"]["id"]
    client.get("/api/chat/state")  # any request; the write happens in the background
    import time
    for _ in range(50):
        kinds = {d["metadata"]["kind"] for d in store.docs.get(personal_ns(uid), {}).values()}
        if {"feedback", "visit"} <= kinds:
            break
        time.sleep(0.02)
    assert {"feedback", "visit"} <= kinds


def test_memory_chip_undo(setup):
    client, llm, store = setup
    llm.responses = [
        {"tool_calls": [call("remember", {"text": "I like quiet places", "scope": "personal",
                                          "about_member": client.get("/api/auth/me").json()["user"]["id"], "kind": "preference"})]},
        {"content": "Noted."},
    ]
    result = events(client.post("/api/chat", json={"message": "I like quiet places"}))[-1][1]
    chip = result["chips"][0]
    assert chip["about"] == "you"
    assert client.post("/api/memory/undo", json={"doc_id": chip["doc_id"]}).json() == {"ok": True}
    assert client.post("/api/memory/undo", json={"doc_id": chip["doc_id"]}).status_code == 404


def test_new_chat_starts_empty(setup):
    client, llm, _ = setup
    llm.responses = list(SEARCH)
    client.post("/api/chat", json={"message": "Chinese near Millbrae Caltrain"})
    client.post("/api/chat/new")
    assert client.get("/api/chat/state").json() == {"messages": [], "map": None}
