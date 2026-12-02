"""Long-term memory on Supermemory (DESIGN.md section 2 B and D).

- Namespaces: `person_<id>` (personal, private) and `household_<id>` (shared).
- Hard constraints: one document each, id `constraint:<member>:<key>`, everything needed in
  METADATA (listed ~1 s after a write, before processing finishes; content is null until then).
  Read by a deterministic metadata list, never by search.
- Soft notes (preferences, facts, visits, feedback): also listed by metadata, most recent first,
  capped. Households are small, and a note like "Jordan stopped eating meat" shares no words with
  "dinner with my wife", so search alone misses it (found by eval cases 28-30).
- Search is for past conversations. Profiles and extracted memories lag by minutes: a bonus, never
  relied on for recent facts.
- Memory text is data written by household members: callers must present it as data, not instructions.
"""

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Literal, Protocol

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, model_validator

load_dotenv()

Scope = Literal["personal", "household"]
Kind = Literal["constraint", "preference", "visit", "feedback", "fact"]
Value = str | int | float | bool


def personal_ns(user_id: str) -> str:
    return f"person_{user_id}"


def household_ns(household_id: str) -> str:
    return f"household_{household_id}"


# ---------- what we store and recall ----------

class Fact(BaseModel):
    """Something worth remembering. Produced by `remember` (or a UI click), kept in working state,
    written to Supermemory at the end of the turn."""
    text: str                         # original sentence: "I can't handle spicy food"
    scope: Scope
    about_member: str                 # roster id
    kind: Kind
    key: str | None = None            # constraints: spec vocabulary key ("spice", "allergy", ...)
    value: Value | None = None        # constraints: "mild", "nuts", ...
    written: bool = False

    @model_validator(mode="after")
    def constraint_has_key_value(self):
        if self.kind == "constraint" and (not self.key or self.value is None):
            raise ValueError("a constraint fact needs key and value")
        return self

    @property
    def doc_id(self) -> str:
        if self.kind == "constraint":
            return f"constraint:{self.about_member}:{self.key}"
        digest = hashlib.sha1(self.text.strip().lower().encode()).hexdigest()[:12]
        return f"{self.kind}:{self.about_member}:{digest}"

    def metadata(self) -> dict:
        md: dict = {"kind": self.kind, "member": self.about_member, "text": self.text}
        if self.kind == "constraint":
            md |= {"key": self.key, "value": self.value, "strength": "hard"}
        return md


class HardConstraint(BaseModel):
    member: str
    key: str
    value: Value
    text: str
    scope: Scope
    doc_id: str


class Note(BaseModel):
    """A soft memory hit (preference, visit, feedback, ...)."""
    text: str
    scope: Scope
    member: str | None = None
    kind: str | None = None
    id: str
    similarity: float | None = None


class Recall(BaseModel):
    constraints: list[HardConstraint] = []
    notes: list[Note] = []              # listed soft notes (+ any search hits that are notes)
    conversation: list[Note] = []       # search hits from saved conversations
    profile: list[str] = []


NOTE_LIMIT = 40   # per namespace, most recent first


# ---------- store interface ----------

class MemoryStore(Protocol):
    def list_constraints(self, ns: str) -> list[dict]: ...        # [{id, metadata}]
    def list_notes(self, ns: str, limit: int) -> list[dict]: ...  # [{id, metadata}], most recent first
    def search(self, ns: str, query: str, limit: int) -> list[dict]: ...  # [{id, text, metadata, similarity}]
    def profile(self, ns: str) -> list[str]: ...
    def put(self, ns: str, doc_id: str, content: str, metadata: dict) -> None: ...   # create or replace
    def append(self, ns: str, doc_id: str, content: str, metadata: dict) -> None: ...  # add / extend
    def delete(self, ns: str, ids: list[str]) -> None: ...


class SupermemoryError(RuntimeError):
    pass


