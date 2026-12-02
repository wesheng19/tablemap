"""scripts/reset_demo.py on a temporary database and the in-memory store (never real data)."""

import sqlite3

from geo_agent.auth.db import Database
from geo_agent.auth.service import AuthService
from geo_agent.context.memory import Fact, InMemoryStore, household_ns, personal_ns, write_fact
from scripts.reset_demo import backup, clear_accounts, clear_memory, plan

PW = "correct horse battery"


def setup(tmp_path):
    db_path = tmp_path / "app.sqlite"
    auth = AuthService(Database(db_path))
    jay = auth.signup("jay", PW, "Jay")
    christina = auth.signup("christina", PW, "Christina", invite_code=auth.create_invite(jay)["code"])
    auth.set_relation(jay, christina.id, "wife")
    store = InMemoryStore()
    write_fact(store, Fact(text="I can't handle spicy food", scope="household", about_member=christina.id,
                           kind="constraint", key="spice", value="mild"), christina.id, jay.household_id)
    write_fact(store, Fact(text="I like quiet places", scope="personal", about_member=jay.id, kind="preference"),
               jay.id, jay.household_id)
    store.put("someone_else", "doc", "untouched", {"kind": "fact"})
    return db_path, auth, jay, christina, store


def test_plan_lists_accounts_and_their_namespaces(tmp_path):
    db_path, _, jay, christina, _ = setup(tmp_path)
    p = plan(db_path)
    assert [name for _, name in p["users"]] == ["jay", "christina"]
    assert set(p["namespaces"]) == {personal_ns(jay.id), personal_ns(christina.id), household_ns(jay.household_id)}


def test_reset_clears_memory_and_accounts_and_keeps_a_backup(tmp_path):
    db_path, _, _, _, store = setup(tmp_path)
    p = plan(db_path)
    dest = backup(db_path, tmp_path / "backups")
    assert sqlite3.connect(dest).execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2

    deleted = clear_memory(store, p["namespaces"])
    assert sum(deleted.values()) == 2
    assert all(not store.list_document_ids(ns) for ns in p["namespaces"])
    assert store.list_document_ids("someone_else") == ["doc"]          # other namespaces untouched

    clear_accounts(db_path)
    assert plan(db_path)["users"] == []
    AuthService(Database(db_path)).signup("jay", PW, "Jay")             # the name is free again


def test_documents_still_processing_are_retried(tmp_path):
    class Busy(InMemoryStore):
        failures = 2
        def delete(self, ns, ids):
            if self.failures:
                self.failures -= 1
                raise RuntimeError("Document is still processing")
            super().delete(ns, ids)

    store = Busy()
    store.put("ns1", "a", "x", {"kind": "fact"})
    assert clear_memory(store, ["ns1"], wait_s=5, pause_s=0) == {"ns1": 1}
