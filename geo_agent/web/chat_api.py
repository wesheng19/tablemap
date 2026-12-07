"""Chat endpoints (DESIGN.md section 4).

- POST /api/chat           {message, location?} -> server-sent events: progress..., then result (or error);
                           the result carries `speech`, a short version for voice (voice.py)
- GET  /api/chat/state     the current chat (messages + map), to restore the page after a reload
- POST /api/chat/new       start a new chat
- POST /api/feedback       {rating?, chosen_place_id?}: the overall feedback row, once per search
- POST /api/memory/undo    {doc_id}: undo a memory chip from this chat

Chat sessions live in server memory, keyed by an id in the signed cookie and bound to the user, so
nobody can attach to someone else's chat. Identity comes from the cookie only.
"""

import json
import logging
import queue
import threading
from collections import OrderedDict
from typing import Callable, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..agent.executors import AgentSession
from ..agent.loop import Agent
from ..agent.prompt import build_system_prompt
from ..auth.api import auth_service, current_user
from ..auth.service import AuthService, User
from ..context.memory import Fact, MemoryStore
from ..spec import ResolvedSpec
from .voice import spoken_summary

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
MAX_SESSIONS = 500


class LatLon(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    location: LatLon | None = None


class FeedbackBody(BaseModel):
    rating: Literal["up", "down"] | None = None
    chosen_place_id: str | None = None


class UndoBody(BaseModel):
    doc_id: str


class ChatHub:
    """Holds chat sessions and builds an Agent per request (the roster can change between turns)."""

    def __init__(self, auth: AuthService, store: MemoryStore, make_agent: Callable[..., Agent]):
        self.auth, self.store, self.make_agent = auth, store, make_agent
        self.sessions: OrderedDict[str, AgentSession] = OrderedDict()
        self._lock = threading.Lock()

    def agent_for(self, user: User) -> Agent:
        return self.make_agent(self.auth.household_for(user.id), self.store)

    def current(self, request: Request, user: User) -> AgentSession | None:
        rt = self.sessions.get(request.session.get("chat", ""))
        return rt if rt and rt.session.user_id == user.id else None

    def session_for(self, request: Request, user: User, agent: Agent, new: bool = False) -> AgentSession:
        rt = None if new else self.current(request, user)
        if rt is None:
            rt = agent.new_session(user.id)
            with self._lock:
                self.sessions[rt.session.id] = rt
                while len(self.sessions) > MAX_SESSIONS:
                    self.sessions.popitem(last=False)
            request.session["chat"] = rt.session.id
        else:
            rt.system = build_system_prompt(rt.variant, agent.household, user.id)  # roster may have changed
            self.sessions.move_to_end(rt.session.id)
        return rt


def hub(request: Request) -> ChatHub:
    return request.app.state.chat


@router.post("/chat")
def chat(body: ChatBody, request: Request, user: User = Depends(current_user), h: ChatHub = Depends(hub)):
    agent = h.agent_for(user)
    rt = h.session_for(request, user, agent)   # before streaming: the cookie is set with the response headers
    location = (body.location.lat, body.location.lon) if body.location else None
    events: queue.Queue = queue.Queue()

    def work():
        with rt.lock:
            try:
                res = agent.run_turn(rt, body.message, location, on_progress=lambda t: events.put(("progress", {"text": t})))
                if res.map:
                    rt.last_map = res.map
                events.put(("result", {**res.model_dump(mode="json"), "speech": spoken_summary(res)}))
            except Exception:  # noqa: BLE001
                log.exception("chat turn failed")
                events.put(("error", {"message": "Something went wrong on our side. Please try again."}))
            finally:
                events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def stream():
        while (item := events.get()) is not None:
            kind, data = item
            yield f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/chat/state")
def chat_state(request: Request, user: User = Depends(current_user), h: ChatHub = Depends(hub)) -> dict:
    rt = h.current(request, user)
    if rt is None:
        return {"messages": [], "map": None}
    msgs = [{"role": m["role"], "text": m["content"]} for m in rt.session.transcript
            if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and m["content"].strip()]
    return {"messages": msgs, "map": rt.last_map.model_dump(mode="json") if rt.last_map else None}


@router.post("/chat/new")
def chat_new(request: Request, user: User = Depends(current_user), h: ChatHub = Depends(hub)) -> dict:
    rt = h.session_for(request, user, h.agent_for(user), new=True)
    return {"session": rt.session.id}


@router.post("/feedback")
def feedback(body: FeedbackBody, request: Request, user: User = Depends(current_user), h: ChatHub = Depends(hub)) -> dict:
    rt = h.current(request, user)
    if rt is None or rt.session.state.spec is None or not rt.session.state.picks:
        raise HTTPException(400, "Nothing to give feedback on yet.")
    summary = spec_summary(rt.session.state.spec)
    names = ", ".join(p.name for p in rt.session.state.picks)
    facts = []
    if body.rating:
        word = "good" if body.rating == "up" else "not good"
        facts.append(Fact(text=f"Found these picks {word} for {summary}: {names}", scope="personal",
                          about_member=user.id, kind="feedback"))
    if body.chosen_place_id:
        pick = next((p for p in rt.session.state.picks if p.place_id == body.chosen_place_id), None)
        if pick is None:
            raise HTTPException(400, "That place isn't one of the current picks.")
        facts.append(Fact(text=f"Chose {pick.name} for {summary}", scope="personal", about_member=user.id, kind="visit"))
    if not facts:
        raise HTTPException(400, "Give a rating or choose a place.")
    with rt.lock:
        agent = h.agent_for(user)
        agent.finish(rt)
        for f in facts:
            rt.session.remember(f)
        rt.tracer.event("feedback", rating=body.rating, chosen=body.chosen_place_id, facts=[f.text for f in facts])
        rt.flush_thread = threading.Thread(target=agent._end_turn, args=(rt,), daemon=True)
        rt.flush_thread.start()
    return {"saved": [f.text for f in facts]}


@router.post("/memory/undo")
def undo(body: UndoBody, request: Request, user: User = Depends(current_user), h: ChatHub = Depends(hub)) -> dict:
    rt = h.current(request, user)
    if rt is None:
        raise HTTPException(404, "No such memory in this chat.")
    with rt.lock:
        h.agent_for(user).finish(rt)
        ok = rt.session.forget(h.store, body.doc_id)
    if not ok:
        raise HTTPException(404, "No such memory in this chat.")
    rt.tracer.event("undo", doc_id=body.doc_id)
    return {"ok": True}


def spec_summary(spec: ResolvedSpec) -> str:
    cuisine = "/".join(c.specific or "/".join(c.broad) for c in spec.cuisines) or "any food"
    where = " and ".join(a.text or "current location" for a in spec.anchors)
    return f"{cuisine} near {where}"
