"""System prompt assembly (DESIGN.md section 5).

The prompt lives in prompts/*.md (versioned in git). Only the spec rules change per build-spec
variant: A and C fill the full spec, B only what the user stated. The version hash covers the
templates (not the per-user roster), so every trace can be tied to the exact prompt that produced it.
"""

import hashlib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ..context.assemble import fixed_context
from ..context.roster import Household

PROMPTS = Path(__file__).resolve().parent / "prompts"
Variant = Literal["A", "B", "C"]
SPEC_RULES_FILE: dict[str, str] = {"A": "spec_full.md", "B": "spec_stated.md", "C": "spec_full.md"}


class SystemPrompt(BaseModel):
    text: str
    variant: Variant
    version: str          # hash of the templates used


def build_system_prompt(variant: Variant, household: Household, user_id: str) -> SystemPrompt:
    template = (PROMPTS / "system.md").read_text()
    spec_rules = (PROMPTS / SPEC_RULES_FILE[variant]).read_text().strip()
    version = hashlib.sha256(f"{template}\n---\n{spec_rules}".encode()).hexdigest()[:12]
    text = template.replace("{{SPEC_RULES}}", spec_rules).replace("{{FIXED_CONTEXT}}", fixed_context(household, user_id))
    return SystemPrompt(text=text.strip(), variant=variant, version=version)