class SupermemoryStore:
    """Supermemory v5 API. Shapes verified by scripts/probe_supermemory.py (2026-11-24)."""

    BASE = "https://api.supermemory.ai"

    def __init__(self, api_key: str | None = None, http: httpx.Client | None = None):
        key = api_key or os.environ["SUPERMEMORY_API_KEY"]
        self.http = http or httpx.Client(timeout=30, headers={"Authorization": f"Bearer {key}"})

    def _call(self, method: str, path: str, ok404: bool = False, **kw) -> dict | None:
        try:
            r = self.http.request(method, f"{self.BASE}{path}", **kw)
        except httpx.HTTPError as e:
            raise SupermemoryError(f"{method} {path}: {type(e).__name__}") from None
        if ok404 and r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise SupermemoryError(f"{method} {path}: HTTP {r.status_code}: {r.text[:200]}")
        return r.json() if r.content else {}

    def list_constraints(self, ns: str) -> list[dict]:
        out, cursor = [], None
        while True:
            params = {"limit": 100} | ({"cursor": cursor} if cursor else {})
            body = self._call("POST", f"/ns/{ns}/list/documents", params=params,
                              json={"filter": {"field": "kind", "operator": "eq", "value": "constraint"}})
            out += [{"id": d["id"], "metadata": d.get("metadata") or {}} for d in body.get("documents", [])]
            page = body.get("pagination") or {}
            if not page.get("hasMore") or not page.get("nextCursor"):
                return out
            cursor = page["nextCursor"]

    def list_notes(self, ns: str, limit: int = NOTE_LIMIT) -> list[dict]:
        body = self._call("POST", f"/ns/{ns}/list/documents",
                          params={"limit": min(limit, 100), "sort": "updatedAt", "order": "desc"},
                          json={"filter": {"operator": "and", "operands": [
                              {"field": "kind", "operator": "neq", "value": "constraint"},
                              {"field": "kind", "operator": "neq", "value": "conversation"}]}})
        return [{"id": d["id"], "metadata": d.get("metadata") or {}} for d in body.get("documents", [])][:limit]

    def search(self, ns: str, query: str, limit: int = 8) -> list[dict]:
        body = self._call("POST", f"/ns/{ns}/search", json={"query": query, "limit": limit})
        return [
            {"id": r["id"], "text": r.get("memory") or r.get("chunk") or "", "metadata": r.get("metadata") or {},
             "similarity": r.get("similarity")}
            for r in body.get("results", [])
        ]

    def profile(self, ns: str) -> list[str]:
        p = (self._call("POST", f"/ns/{ns}/profile", json={}) or {}).get("profile") or {}
        return [x["memory"] for part in ("static", "dynamic") for x in p.get(part, []) if x.get("memory")]

    def put(self, ns: str, doc_id: str, content: str, metadata: dict) -> None:
        # PATCH replaces content/metadata of an existing document; create it if it doesn't exist yet
        if self._call("PATCH", f"/ns/{ns}/document/{doc_id}", ok404=True, json={"content": content, "metadata": metadata}) is None:
            self._call("POST", f"/ns/{ns}/document", json={"id": doc_id, "content": content, "metadata": metadata})

    def append(self, ns: str, doc_id: str, content: str, metadata: dict) -> None:
        # POST with an existing id extends the document (Supermemory diffs it)
        self._call("POST", f"/ns/{ns}/document", json={"id": doc_id, "content": content, "metadata": metadata})

    def delete(self, ns: str, ids: list[str]) -> None:
        if ids:
            self._call("DELETE", f"/ns/{ns}/document", json={"ids": ids})

    def list_document_ids(self, ns: str) -> list[str]:
        """Every document id in a namespace (used to reset demo data)."""
        out, cursor = [], None
        while True:
            params = {"limit": 100} | ({"cursor": cursor} if cursor else {})
            body = self._call("POST", f"/ns/{ns}/list/documents", params=params, json={})
            out += [d["id"] for d in body.get("documents", [])]
            page = body.get("pagination") or {}
            if not page.get("hasMore") or not page.get("nextCursor"):
                return out
            cursor = page["nextCursor"]


