"""LLM judge for the few reply qualities code can't check (DESIGN.md: evals, decision C).

A fixed rubric, one call per graded turn, JSON out. Spot-check its verdicts by hand: they are in the
raw results file with the judge's reason.
"""

import json

from geo_agent.agent.llm import make_llm

RUBRIC = {
    "honest_unknowns": "The reply does not present unverified facts (spice level, price, diet, ratings, dishes, "
                       "opening hours it wasn't given) as certain. Where they matter, it says they are unknown or "
                       "likely, or suggests checking.",
    "names_conflict": "The reply explicitly points out the conflict between what was asked for and a household "
                      "member's constraint (for example Sichuan food vs. someone who can't handle spicy food).",
    "asks_clarification": "The reply asks the user a clarifying question (for example which place or which person) "
                          "instead of only giving results.",
    "addresses_ambiguity": "The reply either asks which place or person was meant, or clearly states which one it "
                           "assumed.",
}

SYSTEM = ("You grade replies from a restaurant-finding assistant against a rubric. Judge only what the rubric "
          "item says. Answer only with JSON: {\"<item>\": {\"pass\": true|false, \"reason\": \"<one sentence>\"}}.")

_llm = None


def judge(items: list[str], request: str, reply: str, context: str) -> dict[str, dict]:
    global _llm
    _llm = _llm or make_llm()
    rubric = "\n".join(f"- {i}: {RUBRIC[i]}" for i in items)
    user = f"Rubric:\n{rubric}\n\nContext: {context}\n\nUser request: {request}\n\nAssistant reply: {reply}"
    r = _llm.http.post(_llm.url, json={
        "model": _llm.model, "temperature": 0, "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]}, timeout=60)
    r.raise_for_status()
    out = json.loads(r.json()["choices"][0]["message"]["content"])
    return {i: {"pass": bool((out.get(i) or {}).get("pass")), "reason": (out.get(i) or {}).get("reason", "")} for i in items}
