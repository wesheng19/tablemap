"""Voice: speech in and out around the chat, with ElevenLabs (optional; off without a key).

- GET  /api/voice/config       {enabled}: the page shows the mic only when voice is on
- POST /api/voice/transcribe   raw audio body (audio/webm, audio/mp4, ...) -> {text}   (Scribe)
- POST /api/voice/speak        {text} -> audio/mpeg                                    (Flash TTS)

The agent is unchanged: a transcript goes to /api/chat like typed text, and the page speaks a short
summary of the reply (`spoken_summary`, sent as `speech` in the chat result), not the whole reply,
which is written to be read and would use up the free plan's characters quickly.

The API key stays on the server. Both endpoints need a signed-in session. Text to speak is capped,
and short phrases (progress lines repeat) are cached so they cost characters once per process.

Settings (.env): ELEVENLABS_API_KEY; optional ELEVENLABS_VOICE_ID, ELEVENLABS_TTS_MODEL,
ELEVENLABS_STT_MODEL.
"""

import logging
import os
import re
import threading
from collections import OrderedDict

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..agent.loop import TurnResult
from ..auth.api import current_user
from ..auth.service import User
from ..geo.geometry import SPEED_M_PER_MIN

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/voice")

BASE = "https://api.elevenlabs.io"
DEFAULT_VOICE = "SAz9YHcvj6GT2YYXdXww"     # premade "River" (conversational); library voices need a paid plan
DEFAULT_TTS_MODEL = "eleven_flash_v2_5"     # ~75-100 ms, half the credits of v3 / Multilingual v2
DEFAULT_STT_MODEL = "scribe_v2"
MAX_SPEAK_CHARS = 400
MAX_AUDIO_BYTES = 5 * 1024 * 1024           # minutes of opus; a spoken request is a few seconds
MIN_AUDIO_BYTES = 1000
CACHE_ENTRIES, CACHE_MAX_CHARS = 64, 120


class VoiceError(Exception):
    pass


class ElevenLabs:
    """A small client for the two calls we need. Never logs the key."""

    def __init__(self, api_key: str, voice_id: str | None = None, tts_model: str | None = None,
                 stt_model: str | None = None, http: httpx.Client | None = None):
        self.voice_id = voice_id or DEFAULT_VOICE
        self.tts_model = tts_model or DEFAULT_TTS_MODEL
        self.stt_model = stt_model or DEFAULT_STT_MODEL
        self.http = http or httpx.Client(base_url=BASE, timeout=30.0)
        self.headers = {"xi-api-key": api_key}
        self._cache: OrderedDict[str, bytes] = OrderedDict()
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls) -> "ElevenLabs | None":
        key = os.environ.get("ELEVENLABS_API_KEY")
        if not key:
            return None
        return cls(key, os.environ.get("ELEVENLABS_VOICE_ID"), os.environ.get("ELEVENLABS_TTS_MODEL"),
                   os.environ.get("ELEVENLABS_STT_MODEL"))

    def transcribe(self, audio: bytes, content_type: str) -> str:
        ext = {"audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg", "audio/wav": "wav",
               "audio/mpeg": "mp3"}.get(content_type.split(";")[0].strip(), "webm")
        r = self._post("/v1/speech-to-text", data={"model_id": self.stt_model},
                       files={"file": (f"speech.{ext}", audio, content_type)})
        return (r.json().get("text") or "").strip()

    def speak(self, text: str) -> bytes:
        cacheable = len(text) <= CACHE_MAX_CHARS
        if cacheable:
            with self._lock:
                if text in self._cache:
                    self._cache.move_to_end(text)
                    return self._cache[text]
        r = self._post(f"/v1/text-to-speech/{self.voice_id}", params={"output_format": "mp3_44100_64"},
                       json={"text": text, "model_id": self.tts_model})
        audio = r.content
        if cacheable:
            with self._lock:
                self._cache[text] = audio
                while len(self._cache) > CACHE_ENTRIES:
                    self._cache.popitem(last=False)
        return audio

    def _post(self, path: str, **kw) -> httpx.Response:
        try:
            r = self.http.post(path, headers=self.headers, **kw)
        except httpx.HTTPError as e:
            raise VoiceError(f"ElevenLabs unreachable: {type(e).__name__}") from None
        if r.status_code >= 400:
            detail = r.text[:300]
            log.warning("ElevenLabs %s returned %s: %s", path.split("/")[2], r.status_code, detail)
            if "paid_plan_required" in detail:
                raise VoiceError("This voice needs a paid plan: set ELEVENLABS_VOICE_ID to a premade voice.")
            if r.status_code in (401, 402, 429) or "quota" in detail.lower():
                raise VoiceError("Voice is unavailable right now (ElevenLabs key or free quota).")
            raise VoiceError("Voice request failed.")
        return r


