"""Voice endpoints and the spoken summary, with ElevenLabs mocked (no network)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from geo_agent.agent.loop import Agent
from geo_agent.agent.trace import Tracer
from geo_agent.context.memory import InMemoryStore
from geo_agent.web.server import create_app
from geo_agent.web.voice import ElevenLabs, spoken_summary
from tests.test_agent import NoGeo, ScriptedLLM, fake_find
from tests.test_chat_api import PW, SEARCH, events


class FakeElevenLabs:
    """Records requests; answers like the real API."""

    def __init__(self, status: int = 200):
        self.status, self.requests = status, []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": {"status": "quota_exceeded"}})
        if request.url.path == "/v1/speech-to-text":
            return httpx.Response(200, json={"text": " Sichuan near Millbrae Caltrain ", "language_code": "en"})
        return httpx.Response(200, content=b"ID3fake-mp3", headers={"content-type": "audio/mpeg"})

    def client(self) -> ElevenLabs:
        http = httpx.Client(base_url="https://api.elevenlabs.io", transport=httpx.MockTransport(self.handler))
        return ElevenLabs("test-key", http=http)


def make_client(tmp_path, voice):
    llm = ScriptedLLM([])

    def make_agent(household, st):
        return Agent(household, st, llm=llm, variant="B", geo=NoGeo(), find_fn=fake_find,
                     tracer_factory=lambda sid, meta: Tracer(sid, meta, directory=tmp_path / "traces"))

    app = create_app(tmp_path / "app.sqlite", session_secret="test", store=InMemoryStore(), make_agent=make_agent,
                     voice=voice)
    client = TestClient(app)
    client.post("/api/auth/signup", json={"username": "alice", "password": PW, "display_name": "Alice"})
    return client, llm


@pytest.fixture
def fake():
    return FakeElevenLabs()


def test_voice_is_off_without_a_key(tmp_path):
    client, _ = make_client(tmp_path, None)
    assert client.get("/api/voice/config").json() == {"enabled": False}
    assert client.post("/api/voice/speak", json={"text": "hi"}).status_code == 404


def test_voice_endpoints_require_sign_in(tmp_path, fake):
    client, _ = make_client(tmp_path, fake.client())
    client.post("/api/auth/logout", json={})
    assert client.get("/api/voice/config").status_code == 401
    assert client.post("/api/voice/speak", json={"text": "hi"}).status_code == 401
    assert client.post("/api/voice/transcribe", content=b"x" * 2000, headers={"content-type": "audio/webm"}).status_code == 401
    assert fake.requests == []


def test_transcribe_sends_audio_to_scribe(tmp_path, fake):
    client, _ = make_client(tmp_path, fake.client())
    r = client.post("/api/voice/transcribe", content=b"\x1aE\xdf\xa3" + b"0" * 2000,
                    headers={"content-type": "audio/webm;codecs=opus"})
    assert r.status_code == 200 and r.json() == {"text": "Sichuan near Millbrae Caltrain"}
    req = fake.requests[0]
    assert req.headers["xi-api-key"] == "test-key" and b"scribe_v2" in req.content and b"speech.webm" in req.content


def test_transcribe_rejects_non_audio_and_skips_tiny_clips(tmp_path, fake):
    client, _ = make_client(tmp_path, fake.client())
    assert client.post("/api/voice/transcribe", content=b"x" * 2000, headers={"content-type": "text/plain"}).status_code == 415
    assert client.post("/api/voice/transcribe", content=b"x" * 10, headers={"content-type": "audio/webm"}).json() == {"text": ""}
    assert fake.requests == []


def test_speak_returns_mp3_and_caches_short_phrases(tmp_path, fake):
    client, _ = make_client(tmp_path, fake.client())
    for _ in range(2):
        r = client.post("/api/voice/speak", json={"text": "Searching near Millbrae Caltrain…"})
        assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == b"ID3fake-mp3"
    assert len(fake.requests) == 1   # the repeat cost nothing
    assert fake.requests[0].url.path == "/v1/text-to-speech/SAz9YHcvj6GT2YYXdXww"
    assert b"eleven_flash_v2_5" in fake.requests[0].content


def test_speak_caps_length(tmp_path, fake):
    client, _ = make_client(tmp_path, fake.client())
    assert client.post("/api/voice/speak", json={"text": "a" * 401}).status_code == 422
    assert fake.requests == []


def test_quota_errors_are_reported_without_details(tmp_path):
    client, _ = make_client(tmp_path, FakeElevenLabs(status=401).client())
    r = client.post("/api/voice/speak", json={"text": "hello"})
    assert r.status_code == 502 and "quota" in r.json()["detail"] and "test-key" not in r.text


def test_chat_result_carries_a_short_spoken_summary(tmp_path, fake):
    client, llm = make_client(tmp_path, fake.client())
    llm.responses = list(SEARCH)
    result = events(client.post("/api/chat", json={"message": "Chinese near Millbrae Caltrain"}))[-1][1]
    speech = result["speech"]
    assert speech.startswith("Top pick: Royal Feast, about ") and "walk away." in speech
    assert len(speech) <= 400


def test_spoken_summary_without_a_map_uses_the_first_sentences():
    from geo_agent.agent.loop import TurnResult
    res = TurnResult(reply="Got it, I'll **remember** that. Christina can't handle spicy food. Anything else? More text.")
    assert spoken_summary(res) == "Got it, I'll remember that. Christina can't handle spicy food."
