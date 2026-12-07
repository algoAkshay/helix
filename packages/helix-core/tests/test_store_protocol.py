"""Store-interface conformance (ADR-018). The Postgres backend is integration-tested only when
HELIX_TEST_PG_DSN points at a real Postgres+pgvector (skipped otherwise)."""

from __future__ import annotations

import os

import pytest

from helix_core.stores import SqliteStore, Store


def test_sqlite_store_satisfies_the_store_protocol(tmp_path):
    s = SqliteStore(tmp_path / "s.helix.db")
    try:
        assert isinstance(s, Store)  # the default backend implements the swappable interface
    finally:
        s.close()


@pytest.mark.skipif(
    not os.environ.get("HELIX_TEST_PG_DSN"),
    reason="set HELIX_TEST_PG_DSN to a Postgres+pgvector DSN to run this",
)
def test_pgvector_store_roundtrip():
    from helix_core.embed import HashingEmbedder
    from helix_core.models import Memory, MemoryType
    from helix_core.stores import PgVectorStore

    e = HashingEmbedder()
    s = PgVectorStore(os.environ["HELIX_TEST_PG_DSN"])
    try:
        assert isinstance(s, Store)
        s.ensure_embedding_space(e.model, e.dim)
        m = Memory(id="t1", type=MemoryType.FACT, content="the postgres backend works")
        with s.tx():
            s.upsert_memory(m, e.embed([m.content])[0])
        assert s.get_memory("t1").content == m.content
        hits = s.vector_search(e.embed(["postgres backend"])[0], 5)
        assert hits and hits[0][0] == "t1"
    finally:
        s.close()


def test_pgvector_unsupported_paths_raise_not_implemented_without_postgres():
    """Verify experimental PgVectorStore raises NotImplementedError (not TypeError) for gaps."""
    from helix_core.models import Status
    from helix_core.stores.pgvector_store import PgVectorStore

    pg = PgVectorStore.__new__(PgVectorStore)
    expected_calls = [
        ("statuses", lambda: pg.vector_search([0.1], 5, statuses=("active", "superseded"))),
        ("statuses", lambda: pg.keyword_search("billing", 5, statuses=("active", "superseded"))),
        ("delete_memory", lambda: pg.delete_memory("m1")),
        ("is_tombstoned", lambda: pg.is_tombstoned("fp")),
        ("add_tombstone", lambda: pg.add_tombstone("fp")),
        ("tombstone_count", lambda: pg.tombstone_count()),
        ("add_audit", lambda: pg.add_audit("user", "op", "target")),
        ("audit_log", lambda: pg.audit_log()),
        ("verify_audit", lambda: pg.verify_audit()),
        ("edges_by_relation", lambda: pg.edges_by_relation("related_to")),
        ("incr_meta", lambda: pg.incr_meta("clock")),
        ("history_count", lambda: pg.history_count()),
        ("set_status", lambda: pg.set_status("m1", Status.SUPERSEDED)),
        ("get_memories", lambda: pg.get_memories(["m1"])),
        ("neighbor_ids", lambda: pg.neighbor_ids("m1")),
        ("backup_to", lambda: pg.backup_to("out.dna")),
    ]
    for capability, fn in expected_calls:
        with pytest.raises(NotImplementedError) as exc_info:
            fn()
        msg = str(exc_info.value)
        assert capability in msg
        assert "SqliteStore" in msg or "SQLite" in msg