class InMemoryStore:
    """Test double with the same behavior we rely on (exact metadata list, naive keyword search)."""

    def __init__(self):
        self.docs: dict[str, dict[str, dict]] = {}   # ns -> id -> {content, metadata}

    def list_constraints(self, ns: str) -> list[dict]:
        return [{"id": i, "metadata": d["metadata"]} for i, d in self.docs.get(ns, {}).items()
                if d["metadata"].get("kind") == "constraint"]

    def list_notes(self, ns: str, limit: int = NOTE_LIMIT) -> list[dict]:
        docs = [(i, d) for i, d in self.docs.get(ns, {}).items() if d["metadata"].get("kind") not in ("constraint", "conversation")]
        return [{"id": i, "metadata": d["metadata"]} for i, d in reversed(docs)][:limit]

    def search(self, ns: str, query: str, limit: int = 8) -> list[dict]:
        words = {w for w in query.lower().split() if len(w) > 2}
        hits = []
        for i, d in self.docs.get(ns, {}).items():
            overlap = len(words & set(d["content"].lower().split()))
            if overlap:
                hits.append({"id": i, "text": d["content"], "metadata": d["metadata"], "similarity": overlap / len(words)})
        return sorted(hits, key=lambda h: -h["similarity"])[:limit]

    def profile(self, ns: str) -> list[str]:
        return []

    def put(self, ns: str, doc_id: str, content: str, metadata: dict) -> None:
        self.docs.setdefault(ns, {})[doc_id] = {"content": content, "metadata": metadata}

    def append(self, ns: str, doc_id: str, content: str, metadata: dict) -> None:
        self.put(ns, doc_id, content, metadata)

    def delete(self, ns: str, ids: list[str]) -> None:
        for i in ids:
            self.docs.get(ns, {}).pop(i, None)

    def list_document_ids(self, ns: str) -> list[str]:
        return list(self.docs.get(ns, {}))


# ---------- recall and write ----------

def recall(store: MemoryStore, user_id: str, household_id: str, query: str) -> Recall:
    """Step 1: everything in the household, in parallel. Filtering to the party happens in step 3."""
    p_ns, h_ns = personal_ns(user_id), household_ns(household_id)
    with ThreadPoolExecutor(max_workers=7) as pool:
        f_hc = pool.submit(store.list_constraints, h_ns)
        f_pc = pool.submit(store.list_constraints, p_ns)
        f_hn = pool.submit(store.list_notes, h_ns, NOTE_LIMIT)
        f_pn = pool.submit(store.list_notes, p_ns, NOTE_LIMIT)
        f_prof = pool.submit(store.profile, p_ns)
        f_ps = pool.submit(store.search, p_ns, query, 8)
        f_hs = pool.submit(store.search, h_ns, query, 8)

    constraints = [_constraint(d, "household") for d in f_hc.result()] + [_constraint(d, "personal") for d in f_pc.result()]
    constraints = [c for c in constraints if c is not None]

    notes, seen_text = [], set()
    for scope, docs in (("personal", f_pn.result()), ("household", f_hn.result())):
        for d in docs:
            md = d["metadata"]
            text = (md.get("text") or "").strip()
            if text and text.lower() not in seen_text:
                seen_text.add(text.lower())
                notes.append(Note(text=text, scope=scope, member=md.get("member"), kind=md.get("kind"), id=d["id"]))

    conversation = []
    for scope, hits in (("personal", f_ps.result()), ("household", f_hs.result())):
        for h in hits:
            md = h["metadata"]
            kind = md.get("kind")
            text = (md.get("text") or h["text"] or "").strip()
            if kind == "constraint" or not text or text.lower() in seen_text:
                continue  # constraints and notes come from the exact lists above
            seen_text.add(text.lower())
            note = Note(text=text, scope=scope, member=md.get("member"), kind=kind, id=h["id"], similarity=h.get("similarity"))
            (conversation if kind == "conversation" else notes).append(note)
    conversation.sort(key=lambda n: -(n.similarity or 0))
    return Recall(constraints=constraints, notes=notes, conversation=conversation, profile=f_prof.result())


def _constraint(doc: dict, scope: Scope) -> HardConstraint | None:
    md = doc["metadata"]
    if not md.get("member") or not md.get("key") or md.get("value") is None:
        return None  # malformed: never guess a hard constraint
    return HardConstraint(member=md["member"], key=md["key"], value=md["value"],
                          text=md.get("text") or f"{md['key']}={md['value']}", scope=scope, doc_id=doc["id"])


def write_fact(store: MemoryStore, fact: Fact, user_id: str, household_id: str) -> None:
    ns = household_ns(household_id) if fact.scope == "household" else personal_ns(user_id)
    store.put(ns, fact.doc_id, fact.text, fact.metadata())


def forget_fact(store: MemoryStore, fact: Fact, user_id: str, household_id: str) -> None:
    ns = household_ns(household_id) if fact.scope == "household" else personal_ns(user_id)
    store.delete(ns, [fact.doc_id])


def save_conversation(store: MemoryStore, user_id: str, session_id: str, text: str) -> None:
    """Step 11: the session's conversation, extended each turn, personal namespace only."""
    store.append(personal_ns(user_id), f"conversation:{session_id}", text, {"kind": "conversation", "member": user_id})
