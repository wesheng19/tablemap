"""Supermemory probe: verify the v5 API shapes before building the memory layer on them.

Answers the two open questions in DESIGN.md section 2 D:
  1. Does a document show up in list/documents while still processing, or only when done?
  2. Is document metadata copied onto the extracted memories?

Writes test documents to the throwaway namespace `probe_test` and deletes them at the end.
Usage: uv run scripts/probe_supermemory.py
"""

import json
import os
import sys
import time

import httpx
from dotenv import load_dotenv

load_dotenv()
BASE = "https://api.supermemory.ai"
NS = "probe_test"
HEADERS = {"Authorization": f"Bearer {os.environ['SUPERMEMORY_API_KEY']}"}
http = httpx.Client(timeout=30, headers=HEADERS)
T0 = time.time()


def call(method: str, path: str, **kw) -> tuple[int, dict | str]:
    r = http.request(method, f"{BASE}{path}", **kw)
    try:
        body = r.json()
    except ValueError:
        body = r.text[:300]
    return r.status_code, body


def show(label: str, status: int, body) -> None:
    print(f"\n[{time.time() - T0:5.1f}s] {label}: HTTP {status}")
    print("  " + json.dumps(body, indent=2, default=str)[:1500].replace("\n", "\n  "))


CONSTRAINT_ID = "constraint:probe_member:spice"
CONSTRAINT_FILTER = {"filter": {"field": "kind", "operator": "eq", "value": "constraint"}, "include": {"content": True}}

# 1. add a structured hard constraint
st, body = call("POST", f"/ns/{NS}/document", json={
    "id": CONSTRAINT_ID,
    "content": "I can't handle spicy food.",
    "metadata": {"kind": "constraint", "member": "probe_member", "key": "spice", "value": "mild", "strength": "hard"},
})
show("add constraint document", st, body)
if st >= 400:
    sys.exit("add failed; stopping (check the auth header / id format above)")

# 2. a soft preference
st, body = call("POST", f"/ns/{NS}/document", json={
    "id": "pref:probe_member:quiet",
    "content": "I prefer quiet restaurants where we can talk.",
    "metadata": {"kind": "preference", "member": "probe_member"},
})
show("add preference document", st, body)

# 3. Q1: listed while still processing?
st, body = call("POST", f"/ns/{NS}/list/documents", params={"limit": 100}, json=CONSTRAINT_FILTER)
show("list constraints right after add (Q1)", st, body)

# 4. poll status until done (or 120 s)
last = None
for _ in range(60):
    st, body = call("GET", f"/ns/{NS}/document/{CONSTRAINT_ID}")
    sysinfo = body.get("system", {}) if isinstance(body, dict) else {}
    now = (sysinfo.get("status"), sysinfo.get("dreamingStatus"))
    if now != last:
        print(f"[{time.time() - T0:5.1f}s] constraint doc status={now[0]} dreamingStatus={now[1]}")
        last = now
    if now[0] in ("done", "failed") and now[1] in ("done", None):
        break
    time.sleep(2)
show("get constraint document (final)", st, body)

# 5. list again, now done
st, body = call("POST", f"/ns/{NS}/list/documents", params={"limit": 100}, json=CONSTRAINT_FILTER)
show("list constraints after processing", st, body)

# 6. Q2: memories extracted, and do they carry our metadata?
st, body = call("POST", f"/ns/{NS}/list/memories", params={"limit": 100}, json={})
show("list memories (Q2: metadata on memories?)", st, body)
st, body = call("POST", f"/ns/{NS}/search", json={"query": "spicy food", "limit": 5})
show("search 'spicy food'", st, body)
st, body = call("POST", f"/ns/{NS}/profile", json={})
show("profile", st, body)

# 7. update by our id (metadata only)
st, body = call("PATCH", f"/ns/{NS}/document/{CONSTRAINT_ID}", json={"metadata": {
    "kind": "constraint", "member": "probe_member", "key": "spice", "value": "mild", "strength": "hard", "note": "patched"}})
show("patch constraint metadata", st, body)

# 8. clean up
st, body = call("DELETE", f"/ns/{NS}/document", json={"ids": [CONSTRAINT_ID, "pref:probe_member:quiet"]})
show("delete test documents", st, body)
st, body = call("POST", f"/ns/{NS}/list/documents", params={"limit": 100}, json={})
show("list after delete", st, body)
