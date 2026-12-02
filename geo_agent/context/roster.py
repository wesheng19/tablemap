"""Household roster (DESIGN.md section 1 notes): who is who.

Kept local and structured: memory facts are tagged with these ids, so identity must never depend
on fuzzy search. Relations are per speaker: user_b is user_a's "wife", user_a is user_b's "husband".
"""

import json
from pathlib import Path

from pydantic import BaseModel

DEFAULT_ROSTER = Path(__file__).resolve().parents[2] / "household" / "roster.json"


class Member(BaseModel):
    id: str
    name: str
    is_user: bool = True                  # False: no account (e.g. a child), still a member
    relations: dict[str, str] = {}        # speaker id -> what that speaker calls this member


class Household(BaseModel):
    id: str
    name: str
    members: list[Member]

    def member(self, member_id: str) -> Member | None:
        return next((m for m in self.members if m.id == member_id), None)

    def find(self, speaker_id: str, mention: str) -> list[Member]:
        """Members a speaker could mean by `mention` ("my wife", "our daughter", "Kai").
        Empty = unknown (guest or new member); several = ambiguous (ask)."""
        m = mention.lower().strip()
        for prefix in ("my ", "our "):
            m = m.removeprefix(prefix)
        if m in ("me", "i", "myself"):
            return [x for x in self.members if x.id == speaker_id]
        return [
            x for x in self.members
            if x.id != speaker_id and (x.name.lower() == m or x.relations.get(speaker_id, "").lower() == m)
        ]

    def label(self, member_id: str, speaker_id: str) -> str:
        """How to refer to a member when talking to the speaker: "Jordan (your wife)"."""
        if member_id == speaker_id:
            return "you"
        x = self.member(member_id)
        if x is None:
            return member_id
        rel = x.relations.get(speaker_id)
        return f"{x.name} (your {rel})" if rel else x.name

    def describe_for(self, speaker_id: str) -> str:
        """The roster as the speaker sees it, for the fixed part of the prompt."""
        lines = []
        for x in self.members:
            if x.id == speaker_id:
                lines.append(f"- {x.id}: {x.name} (the user you are talking to)")
            else:
                rel = x.relations.get(speaker_id)
                lines.append(f"- {x.id}: {x.name}{f', their {rel}' if rel else ''}{'' if x.is_user else ' (no account)'}")
        return f"Household '{self.name}' (id {self.id}):\n" + "\n".join(lines)


def load_household(path: Path = DEFAULT_ROSTER) -> Household:
    return Household.model_validate(json.loads(path.read_text()))
