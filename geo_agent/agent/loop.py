"""The loop (DESIGN.md section 3): one turn from the user's message to the reply.

  Phase A (recall, location label) -> assemble messages -> model <-> tools ... -> plain text reply
  -> after replying, in the background: end_turn (write facts, save conversation)

Limits are starting values to tune by experiment ([DECIDE] in sections 3 C and 6).
"""

import json
import os
import threading
import time
from typing import Callable

from pydantic import BaseModel

from ..context.assemble import gather_inputs, turn_context
from ..context.memory import MemoryStore
from ..context.roster import Household
from ..context.session import Session
from ..geo.geoapify import Geoapify
from ..search.find import FindResult, find_restaurants
from ..spec import ResolvedSpec
from ..web.mapview import MapPayload, build_payload
from .build_spec import Variant
from .executors import AgentSession, TurnScope, run_tool
from .llm import LLMError, make_llm
from .prompt import build_system_prompt
from .tools import tool_schemas
from .trace import Tracer

MAX_MODEL_CALLS = 6
TURN_BUDGET_S = 30   # ~4x the slowest turn in the evals (7 s)


class Chip(BaseModel):
    text: str
    scope: str
    about: str          # "Jordan (your wife)", "you"
    doc_id: str
    kind: str


class TurnResult(BaseModel):
    reply: str
    map: MapPayload | None = None
    chips: list[Chip] = []
    warnings: list[str] = []
    progress: list[str] = []
    cut_short: str | None = None        # "calls" | "time" | "repeat" | "llm_error"
    stats: dict = {}


