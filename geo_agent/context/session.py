"""The session: working state + transcript (DESIGN.md section 2 A).

- Working state = what the task is now: current spec, picks on the map, facts remembered this
  session. Structured, always current, rendered into every turn.
- Transcript = how we got here: OpenAI-style messages (DeepSeek is OpenAI-compatible). Trimmed:
  last few turns in full, older tool results shrunk.
- Facts remembered this session are read from here for the rest of the session, never from
  Supermemory, so its processing lag never matters. They are written at the end of each turn.
"""

import uuid

from pydantic import BaseModel, Field

from ..spec import ResolvedSpec
from .memory import Fact, MemoryStore, forget_fact, save_conversation, write_fact

KEEP_TURNS = 4            # user turns kept in full
OLD_TOOL_RESULT_CHARS = 160


class Pick(BaseModel):
    rank: int
    place_id: str
    name: str


class WorkingState(BaseModel):
    spec: ResolvedSpec | None = None
    picks: list[Pick] = []
    facts: list[Fact] = []          # remembered this session (written or not)


class Session(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    user_id: str
    household_id: str
    state: WorkingState = Field(default_factory=WorkingState)
    transcript: list[dict] = Field(default_factory=list)

    # ----- working state -----

    def remember(self, fact: Fact) -> Fact:
        """Add or replace a fact in working state (same doc id = same fact). Written at end of turn."""
        self.state.facts = [f for f in self.state.facts if f.doc_id != fact.doc_id] + [fact]
        return fact

    def forget(self, store: MemoryStore, doc_id: str) -> bool:
        """Undo a fact (e.g. the "shared with family" chip): drop it here, delete it in Supermemory."""
        fact = next((f for f in self.state.facts if f.doc_id == doc_id), None)
        if fact is None:
            return False
        self.state.facts = [f for f in self.state.facts if f.doc_id != doc_id]
        if fact.written:
            forget_fact(store, fact, self.user_id, self.household_id)
        return True

    def end_turn(self, store: MemoryStore) -> list[str]:
        """Write this turn's new facts and extend the saved conversation. Returns errors, never raises:
        a failed write stays unwritten in working state and is retried next turn."""
        errors = []
        for f in self.state.facts:
            if f.written:
                continue
            try:
                write_fact(store, f, self.user_id, self.household_id)
                f.written = True
            except Exception as e:  # noqa: BLE001 - memory writes must not break the conversation
                errors.append(f"remember '{f.text}': {e}")
        try:
            text = conversation_text(self.transcript)
            if text:
                save_conversation(store, self.user_id, self.id, text)
        except Exception as e:  # noqa: BLE001
            errors.append(f"save conversation: {e}")
        return errors

    # ----- transcript -----

    def add(self, message: dict) -> None:
        self.transcript.append(message)

    def trimmed_transcript(self, keep_turns: int = KEEP_TURNS) -> list[dict]:
        return trim_transcript(self.transcript, keep_turns)


def trim_transcript(messages: list[dict], keep_turns: int = KEEP_TURNS) -> list[dict]:
    """Keep the last `keep_turns` user turns in full; shrink older tool results. Message order and
    tool_call ids are kept intact (providers reject a tool call without its result)."""
    user_idx = [i for i, m in enumerate(messages) if m.get("role") == "user"]
    if len(user_idx) <= keep_turns:
        return list(messages)
    cutoff = user_idx[-keep_turns]
    out = []
    for i, m in enumerate(messages):
        if i < cutoff and m.get("role") == "tool":
            content = str(m.get("content", ""))
            if len(content) > OLD_TOOL_RESULT_CHARS:
                m = {**m, "content": content[:OLD_TOOL_RESULT_CHARS] + " … [older tool result trimmed]"}
        out.append(m)
    return out


def conversation_text(messages: list[dict]) -> str:
    """User and assistant text only (no tool payloads), for saving to personal memory."""
    lines = [f"{m['role']}: {m['content']}" for m in messages
             if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and m["content"].strip()]
    return "\n".join(lines)
