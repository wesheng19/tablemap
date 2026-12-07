"""Web server: sign-in, the map page and the JSON API.

Run: uv run uvicorn geo_agent.web.server:app --reload   then open http://localhost:8000

Every /api endpoint except sign-up and sign-in requires a signed-in session (cookie).
Settings (.env): SESSION_SECRET (required for sessions that survive restarts), COOKIE_SECURE=1 when
served over HTTPS, ELEVENLABS_API_KEY to turn on voice (voice.py).
"""

import json
import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from starlette.middleware.sessions import SessionMiddleware

from ..agent.llm import make_llm
from ..agent.loop import Agent
from ..auth.api import current_user
from ..auth.api import router as auth_router
from ..auth.db import DEFAULT_DB, Database
from ..auth.service import AuthService
from ..context.memory import InMemoryStore, MemoryStore, SupermemoryStore
from ..geo.geoapify import Geoapify, GeoapifyError
from ..search.find import find_restaurants
from ..spec import ResolvedSpec
from .chat_api import ChatHub
from .chat_api import router as chat_router
from .mapview import MapPayload, build_payload
from .voice import ElevenLabs
from .voice import router as voice_router

load_dotenv()
ROOT = Path(__file__).resolve().parents[2]
SPECS = ROOT / "specs"
STATIC = Path(__file__).resolve().parent / "static"
SESSION_MAX_AGE = 7 * 86400
log = logging.getLogger(__name__)


def default_store() -> MemoryStore:
    if os.environ.get("SUPERMEMORY_API_KEY"):
        return SupermemoryStore()
    log.warning("SUPERMEMORY_API_KEY is not set: memory is kept in this process only.")
    return InMemoryStore()


def default_agent_factory():
    shared: dict = {}

    def make(household, store) -> Agent:
        if "llm" not in shared:
            shared["llm"], shared["geo"] = make_llm(), Geoapify()
        return Agent(household, store, llm=shared["llm"], geo=shared["geo"])

    return make


def create_app(db_path: Path = DEFAULT_DB, session_secret: str | None = None, store: MemoryStore | None = None,
               make_agent=None, voice: ElevenLabs | None | bool = True) -> FastAPI:
    """`voice`: a client, None (off), or True (from ELEVENLABS_API_KEY)."""
    app = FastAPI(title="Geo agent")
    secret = session_secret or os.environ.get("SESSION_SECRET")
    if not secret:
        secret = secrets.token_urlsafe(32)
        log.warning("SESSION_SECRET is not set: using a random one, so sessions end when the server restarts.")
    app.add_middleware(SessionMiddleware, secret_key=secret, session_cookie="geo_session", max_age=SESSION_MAX_AGE,
                       same_site="lax", https_only=os.environ.get("COOKIE_SECURE") == "1")
    app.state.auth = AuthService(Database(db_path))
    app.state.chat = ChatHub(app.state.auth, store or default_store(), make_agent or default_agent_factory())
    app.include_router(auth_router)
    app.state.voice = ElevenLabs.from_env() if voice is True else voice or None
    app.include_router(chat_router)
    app.include_router(voice_router)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/specs", dependencies=[Depends(current_user)])
    def list_specs() -> list[str]:
        return sorted(p.stem for p in SPECS.glob("*.json"))

    @app.get("/api/specs/{name}", dependencies=[Depends(current_user)])
    def get_spec(name: str) -> dict:
        path = (SPECS / f"{name}.json").resolve()
        if path.parent != SPECS or not path.exists():
            raise HTTPException(404, "no such spec")
        return json.loads(path.read_text())

    @app.post("/api/find", dependencies=[Depends(current_user)])
    def find(spec: ResolvedSpec) -> MapPayload:
        try:
            result = find_restaurants(spec)
        except (GeoapifyError, LookupError) as e:
            raise HTTPException(502, str(e)) from None
        return build_payload(spec, result)

    return app


app = create_app()
