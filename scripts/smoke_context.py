"""Live smoke test of the context layer: real Supermemory + Geoapify, throwaway household id.

User B shares "can't handle spicy" with the household; user A's next turn must see it.
Cleans up everything it wrote. Usage: uv run python -m scripts.smoke_context
"""

import time

from geo_agent.context.assemble import fixed_context, gather_inputs, turn_context
from geo_agent.context.memory import Fact, SupermemoryStore, household_ns, personal_ns
from geo_agent.context.roster import load_household
from geo_agent.context.session import Session

HH = load_household()
HID = "smoke_test"
store = SupermemoryStore()

b = Session(user_id="user_b", household_id=HID)
b.add({"role": "user", "content": "I can't handle spicy food, please remember that for family dinners."})
b.remember(Fact(text="I can't handle spicy food", scope="household", about_member="user_b",
                kind="constraint", key="spice", value="mild"))
b.add({"role": "assistant", "content": "Got it, shared with your family."})
t0 = time.time()
print("user_b end_turn errors:", b.end_turn(store))

a = Session(user_id="user_a", household_id=HID)
inputs = gather_inputs(a, store, "dinner with my wife near Millbrae", location=(37.60011, -122.38701))
print(f"user_a recall {time.time() - t0:.1f}s after user_b's write\n")
print(fixed_context(HH, "user_a"), "\n")
print(turn_context(inputs, a, HH))

# clean up
for _ in range(20):  # delete needs the document to be done processing
    try:
        store.delete(household_ns(HID), ["constraint:user_b:spice"])
        store.delete(personal_ns("user_b"), [f"conversation:{b.id}"])
        print("\ncleaned up")
        break
    except Exception as e:  # noqa: BLE001
        time.sleep(3)
else:
    print("\ncleanup failed:", e)
