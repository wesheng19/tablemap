"""One real model call with the system prompt + tools: does the provider accept the schemas, and
does the model produce a valid find_restaurants call? No loop, no tool execution.

Usage: uv run python -m scripts.smoke_prompt [A|B|C]
"""

import json
import os
import sys
import time
from datetime import datetime

import httpx
from dotenv import load_dotenv

from geo_agent.agent.prompt import build_system_prompt
from geo_agent.agent.tools import TOOLS, tool_schemas
from geo_agent.context.assemble import TurnInputs, turn_context
from geo_agent.context.memory import HardConstraint, Recall
from geo_agent.context.roster import load_household
from geo_agent.context.session import Session

load_dotenv()
variant = sys.argv[1] if len(sys.argv) > 1 else "A"
hh = load_household()
session = Session(user_id="user_a", household_id=hh.id)
recall = Recall(constraints=[HardConstraint(member="user_b", key="spice", value="mild", text="I can't handle spicy food",
                                            scope="household", doc_id="constraint:user_b:spice")])
ctx = turn_context(TurnInputs(now=datetime(2026, 11, 25, 18, 0), location=(37.6003, -122.3867),
                              location_label="Millbrae Caltrain, Millbrae", recall=recall), session, hh)
user = "Dinner with my wife: Sichuan near Millbrae Caltrain, with dessert nearby, not too pricey."
system = build_system_prompt(variant, hh, "user_a")

t0 = time.time()
r = httpx.post("https://api.deepseek.com/chat/completions", timeout=90,
               headers={"Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}"},
               json={"model": "deepseek-chat", "temperature": 0,
                     "messages": [{"role": "system", "content": system.text},
                                  {"role": "user", "content": f"{ctx}\n\n{user}"}],
                     "tools": tool_schemas(variant)})
print(f"variant {variant}, prompt v{system.version}: HTTP {r.status_code} in {time.time() - t0:.1f}s")
if r.status_code != 200:
    sys.exit(r.text[:500])
body = r.json()
msg = body["choices"][0]["message"]
print("usage:", body.get("usage"))
print("text:", msg.get("content"))
for call in msg.get("tool_calls") or []:
    name, args = call["function"]["name"], json.loads(call["function"]["arguments"])
    model, _ = TOOLS[name]
    try:
        model.model_validate(args)
        verdict = "valid"
    except Exception as e:  # noqa: BLE001
        verdict = f"INVALID: {e}"
    print(f"\ntool call: {name} ({verdict})\n{json.dumps(args, indent=1)}")