# ---------- what to say ----------

def spoken_summary(res: TurnResult) -> str:
    """A short spoken version of a turn: the top pick with its walk time and a nearby treat, or the
    reply's first sentences when there's no map (a question, a remembered fact)."""
    reply = _plain(res.reply)
    if not res.map or not res.map.picks:
        return _first_sentences(reply, 2, 300)
    top = res.map.picks[0].candidate
    parts = [f"Top pick: {top.name}"]
    if top.distance_m and res.map.spec.anchors:
        mode = res.map.spec.anchors[0].travel.mode
        mins = max(1, round(top.distance_m[0] / SPEED_M_PER_MIN[mode]))
        verb = {"walk": "walk", "bicycle": "bike ride", "drive": "drive"}[mode]
        parts[0] += f", about {mins} minute{'s' if mins != 1 else ''} {verb} away"
    parts[0] += "."
    if top.companions:
        h = min(top.companions, key=lambda h: h.distance_m)
        parts.append(f"{h.name} is close by for {h.category.replace('_', ' ')}.")
    more = len(res.map.picks) - 1
    if more:
        parts.append(f"{more} more on the map.")
    first = _first_sentences(reply, 1, 160)
    if first and top.name.lower() not in first.lower():   # a caveat or question worth hearing
        parts.insert(0, first)
    return " ".join(parts)[:MAX_SPEAK_CHARS]


def _plain(text: str) -> str:
    text = re.sub(r"[*_`#>]+", "", text or "")
    return re.sub(r"\s+", " ", text).strip()


def _first_sentences(text: str, n: int, limit: int) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", text)
    out = " ".join(sentences[:n]).strip()
    if len(out) > limit:
        out = out[:limit].rsplit(" ", 1)[0] + "…"
    return out


# ---------- endpoints ----------

class SpeakBody(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_SPEAK_CHARS)


def voice(request: Request) -> ElevenLabs | None:
    return getattr(request.app.state, "voice", None)


def require_voice(v: ElevenLabs | None = Depends(voice)) -> ElevenLabs:
    if v is None:
        raise HTTPException(404, "Voice is off: set ELEVENLABS_API_KEY.")
    return v


@router.get("/config")
def config(user: User = Depends(current_user), v: ElevenLabs | None = Depends(voice)) -> dict:
    return {"enabled": v is not None}


@router.post("/transcribe")
async def transcribe(request: Request, user: User = Depends(current_user), v: ElevenLabs = Depends(require_voice)) -> dict:
    content_type = request.headers.get("content-type", "")
    if not content_type.startswith("audio/"):
        raise HTTPException(415, "Send the recording as audio.")
    audio = await request.body()
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "That recording is too long.")
    if len(audio) < MIN_AUDIO_BYTES:
        return {"text": ""}
    try:
        return {"text": await run_in_threadpool(v.transcribe, audio, content_type)}
    except VoiceError as e:
        raise HTTPException(502, str(e)) from None


@router.post("/speak")
def speak(body: SpeakBody, user: User = Depends(current_user), v: ElevenLabs = Depends(require_voice)) -> Response:
    try:
        audio = v.speak(body.text.strip())
    except VoiceError as e:
        raise HTTPException(502, str(e)) from None
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