class Agent:
    def __init__(self, household: Household, store: MemoryStore, llm=None, variant: Variant | None = None,
                 geo: Geoapify | None = None, find_fn: Callable[[ResolvedSpec], FindResult] | None = None,
                 tracer_factory: Callable[[str, dict], Tracer] | None = None):
        self.household = household
        self.store = store
        self.llm = llm or make_llm()
        self.variant: Variant = variant or os.environ.get("AGENT_VARIANT", "C")  # type: ignore[assignment]
        self._geo = geo
        self._find_fn = find_fn
        self.tracer_factory = tracer_factory or (lambda sid, meta: Tracer(sid, meta))

    def geo(self) -> Geoapify:
        if self._geo is None:
            self._geo = Geoapify()
        return self._geo

    def find(self, spec: ResolvedSpec) -> FindResult:
        return self._find_fn(spec) if self._find_fn else find_restaurants(spec, self.geo())

    # ----- sessions -----

    def new_session(self, user_id: str) -> AgentSession:
        if self.household.member(user_id) is None:
            raise ValueError(f"{user_id} is not in household {self.household.id}")
        session = Session(user_id=user_id, household_id=self.household.id)
        system = build_system_prompt(self.variant, self.household, user_id)
        tracer = self.tracer_factory(session.id, {"user": user_id, "variant": self.variant, "prompt_version": system.version})
        return AgentSession(session=session, system=system, tracer=tracer, variant=self.variant)

    def finish(self, rt: AgentSession) -> None:
        """Wait for the last end-of-turn write (e.g. before the process exits)."""
        if rt.flush_thread:
            rt.flush_thread.join()

    # ----- one turn -----

    def run_turn(self, rt: AgentSession, message: str, location: tuple[float, float] | None = None,
                 on_progress: Callable[[str], None] | None = None) -> TurnResult:
        self.finish(rt)  # the previous turn's writes must land before this turn changes state
        t0 = time.time()
        session, tracer = rt.session, rt.tracer
        tracer.turn += 1
        progress: list[str] = []

        def emit(text: str) -> None:
            progress.append(text)
            tracer.event("progress", text=text)
            if on_progress:
                on_progress(text)

        tracer.event("turn_start", message=message, location=location)

        # Phase A
        emit("Recalling what I know about your household…")
        ta = time.time()
        inputs = gather_inputs(session, self.store, message, location, self.geo() if location else None)
        tracer.event("recall", ms=round((time.time() - ta) * 1000), constraints=[c.doc_id for c in inputs.recall.constraints],
                     notes=len(inputs.recall.notes), profile=len(inputs.recall.profile), warnings=inputs.warnings)

        # assemble: the turn context goes with this message only; the transcript keeps the plain message
        messages = [{"role": "system", "content": rt.system.text}, *session.trimmed_transcript(),
                    {"role": "user", "content": f"{turn_context(inputs, session, self.household)}\n\n{message}"}]
        new_msgs: list[dict] = [{"role": "user", "content": message}]
        scope = TurnScope(rt=rt, household=self.household, inputs=inputs, store=self.store, geo=self.geo,
                          find_fn=self.find, emit=emit)
        tools = tool_schemas(rt.variant)

        reply, cut, calls, tokens, seen = None, None, 0, 0, set()
        while True:
            if calls >= MAX_MODEL_CALLS:
                cut = "calls"
                break
            if time.time() - t0 > TURN_BUDGET_S:
                cut = "time"
                break
            if calls == 0:
                emit("Thinking…")
            try:
                resp = self.llm.chat(messages, tools, deadline=t0 + TURN_BUDGET_S)
            except LLMError as e:
                tracer.event("model_error", error=str(e))
                cut = "llm_error"
                break
            calls += 1
            tokens += resp.usage.get("total_tokens", 0)
            tracer.event("model_call", n=calls, ms=resp.ms, attempts=resp.attempts, usage=resp.usage,
                         tool_calls=[c["function"]["name"] for c in resp.tool_calls], content=(resp.content or "")[:500])
            assistant = {"role": "assistant", "content": resp.content}
            if resp.tool_calls:
                assistant["tool_calls"] = resp.tool_calls
            messages.append(assistant)
            new_msgs.append(assistant)
            if not resp.tool_calls:
                reply = resp.content or ""
                break

            repeated = False
            for call in resp.tool_calls:  # in order: render_map may depend on find_restaurants in the same batch
                name, arguments = call["function"]["name"], call["function"].get("arguments") or "{}"
                sig = (name, _canonical(arguments))
                repeated |= sig in seen
                seen.add(sig)
                result = run_tool(name, arguments, scope)
                tool_msg = {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result, ensure_ascii=False)}
                messages.append(tool_msg)
                new_msgs.append(tool_msg)
            if repeated:
                cut = "repeat"
                break

        if reply is None:
            reply = self._fallback(rt, scope, cut)
            new_msgs.append({"role": "assistant", "content": reply})

        session.transcript.extend(new_msgs)
        chips = [Chip(text=f.text, scope=f.scope, about=self.household.label(f.about_member, session.user_id),
                      doc_id=f.doc_id, kind=f.kind) for f in scope.chips]
        stats = {"model_calls": calls, "tokens": tokens, "ms": round((time.time() - t0) * 1000)}
        tracer.event("turn_end", reply=reply, cut_short=cut, stats=stats, map_picks=[p.candidate.name for p in scope.map.picks] if scope.map else None)

        rt.flush_thread = threading.Thread(target=self._end_turn, args=(rt,), daemon=True)
        rt.flush_thread.start()
        return TurnResult(reply=reply, map=scope.map, chips=chips, warnings=inputs.warnings, progress=progress,
                          cut_short=cut, stats=stats)

    def _fallback(self, rt: AgentSession, scope: TurnScope, cut: str | None) -> str:
        if scope.map is not None:
            return "Your picks are on the map, but I ran out of time to write a summary. Ask me about any of them."
        if cut == "llm_error":
            return "Sorry, I couldn't reach the language model just now. Please try again."
        if scope.searched and scope.map is None and rt.last_find and rt.last_spec:
            scope.map = build_payload(rt.last_spec, rt.last_find)
            return "I couldn't finish choosing, so here are the best matches from my search."
        return "I couldn't finish that one. Could you rephrase or narrow it down?"

    def _end_turn(self, rt: AgentSession) -> None:
        errors = rt.session.end_turn(self.store)
        rt.tracer.event("end_turn", errors=errors, facts_written=[f.doc_id for f in rt.session.state.facts if f.written])


def _canonical(arguments: str) -> str:
    try:
        return json.dumps(json.loads(arguments), sort_keys=True)
    except json.JSONDecodeError:
        return arguments
