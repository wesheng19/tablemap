"""Voice probe: checks the ElevenLabs key, the plan's remaining characters and the voice, then does a
round trip (speak a sentence, transcribe it back). Costs ~60 characters and a few seconds of Scribe.

Usage: uv run python -m scripts.probe_elevenlabs
The audio is saved to scripts/out/ (gitignored).
"""

import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

from geo_agent.web.voice import BASE, ElevenLabs, VoiceError

load_dotenv()
OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)
SENTENCE = "Top pick: Royal Feast, about six minutes walk from Millbrae Caltrain."


def main() -> None:
    v = ElevenLabs.from_env()
    if v is None:
        sys.exit("ELEVENLABS_API_KEY is not set in .env")
    headers = {"xi-api-key": os.environ["ELEVENLABS_API_KEY"]}

    r = httpx.get(f"{BASE}/v1/user/subscription", headers=headers, timeout=20)
    if r.status_code == 200:
        s = r.json()
        print(f"plan: {s.get('tier')}  characters used: {s.get('character_count')} / {s.get('character_limit')}")
    else:
        print(f"subscription: HTTP {r.status_code} (a key without the user_read permission can't read this)")

    r = httpx.get(f"{BASE}/v1/voices/{v.voice_id}", headers=headers, timeout=20)
    if r.status_code == 200:
        print(f"voice: {r.json().get('name')} ({v.voice_id}, {r.json().get('category')})")
    else:
        print(f"voice {v.voice_id}: HTTP {r.status_code}; pick another with ELEVENLABS_VOICE_ID "
              "(a premade voice: GET /v2/voices, category premade)")

    try:
        audio = v.speak(SENTENCE)
        (OUT / "probe_tts.mp3").write_bytes(audio)
        print(f"tts ({v.tts_model}): {len(audio)} bytes -> scripts/out/probe_tts.mp3")
        text = v.transcribe(audio, "audio/mpeg")
        print(f"stt ({v.stt_model}): {text!r}")
    except VoiceError as e:
        sys.exit(f"failed: {e}")


if __name__ == "__main__":
    main()
