"""SqliteStore — the default strand: one SQLite file holding vectors + graph + metadata.

Implements both VectorStore and GraphStore over a single transactional database (ADR-005,
ADR-018). Vectors are stored as float32 blobs and searched brute-force with cosine (fast
enough at Phase-1 scale; sqlite-vec is an optional accelerator later). Keyword search uses
FTS5 when available, else a LIKE fallback. Writes are transactional; a crash never yields a
partial strand.
"""

from __future__ import annotations

import array
import bisect
import hashlib
import heapq
import importlib
import json
import math
import operator
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

from ..embed.base import cosine, to_bytes
from ..models import (
    Cognitive,
    Edge,
    Memory,
    MemoryType,
    Origin,
    Provenance,
    Status,
    utcnow,
)

ACTIVE = (Status.ACTIVE.value,)
_SUMPROD = getattr(math, "sumprod", None)
_VEC_CACHE_MAX_ROWS = 50_000
_VEC_CACHE_MAX_BYTES = 256 * 1024 * 1024  # 256 MiB ceiling across cached arrays + NumPy matrix
_LIKE_TERMS_RE = re.compile(r"[^\W_]+")
_MEMORY_COLS = (
    "id,type,cognitive,content,scope,attributes,importance,confidence,status,"
    "provenance,valid_from,valid_to,recorded_at,created_at,updated_at,last_seen_at"
)


def _vec_cache_max_bytes() -> int:
    raw = os.environ.get("HELIX_VEC_CACHE_MAX_BYTES")
    if raw is None or not raw.strip():
        return _VEC_CACHE_MAX_BYTES
    try:
        return max(0, int(raw))
    except ValueError:
        return _VEC_CACHE_MAX_BYTES


def _estimate_cache_bytes(rows: int, dim: int) -> int:
    # 4*dim bytes for array('f') + 4*dim bytes when NumPy float32 matrix is built + ~300 B Python overhead.
    return rows * (8 * dim + 300)


def _load_numpy() -> Any:
    if os.environ.get("HELIX_DISABLE_NUMPY", "") in ("1", "true", "yes"):
        return None
    try:
        return importlib.import_module("numpy")
    except ImportError:
        return None


def _dot(a: list[float], b: array.array[float]) -> float:
    if _SUMPROD is not None and len(a) == len(b):
        return float(_SUMPROD(a, b))
    if len(a) == len(b):
        return float(sum(map(operator.mul, a, b)))
    return float(cosine(a, list(b)))


_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS memories (
    id          TEXT PRIMARY KEY,
    type        TEXT NOT NULL,
    cognitive   TEXT NOT NULL,
    content     TEXT NOT NULL,
    scope       TEXT NOT NULL,
    attributes  TEXT NOT NULL DEFAULT '{}',
    importance  REAL NOT NULL DEFAULT 0.5,
    confidence  REAL NOT NULL DEFAULT 0.5,
    status      TEXT NOT NULL DEFAULT 'active',
    provenance  TEXT NOT NULL DEFAULT '[]',
    valid_from  TEXT,
    valid_to    TEXT,
    recorded_at TEXT,
    created_at  TEXT,
    updated_at  TEXT,
    last_seen_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_mem_scope_status ON memories(scope, status);

CREATE TABLE IF NOT EXISTS vectors (
    id   TEXT PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
    dim  INTEGER NOT NULL,
    data BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS edges (
    id        TEXT PRIMARY KEY,
    from_id   TEXT NOT NULL,
    to_id     TEXT NOT NULL,
    relation  TEXT NOT NULL,
    weight    REAL NOT NULL DEFAULT 1.0,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_edge_from ON edges(from_id);
CREATE INDEX IF NOT EXISTS idx_edge_to ON edges(to_id);

CREATE TABLE IF NOT EXISTS history (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT,
    op         TEXT,
    memory_id  TEXT,
    detail     TEXT
);

CREATE TABLE IF NOT EXISTS tombstones (
    fp        TEXT PRIMARY KEY,   -- content fingerprint of an erased fact
    erased_at TEXT
);

CREATE TABLE IF NOT EXISTS audit (
    seq       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT,
    actor     TEXT,
    action    TEXT,
    target    TEXT,
    detail    TEXT,
    prev_hash TEXT,
    hash      TEXT          -- BLAKE2b(prev_hash | ts | actor | action | target | detail)
);
"""


def content_fingerprint(mem: Memory) -> str:
    """Stable hash of a fact's identity (type + normalized content) for tombstone matching."""
    import hashlib

    key = f"{mem.type.value}|{mem.content.strip().lower()}"
    return hashlib.blake2b(key.encode("utf-8"), digest_size=16).hexdigest()


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


class SqliteStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False so daemon.ThreadingHTTPServer worker threads can share the
        # store safely; all connection and cache operations are serialized by self._lock (RLock).
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        # Safe read-cache/temp-memory pragmas (do not relax synchronous durability).
        self.conn.execute("PRAGMA cache_size=-16000")
        self.conn.execute("PRAGMA temp_store=MEMORY")
        self.conn.executescript(_SCHEMA)
        self.fts = self._init_fts()
        self._fts_queries = 0
        self._fts_fallbacks = 0
        self.conn.commit()
        self._init_vec_cache_state()

    # --- FTS (optional; graceful fallback) ---
    def _init_fts(self) -> bool:
        try:
            self.conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts "
                "USING fts5(content, id UNINDEXED, scope UNINDEXED)"
            )
            return True
        except sqlite3.OperationalError:
            return False  # FTS5 not compiled in -> LIKE fallback

    def _init_vec_cache_state(self) -> None:
        self._vec_cache_loaded = False
        self._vec_cache_disabled = False
        self._vec_cache_dv: int = -1
        self._vec_cache_changes: int = -1
        self._vec_ids: list[str] = []
        self._vec_scopes: list[str] = []
        self._vec_statuses: list[str] = []
        self._vec_arrays: list[array.array[float] | None] = []
        self._vec_slots: dict[str, int] = {}
        self._vec_buckets: dict[tuple[str, str], list[int]] = {}
        self._vec_alive = 0
        self._vec_dim: int | None = None
        self._np_mixed_dims = False
        self._np_mat: Any = None
        self._np_cap = 0

    def _invalidate_vec_cache(self) -> None:
        self._vec_cache_loaded = False
        self._vec_cache_disabled = False
        self._vec_cache_dv = -1
        self._vec_cache_changes = -1
        self._vec_ids.clear()
        self._vec_scopes.clear()
        self._vec_statuses.clear()
        self._vec_arrays.clear()
        self._vec_slots.clear()
        self._vec_buckets.clear()
        self._vec_alive = 0
        self._vec_dim = None
        self._np_mixed_dims = False
        self._np_mat = None
        self._np_cap = 0

    def _ensure_np_mat(self, np: Any) -> Any:
        """Lazily build or sync the float32 NumPy screening matrix backing cached vectors."""
        if self._np_mixed_dims or not self._vec_ids:
            return None
        if self._vec_dim is None:
            return None
        dim = self._vec_dim
        if self._np_mat is None:
            cap = max(64, len(self._vec_ids))
            mat = np.zeros((cap, dim), dtype=np.float32)
            for slot, arr in enumerate(self._vec_arrays):
                if arr is not None:
                    if len(arr) != dim:
                        self._np_mixed_dims = True
                        self._np_mat = None
                        return None
                    mat[slot] = arr
            self._np_mat = mat
            self._np_cap = cap
        return self._np_mat

    def _np_set_row(self, np: Any, slot: int, arr: array.array[float]) -> None:
        if self._np_mixed_dims:
            return
        dim = len(arr)
        if self._vec_dim is None:
            self._vec_dim = dim
        elif dim != self._vec_dim:
            self._np_mixed_dims = True
            self._np_mat = None
            return
        if self._np_mat is None:
            return
        if slot >= self._np_cap:
            new_cap = max(64, self._np_cap * 2, slot + 1)
            new_mat = np.zeros((new_cap, dim), dtype=np.float32)
            new_mat[: self._np_cap] = self._np_mat
            self._np_mat = new_mat
            self._np_cap = new_cap
        self._np_mat[slot] = arr

    def _sync_vec_cache_meta(self) -> None:
        if self._vec_cache_loaded:
            self._vec_cache_changes = self.conn.total_changes

    def _ensure_vec_cache(self) -> bool:
        """Load or validate the bounded in-memory vector cache. Returns True if usable."""
        max_bytes = _vec_cache_max_bytes()
        if max_bytes <= 0:
            self._invalidate_vec_cache()
            self._vec_cache_loaded = True
            self._vec_cache_disabled = True
            return False
        cur = self.conn.cursor()
        cur.row_factory = None  # type: ignore[assignment]
        dv_row = cur.execute("PRAGMA data_version").fetchone()
        dv = int(dv_row[0]) if dv_row else 0
        if (
            self._vec_cache_loaded
            and self._vec_cache_dv == dv
            and self._vec_cache_changes == self.conn.total_changes
        ):
            return not self._vec_cache_disabled

        self._invalidate_vec_cache()
        rows = cur.execute(
            "SELECT m.id, m.scope, m.status, v.data "
            "FROM vectors v JOIN memories m ON m.id=v.id ORDER BY m.rowid"
        ).fetchall()
        first_dim = len(rows[0][3]) // 4 if rows else 0
        if (
            len(rows) > _VEC_CACHE_MAX_ROWS
            or _estimate_cache_bytes(len(rows), first_dim) > max_bytes
        ):
            self._vec_cache_loaded = True
            self._vec_cache_disabled = True
            self._vec_cache_dv = dv
            self._vec_cache_changes = self.conn.total_changes
            return False

        arr_type = array.array
        vec_dim: int | None = None
        mixed_dims = False
        for slot, (mid, sc, st, blob) in enumerate(rows):
            arr = arr_type("f")
            arr.frombytes(blob)
            if vec_dim is None:
                vec_dim = len(arr)
            elif len(arr) != vec_dim:
                mixed_dims = True
            self._vec_ids.append(mid)
            self._vec_scopes.append(sc)
            self._vec_statuses.append(st)
            self._vec_arrays.append(arr)
            self._vec_slots[mid] = slot
            bucket = self._vec_buckets.get((sc, st))
            if bucket is None:
                self._vec_buckets[(sc, st)] = [slot]
            else:
                bucket.append(slot)
        self._vec_dim = vec_dim
        self._np_mixed_dims = mixed_dims
        self._vec_alive = len(rows)
        self._vec_cache_loaded = True
        self._vec_cache_disabled = False
        self._vec_cache_dv = dv
        self._vec_cache_changes = self.conn.total_changes
        return True

    def _cache_upsert(self, mem: Memory, vec_arr: array.array[float] | None, delta: int) -> None:
        if not self._vec_cache_loaded or self._vec_cache_disabled:
            return
        if self._vec_cache_changes != self.conn.total_changes - delta:
            # Unexpected write bypassed Store methods -> drop cache rather than risk skew.
            self._invalidate_vec_cache()
            return
        mid = mem.id
        new_sc = mem.scope
        new_st = mem.status.value
        slot = self._vec_slots.get(mid)
        if slot is None:
            if vec_arr is None:
                self._vec_cache_changes = self.conn.total_changes
                return
            max_bytes = _vec_cache_max_bytes()
            if (
                self._vec_alive >= _VEC_CACHE_MAX_ROWS
                or _estimate_cache_bytes(self._vec_alive + 1, len(vec_arr)) > max_bytes
            ):
                self._invalidate_vec_cache()
                self._vec_cache_loaded = True
                self._vec_cache_disabled = True
                self._vec_cache_changes = self.conn.total_changes
                return
            slot = len(self._vec_ids)
            self._vec_ids.append(mid)
            self._vec_scopes.append(new_sc)
            self._vec_statuses.append(new_st)
            self._vec_arrays.append(vec_arr)
            self._vec_slots[mid] = slot
            self._vec_buckets.setdefault((new_sc, new_st), []).append(slot)
            self._vec_alive += 1
            np = _load_numpy() if self._np_mat is not None else None
            if np is not None:
                self._np_set_row(np, slot, vec_arr)
            else:
                self._np_mat = None
                self._np_cap = 0
                if self._vec_dim is None:
                    self._vec_dim = len(vec_arr)
                elif len(vec_arr) != self._vec_dim:
                    self._np_mixed_dims = True
        else:
            old_sc = self._vec_scopes[slot]
            old_st = self._vec_statuses[slot]
            if old_sc != new_sc or old_st != new_st:
                old_b = self._vec_buckets.get((old_sc, old_st))
                if old_b is not None:
                    pos = bisect.bisect_left(old_b, slot)
                    if pos < len(old_b) and old_b[pos] == slot:
                        old_b.pop(pos)
                new_b = self._vec_buckets.setdefault((new_sc, new_st), [])
                bisect.insort(new_b, slot)
                self._vec_scopes[slot] = new_sc
                self._vec_statuses[slot] = new_st
            if vec_arr is not None:
                self._vec_arrays[slot] = vec_arr
                np = _load_numpy() if self._np_mat is not None else None
                if np is not None:
                    self._np_set_row(np, slot, vec_arr)
                else:
                    self._np_mat = None
                    self._np_cap = 0
                    if self._vec_dim is None:
                        self._vec_dim = len(vec_arr)
                    elif len(vec_arr) != self._vec_dim:
                        self._np_mixed_dims = True
        self._vec_cache_changes = self.conn.total_changes

    def _cache_delete(self, memory_id: str) -> None:
        if not self._vec_cache_loaded or self._vec_cache_disabled:
            return
        slot = self._vec_slots.pop(memory_id, None)
        if slot is not None:
            old_sc = self._vec_scopes[slot]
            old_st = self._vec_statuses[slot]
            old_b = self._vec_buckets.get((old_sc, old_st))
            if old_b is not None:
                pos = bisect.bisect_left(old_b, slot)
                if pos < len(old_b) and old_b[pos] == slot:
                    old_b.pop(pos)
            self._vec_arrays[slot] = None
            self._vec_statuses[slot] = ""
            self._vec_alive -= 1
            if self._vec_alive == 0:
                self._vec_dim = None
                self._np_mixed_dims = False
        self._vec_cache_changes = self.conn.total_changes

    def _commit(self) -> None:
        in_sync = self._vec_cache_loaded and (self._vec_cache_changes == self.conn.total_changes)
        self.conn.commit()
        if in_sync:
            self._vec_cache_changes = self.conn.total_changes

    # --- transactions ---
    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self.conn
                self._commit()
            except Exception:
                self.conn.rollback()
                self._invalidate_vec_cache()
                raise

    # --- meta / embedding space ---
    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            in_sync = self._vec_cache_loaded and (
                self._vec_cache_changes == self.conn.total_changes
            )
            self.conn.execute(
                "INSERT INTO meta(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            self.conn.commit()
            if in_sync:
                self._vec_cache_changes = self.conn.total_changes

    def get_meta(self, key: str) -> str | None:
        with self._lock:
            row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            return row["value"] if row else None

    def ensure_embedding_space(self, model: str, dim: int) -> None:
        """Pin the embedding space on first open; refuse a silent mismatch (ADR-006)."""
        with self.tx():
            # Serialize first opens across processes. Write both keys in one transaction.
            self.conn.execute("BEGIN IMMEDIATE")
            cur_model = self.get_meta("embedding_model")
            cur_dim = self.get_meta("embedding_dim")
            if cur_model is None and cur_dim is None:
                if self.conn.execute("SELECT 1 FROM vectors LIMIT 1").fetchone():
                    raise ValueError(
                        "Missing embedding metadata. Restore a known-good strand backup."
                    )
                self.conn.executemany(
                    "INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)",
                    [
                        ("embedding_model", model),
                        ("embedding_dim", str(dim)),
                        ("schema_version", "1"),
                    ],
                )
            elif cur_model != model or cur_dim != str(dim):
                recovery = (
                    "Set HELIX_EMBEDDINGS_PROVIDER=hashing"
                    if (cur_model or "").startswith("helix-hashing-")
                    else f"Restore the original model and set HELIX_EMBEDDINGS_PROVIDER=fastembed and HELIX_LOCAL_EMBED_MODEL={cur_model}"
                )
                raise ValueError(
                    f"Strand requires {cur_model}/{cur_dim}, selected {model}/{dim}. "
                    f"{recovery}, or choose a new HELIX_STRAND."
                )

            elif self.conn.execute(
                "SELECT 1 FROM vectors WHERE dim != ? OR length(data) != ? LIMIT 1",
                (dim, dim * 4),
            ).fetchone():
                raise ValueError(
                    "Stored vectors differ from the pinned dimension. Restore a known-good strand backup."
                )

    # --- writes ---
    def upsert_memory(self, mem: Memory, embedding: list[float] | None = None) -> None:
        with self._lock:
            if embedding is not None:
                dim = self.get_meta("embedding_dim")
                if dim is not None and str(len(embedding)) != dim:
                    raise ValueError(f"Expected {dim} embedding dimensions, got {len(embedding)}")
            before_changes = self.conn.total_changes
            self.conn.execute(
                """INSERT INTO memories
                   (id,type,cognitive,content,scope,attributes,importance,confidence,status,
                    provenance,valid_from,valid_to,recorded_at,created_at,updated_at,last_seen_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET
                     type=excluded.type, cognitive=excluded.cognitive, content=excluded.content,
                     scope=excluded.scope, attributes=excluded.attributes,
                     importance=excluded.importance, confidence=excluded.confidence,
                     status=excluded.status, provenance=excluded.provenance,
                     valid_from=excluded.valid_from, valid_to=excluded.valid_to,
                     recorded_at=excluded.recorded_at, updated_at=excluded.updated_at,
                     last_seen_at=excluded.last_seen_at""",
                (
                    mem.id,
                    mem.type.value,
                    mem.cognitive.value,
                    mem.content,
                    mem.scope,
                    json.dumps(_clean_attrs(mem.attributes)),
                    mem.importance,
                    mem.confidence,
                    mem.status.value,
                    json.dumps([_prov_to_dict(p) for p in mem.provenance]),
                    _iso(mem.valid_from),
                    _iso(mem.valid_to),
                    _iso(mem.recorded_at),
                    _iso(mem.created_at),
                    _iso(mem.updated_at),
                    _iso(mem.last_seen_at),
                ),
            )
            vec_arr: array.array[float] | None = None
            if embedding is not None:
                vec_arr = array.array("f", embedding)
                self.conn.execute(
                    "INSERT INTO vectors(id,dim,data) VALUES(?,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET dim=excluded.dim, data=excluded.data",
                    (mem.id, len(embedding), vec_arr.tobytes()),
                )
            self._sync_fts(mem)
            delta = self.conn.total_changes - before_changes
            if self._vec_cache_loaded and not self._vec_cache_disabled:
                # Verify no prior un-tracked write modified SQLite before this upsert.
                if self._vec_cache_changes != before_changes:
                    self._invalidate_vec_cache()
                else:
                    self._cache_upsert(mem, vec_arr, delta)

    def _sync_fts(self, mem: Memory) -> None:
        if not self.fts:
            return
        self.conn.execute("DELETE FROM memories_fts WHERE id=?", (mem.id,))
        # Hub/connector nodes bridge the graph but are not retrievable content.
        if mem.status == Status.ACTIVE and not mem.attributes.get("_hub"):
            self.conn.execute(
                "INSERT INTO memories_fts(content,id,scope) VALUES(?,?,?)",
                (mem.content, mem.id, mem.scope),
            )

    def set_status(self, memory_id: str, status: Status) -> None:
        with self._lock:
            mem = self.get_memory(memory_id)
            if not mem:
                return
            mem.status = status
            mem.updated_at = mem.updated_at
            self.upsert_memory(mem)

    def _sync_vec_if_clean(self, before_changes: int) -> None:
        if self._vec_cache_loaded and self._vec_cache_changes == before_changes:
            self._vec_cache_changes = self.conn.total_changes

    def add_edge(self, edge: Edge) -> None:
        with self._lock:
            before = self.conn.total_changes
            self.conn.execute(
                "INSERT OR REPLACE INTO edges(id,from_id,to_id,relation,weight,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (
                    edge.id,
                    edge.from_id,
                    edge.to_id,
                    edge.relation,
                    edge.weight,
                    _iso(edge.created_at),
                ),
            )
            self._sync_vec_if_clean(before)

    def delete_memory(self, memory_id: str, *, tombstone: bool = True) -> bool:
        """Hard-delete a memory and everything tied to it: vector, FTS row, and any edges.

        Unlike `forget` (soft, recoverable), this is irreversible erasure (GDPR Art. 17). When
        `tombstone=True`, a content fingerprint is recorded so a later merge can't resurrect it.
        """
        with self._lock:
            before_changes = self.conn.total_changes
            mem = self.get_memory(memory_id)
            if mem is None:
                return False
            if tombstone:
                self.add_tombstone(content_fingerprint(mem))
            self.conn.execute("DELETE FROM vectors WHERE id=?", (memory_id,))
            if self.fts:
                self.conn.execute("DELETE FROM memories_fts WHERE id=?", (memory_id,))
            self.conn.execute(
                "DELETE FROM edges WHERE from_id=? OR to_id=?", (memory_id, memory_id)
            )
            self.conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
            if self._vec_cache_loaded and not self._vec_cache_disabled:
                if self._vec_cache_changes != before_changes:
                    self._invalidate_vec_cache()
                else:
                    self._cache_delete(memory_id)
            return True

    def add_tombstone(self, fp: str) -> None:
        with self._lock:
            before = self.conn.total_changes
            self.conn.execute(
                "INSERT OR IGNORE INTO tombstones(fp, erased_at) VALUES(?,?)", (fp, _iso(utcnow()))
            )
            self._sync_vec_if_clean(before)

    def is_tombstoned(self, fp: str) -> bool:
        with self._lock:
            return (
                self.conn.execute("SELECT 1 FROM tombstones WHERE fp=?", (fp,)).fetchone()
                is not None
            )

    def tombstone_count(self) -> int:
        with self._lock:
            return int(self.conn.execute("SELECT COUNT(*) FROM tombstones").fetchone()[0])

    def add_history(self, op: str, memory_id: str, detail: dict | None = None) -> None:
        with self._lock:
            before = self.conn.total_changes
            self.conn.execute(
                "INSERT INTO history(ts,op,memory_id,detail) VALUES(?,?,?,?)",
                (_iso(utcnow()), op, memory_id, json.dumps(detail or {})),
            )
            self._sync_vec_if_clean(before)

    # --- reads ---
    def get_memory(self, memory_id: str) -> Memory | None:
        with self._lock:
            cur = self.conn.cursor()
            cur.row_factory = None  # type: ignore[assignment]
            row = cur.execute(
                f"SELECT {_MEMORY_COLS} FROM memories WHERE id=?", (memory_id,)
            ).fetchone()
            return _tuple_to_memory(row) if row else None

    def get_memories(
        self, memory_ids: Iterable[str], *, status: Status | None = None
    ) -> dict[str, Memory]:
        """Bulk-fetch memories by id (chunked to respect SQLite bind limits)."""
        with self._lock:
            ids = list(dict.fromkeys(memory_ids))
            if not ids:
                return {}
            out: dict[str, Memory] = {}
            cur = self.conn.cursor()
            cur.row_factory = None  # type: ignore[assignment]
            chunk_size = 900
            for i in range(0, len(ids), chunk_size):
                chunk = ids[i : i + chunk_size]
                if status is None:
                    q = f"SELECT {_MEMORY_COLS} FROM memories WHERE id IN ({_ph(chunk)})"
                    args: list = chunk
                else:
                    q = (
                        f"SELECT {_MEMORY_COLS} FROM memories "
                        f"WHERE status=? AND id IN ({_ph(chunk)})"
                    )
                    args = [status.value, *chunk]
                for r in cur.execute(q, args):
                    mem = _tuple_to_memory(r)
                    out[mem.id] = mem
            return out

    def all_memories(
        self, scope: str | None = None, statuses: tuple[str, ...] = ACTIVE, limit: int = 1000
    ) -> list[Memory]:
        with self._lock:
            q = f"SELECT {_MEMORY_COLS} FROM memories WHERE status IN ({_ph(statuses)})"
            args: list = list(statuses)
            if scope:
                q += " AND scope=?"
                args.append(scope)
            q += " ORDER BY created_at DESC LIMIT ?"
            args.append(limit)
            cur = self.conn.cursor()
            cur.row_factory = None  # type: ignore[assignment]
            return [_tuple_to_memory(r) for r in cur.execute(q, args).fetchall()]

    def count(self, statuses: tuple[str, ...] = ACTIVE) -> int:
        with self._lock:
            row = self.conn.execute(
                f"SELECT COUNT(*) c FROM memories WHERE status IN ({_ph(statuses)})", list(statuses)
            ).fetchone()
            return int(row["c"])

    def vector_search(
        self,
        query_vec: list[float],
        k: int,
        scope: str | None = None,
        statuses: tuple[str, ...] = ("active",),
        *,
        include_global: bool = True,
    ) -> list[tuple[str, float]]:
        """Search visible scopes for recall, or the exact scope for consolidation."""
        with self._lock:
            if k <= 0 or not statuses:
                return []
            scopes: tuple[str, ...] | None = None
            if scope is not None:
                scopes = (scope,)
                if include_global and scope != "global":
                    scopes = tuple(sorted((scope, "global")))
            if self._ensure_vec_cache():
                return self._vector_search_cached(query_vec, k, scopes, statuses)
            return self._vector_search_sql(query_vec, k, scopes, statuses)

    def _vector_search_cached(
        self,
        query_vec: list[float],
        k: int,
        scopes: tuple[str, ...] | None,
        statuses: tuple[str, ...],
    ) -> list[tuple[str, float]]:
        np = _load_numpy()
        if (
            np is not None
            and not self._np_mixed_dims
            and self._vec_dim is not None
            and len(query_vec) == self._vec_dim
        ):
            mat = self._ensure_np_mat(np)
            if mat is not None:
                return self._vector_search_numpy(np, mat, query_vec, k, scopes, statuses)

        ids = self._vec_ids
        vecs = self._vec_arrays
        dot = _dot
        scored: list[tuple[float, int, str]] = []
        idx = 0
        if scopes is not None:
            target_statuses = tuple(dict.fromkeys(sorted(statuses)))
            for sc in scopes:
                for st in target_statuses:
                    bucket = self._vec_buckets.get((sc, st))
                    if not bucket:
                        continue
                    for slot in bucket:
                        arr = vecs[slot]
                        if arr is not None:
                            scored.append((dot(query_vec, arr), -idx, ids[slot]))
                            idx += 1
        elif len(statuses) == 1:
            target_st = statuses[0]
            st_list = self._vec_statuses
            for slot, arr in enumerate(vecs):
                if arr is not None and st_list[slot] == target_st:
                    scored.append((dot(query_vec, arr), -idx, ids[slot]))
                    idx += 1
        else:
            st_set = set(statuses)
            st_list = self._vec_statuses
            for slot, arr in enumerate(vecs):
                if arr is not None and st_list[slot] in st_set:
                    scored.append((dot(query_vec, arr), -idx, ids[slot]))
                    idx += 1

        if not scored:
            return []
        if k == 1:
            sim, _, mid = max(scored)
            return [(mid, sim)]
        if k >= len(scored):
            scored.sort(reverse=True)
            return [(mid, sim) for sim, _, mid in scored]
        return [(mid, sim) for sim, _, mid in heapq.nlargest(k, scored)]

    def _vector_search_numpy(
        self,
        np: Any,
        mat: Any,
        query_vec: list[float],
        k: int,
        scopes: tuple[str, ...] | None,
        statuses: tuple[str, ...],
    ) -> list[tuple[str, float]]:
        ids = self._vec_ids
        slots: list[int] = []
        if scopes is not None:
            target_statuses = tuple(dict.fromkeys(sorted(statuses)))
            for sc in scopes:
                for st in target_statuses:
                    bucket = self._vec_buckets.get((sc, st))
                    if bucket:
                        slots.extend(bucket)
        elif len(statuses) == 1:
            target_st = statuses[0]
            st_list = self._vec_statuses
            slots = [
                slot
                for slot, arr in enumerate(self._vec_arrays)
                if arr is not None and st_list[slot] == target_st
            ]
        else:
            st_set = set(statuses)
            st_list = self._vec_statuses
            slots = [
                slot
                for slot, arr in enumerate(self._vec_arrays)
                if arr is not None and st_list[slot] in st_set
            ]

        if not slots:
            return []
        vecs = self._vec_arrays
        dot = _dot
        n = len(slots)
        if n <= 64:
            scored_small: list[tuple[float, int, str]] = []
            for pos, slot in enumerate(slots):
                arr = vecs[slot]
                if arr is not None:
                    scored_small.append((dot(query_vec, arr), -pos, ids[slot]))
            if not scored_small:
                return []
            if k >= len(scored_small):
                scored_small.sort(reverse=True)
                return [(mid, sim) for sim, _, mid in scored_small]
            return [(mid, sim) for sim, _, mid in heapq.nlargest(k, scored_small)]

        q32 = np.asarray(query_vec, dtype=np.float32)
        idx_arr = np.asarray(slots, dtype=np.intp)
        # Contiguous slice when scope is None and all slots match; else gather rows cleanly.
        if scopes is None and n == len(ids) and self._vec_alive == len(ids):
            scores = mat[: len(ids)] @ q32
        else:
            scores = mat[idx_arr] @ q32

        # Two-stage float32 -> exact float64 screening:
        # Stored rows are already binary32 (`array('f')`), so float32 error only enters via
        # `q32` quantization and binary32 summation: |s32 - s64| <= (d + 1) * 2^-24 * ||q|| * ||a||
        # (~2.3e-5 at d=384 for unit vectors; 2x this is ~4.6e-5 for kth shift + candidate shift).
        # The max(1e-3, scale * 1e-3, d * 2^-22) margin exceeds this bound by >20x while
        # culling the bulk of non-candidates before exact float64 re-scoring.
        if k >= n:
            cand_indices = range(n)
        else:
            if k == 1:
                kth = float(scores[int(np.argmax(scores))])
            else:
                kth = float(np.partition(scores, n - k)[n - k])
            scale = float(np.max(np.abs(scores))) if n else 0.0
            cutoff = kth - max(1e-3, scale * 1e-3, len(query_vec) * (2.0**-22))
            cand_indices = np.flatnonzero(scores >= cutoff)

        scored: list[tuple[float, int, str]] = []
        for pos in cand_indices:
            p_int = int(pos)
            slot = int(idx_arr[p_int])
            arr = vecs[slot]
            if arr is not None:
                scored.append((dot(query_vec, arr), -p_int, ids[slot]))
        if not scored:
            return []
        if k == 1:
            sim, _, mid = max(scored)
            return [(mid, sim)]
        if k >= len(scored):
            scored.sort(reverse=True)
            return [(mid, sim) for sim, _, mid in scored]
        return [(mid, sim) for sim, _, mid in heapq.nlargest(k, scored)]

    def _vector_search_sql(
        self,
        query_vec: list[float],
        k: int,
        scopes: tuple[str, ...] | None,
        statuses: tuple[str, ...],
    ) -> list[tuple[str, float]]:
        q = (
            "SELECT v.id, v.data FROM vectors v "
            f"JOIN memories m ON m.id=v.id WHERE m.status IN ({_ph(statuses)})"
        )
        args: list = list(statuses)
        if scopes is not None:
            q += f" AND m.scope IN ({_ph(scopes)})"
            args.extend(scopes)

        cur = self.conn.cursor()
        cur.row_factory = None  # type: ignore[assignment]
        scored: list[tuple[float, int, str]] = []
        arr_type = array.array
        dot = _dot
        for idx, (mid, blob) in enumerate(cur.execute(q, args)):
            vec = arr_type("f")
            vec.frombytes(blob)
            scored.append((dot(query_vec, vec), -idx, mid))
        if not scored:
            return []
        if k >= len(scored):
            scored.sort(reverse=True)
            return [(mid, sim) for sim, _, mid in scored]
        return [(mid, sim) for sim, _, mid in heapq.nlargest(k, scored)]

    def keyword_search(
        self,
        query: str,
        k: int,
        scope: str | None = None,
        statuses: tuple[str, ...] = ("active",),
    ) -> list[tuple[str, float]]:
        with self._lock:
            if self.fts:
                match = _fts_query(query)
                if not match:
                    return []
                # memories_fts has no status column; join memories to filter by status/scope.
                # Must reference `memories_fts` by table name (not alias `f`) so FTS5 resolves MATCH.
                q = (
                    "SELECT memories_fts.id FROM memories_fts JOIN memories m ON m.id=memories_fts.id "
                    f"WHERE memories_fts MATCH ? AND m.status IN ({_ph(statuses)})"
                )
                args: list = [match, *statuses]
                if scope:
                    q += " AND (m.scope=? OR m.scope='global')"
                    args.append(scope)
                q += " ORDER BY memories_fts.rank LIMIT ?"
                args.append(k)
                cur = self.conn.cursor()
                cur.row_factory = None  # type: ignore[assignment]
                try:
                    rows = cur.execute(q, args).fetchall()
                except sqlite3.OperationalError:
                    self._fts_fallbacks += 1
                    return self._like_search(query, k, scope, statuses)
                self._fts_queries += 1
                return [(mid, 1.0 / (i + 1)) for i, (mid,) in enumerate(rows)]
            return self._like_search(query, k, scope, statuses)

    def _like_search(
        self, query: str, k: int, scope: str | None, statuses: tuple[str, ...] = ("active",)
    ) -> list[tuple[str, float]]:
        terms = _LIKE_TERMS_RE.findall(query.lower())[:8]
        if not terms:
            return []
        clause = " OR ".join("lower(content) LIKE ?" for _ in terms)
        q = f"SELECT id, content FROM memories WHERE status IN ({_ph(statuses)}) AND ({clause})"
        args: list = [*statuses, *[f"%{t}%" for t in terms]]
        if scope:
            q += " AND (scope=? OR scope='global')"
            args.append(scope)
        cur = self.conn.cursor()
        cur.row_factory = None  # type: ignore[assignment]
        rows = cur.execute(q, args).fetchall()
        # rank by number of distinct term hits
        out = []
        for mid, content in rows:
            c = content.lower()
            hits = 0
            for t in terms:
                if t in c:
                    hits += 1
            out.append((mid, float(hits)))
        out.sort(key=lambda t: t[1], reverse=True)
        return out[:k]

    def neighbor_ids(self, memory_id: str, depth: int = 1) -> list[str]:
        """Return reachable neighbor ids within `depth` hops using batched frontier queries."""
        with self._lock:
            seen = {memory_id}
            frontier = [memory_id]
            cur = self.conn.cursor()
            cur.row_factory = None  # type: ignore[assignment]
            chunk_size = 450
            for _ in range(depth):
                if not frontier:
                    break
                nxt: list[str] = []
                for i in range(0, len(frontier), chunk_size):
                    chunk = frontier[i : i + chunk_size]
                    ph = _ph(chunk)
                    q = (
                        f"SELECT to_id FROM edges WHERE from_id IN ({ph}) "
                        f"UNION SELECT from_id FROM edges WHERE to_id IN ({ph})"
                    )
                    for (oid,) in cur.execute(q, [*chunk, *chunk]):
                        if oid not in seen:
                            seen.add(oid)
                            nxt.append(oid)
                frontier = nxt
            seen.discard(memory_id)
            return list(seen)

    def neighbors(self, memory_id: str, depth: int = 1) -> list[Memory]:
        with self._lock:
            ids = self.neighbor_ids(memory_id, depth=depth)
            if not ids:
                return []
            return list(self.get_memories(ids, status=Status.ACTIVE).values())

    # --- strand transfer support (Phase 4) ---
    def checkpoint(self) -> None:
        with self._lock:
            self._commit()
            try:
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.OperationalError:
                pass

    def backup_to(self, dest: str | Path) -> None:
        """Write a clean, standalone snapshot of this strand to `dest` (online backup API)."""
        with self._lock:
            self.checkpoint()
            target = sqlite3.connect(str(dest))
            try:
                self.conn.backup(target)
            finally:
                target.close()

    def history(self, limit: int = 100) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT seq, ts, op, memory_id, detail FROM history ORDER BY seq DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                {
                    "seq": r["seq"],
                    "ts": r["ts"],
                    "op": r["op"],
                    "memory_id": r["memory_id"],
                    "detail": json.loads(r["detail"] or "{}"),
                }
                for r in rows
            ]

    def history_count(self) -> int:
        with self._lock:
            return int(self.conn.execute("SELECT COUNT(*) FROM history").fetchone()[0])

    # --- tamper-evident audit log (v2 plan §3.4) ---
    @staticmethod
    def _audit_hash(prev: str, ts: str, actor: str, action: str, target: str, detail: str) -> str:
        payload = f"{prev}|{ts}|{actor}|{action}|{target}|{detail}"
        return hashlib.blake2b(payload.encode("utf-8"), digest_size=16).hexdigest()

    def add_audit(self, actor: str, action: str, target: str, detail: dict | None = None) -> str:
        """Append a hash-chained audit entry. Each hash commits to the previous, so any later
        edit/removal breaks the chain (detectable via `verify_audit`)."""
        with self._lock:
            before = self.conn.total_changes
            row = self.conn.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
            prev = row["hash"] if row else ""
            ts = _iso(utcnow()) or ""
            dj = json.dumps(detail or {}, sort_keys=True)
            h = self._audit_hash(prev, ts, actor, action, target, dj)
            self.conn.execute(
                "INSERT INTO audit(ts,actor,action,target,detail,prev_hash,hash) VALUES(?,?,?,?,?,?,?)",
                (ts, actor, action, target, dj, prev, h),
            )
            self._sync_vec_if_clean(before)
            return h

    def audit_log(self, limit: int = 100) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT seq,ts,actor,action,target,detail,hash FROM audit ORDER BY seq DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                {
                    "seq": r["seq"],
                    "ts": r["ts"],
                    "actor": r["actor"],
                    "action": r["action"],
                    "target": r["target"],
                    "detail": json.loads(r["detail"] or "{}"),
                    "hash": r["hash"],
                }
                for r in rows
            ]

    def verify_audit(self) -> bool:
        """Recompute the whole chain; return False if any entry was tampered with or removed."""
        with self._lock:
            prev = ""
            for r in self.conn.execute(
                "SELECT ts,actor,action,target,detail,prev_hash,hash FROM audit ORDER BY seq"
            ):
                h = self._audit_hash(
                    prev, r["ts"], r["actor"], r["action"], r["target"], r["detail"]
                )
                if r["prev_hash"] != prev or r["hash"] != h:
                    return False
                prev = h
            return True

    def incr_meta(self, key: str, by: int = 1) -> int:
        """Atomically bump an integer meta counter (e.g. the Lamport clock). No commit, so it
        composes inside an open `tx()`."""
        with self._lock:
            before = self.conn.total_changes
            row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            cur = (int(row["value"]) if row else 0) + by
            self.conn.execute(
                "INSERT INTO meta(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(cur)),
            )
            self._sync_vec_if_clean(before)
            return cur

    def get_version(self) -> int:
        return int(self.get_meta("version") or 0)

    def bump_version(self) -> int:
        with self._lock:
            v = self.get_version() + 1
            self.set_meta("version", str(v))
            return v

    def all_edges(self) -> list[Edge]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT id,from_id,to_id,relation,weight,created_at FROM edges"
            ).fetchall()
            return [
                Edge(
                    id=r["id"],
                    from_id=r["from_id"],
                    to_id=r["to_id"],
                    relation=r["relation"],
                    weight=r["weight"],
                    created_at=_dt(r["created_at"]) or utcnow(),
                )
                for r in rows
            ]

    def edge_count(self) -> int:
        with self._lock:
            return int(self.conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0])

    def edges_by_relation(self, relation: str) -> list[Edge]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT id,from_id,to_id,relation,weight,created_at FROM edges WHERE relation=?",
                (relation,),
            ).fetchall()
            return [
                Edge(
                    id=r["id"],
                    from_id=r["from_id"],
                    to_id=r["to_id"],
                    relation=r["relation"],
                    weight=r["weight"],
                    created_at=_dt(r["created_at"]) or utcnow(),
                )
                for r in rows
            ]

    def reembed(self, embedder) -> int:
        """Recompute every stored vector with `embedder` and re-pin the embedding space.

        Used on import when a strand's embedding space differs from the local one (ADR-006);
        avoids mixing vector spaces. Hub nodes have no vector and are left untouched.
        """
        with self.tx():
            rows = self.conn.execute(
                "SELECT v.id AS id, m.content AS content FROM vectors v JOIN memories m ON m.id=v.id"
            ).fetchall()
            if rows:
                vecs = embedder.embed([r["content"] for r in rows])
                for r, vec in zip(rows, vecs, strict=True):
                    if len(vec) != embedder.dim:
                        raise ValueError("Wrong embedding dimension during re-embedding")
                    self.conn.execute(
                        "UPDATE vectors SET dim=?, data=? WHERE id=?",
                        (len(vec), to_bytes(vec), r["id"]),
                    )
            self.conn.executemany(
                "INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
                [
                    ("embedding_provider", "local"),
                    ("embedding_model", embedder.model),
                    ("embedding_dim", str(embedder.dim)),
                ],
            )
            self._invalidate_vec_cache()
            return len(rows)

    def fingerprints(self) -> list[str]:
        """Stable per-row content strings for the integrity Merkle tree (active rows)."""
        with self._lock:
            out: list[str] = []
            for r in self.conn.execute(
                "SELECT id,type,content,scope,status,valid_from,valid_to FROM memories"
            ):
                out.append(
                    "M|"
                    + "|".join(
                        str(r[c])
                        for c in (
                            "id",
                            "type",
                            "content",
                            "scope",
                            "status",
                            "valid_from",
                            "valid_to",
                        )
                    )
                )
            for r in self.conn.execute("SELECT id,from_id,to_id,relation FROM edges"):
                out.append(
                    "E|" + "|".join(str(r[c]) for c in ("id", "from_id", "to_id", "relation"))
                )
            return out

    def close(self) -> None:
        with self._lock:
            self.conn.commit()
            self.conn.close()


# --- (de)serialization helpers ---


def _ph(seq) -> str:
    return ",".join("?" for _ in seq)


def _clean_attrs(attrs: dict) -> dict:
    return attrs  # attributes are already JSON-safe (incl. our private _reinforced counter)


def _prov_to_dict(p: Provenance) -> dict:
    return {
        "agent": p.agent,
        "ref": p.ref,
        "extractor": p.extractor,
        "origin": p.origin.value,
        "ingested_at": _iso(p.ingested_at),
    }


def _dict_to_prov(d: dict) -> Provenance:
    return Provenance(
        agent=d.get("agent"),
        ref=d.get("ref"),
        extractor=d.get("extractor"),
        origin=Origin(d.get("origin", Origin.USER_ASSERTED.value)),
        ingested_at=_dt(d.get("ingested_at")) or Provenance().ingested_at,
    )


def _tuple_to_memory(row: tuple) -> Memory:
    (
        mid,
        mtype,
        cog,
        content,
        scope,
        attrs_raw,
        importance,
        confidence,
        status,
        prov_raw,
        valid_from,
        valid_to,
        recorded_at,
        created_at,
        updated_at,
        last_seen_at,
    ) = row
    attrs = {} if attrs_raw == "{}" or not attrs_raw else json.loads(attrs_raw)
    prov = (
        [] if prov_raw == "[]" or not prov_raw else [_dict_to_prov(d) for d in json.loads(prov_raw)]
    )
    now_fallback: datetime | None = None

    def _req_dt(s: str | None) -> datetime:
        nonlocal now_fallback
        if s:
            return datetime.fromisoformat(s)
        if now_fallback is None:
            now_fallback = utcnow()
        return now_fallback

    return Memory(
        id=mid,
        type=MemoryType(mtype),
        content=content,
        scope=scope,
        cognitive=Cognitive(cog),
        attributes=attrs,
        importance=importance,
        confidence=confidence,
        status=Status(status),
        provenance=prov,
        valid_from=_req_dt(valid_from),
        valid_to=_dt(valid_to),  # genuinely optional (None = still valid)
        recorded_at=_req_dt(recorded_at),
        created_at=_req_dt(created_at),
        updated_at=_req_dt(updated_at),
        last_seen_at=_req_dt(last_seen_at),
    )


def _row_to_memory(row: sqlite3.Row) -> Memory:
    return Memory(
        id=row["id"],
        type=MemoryType(row["type"]),
        content=row["content"],
        scope=row["scope"],
        cognitive=Cognitive(row["cognitive"]),
        attributes=json.loads(row["attributes"] or "{}"),
        importance=row["importance"],
        confidence=row["confidence"],
        status=Status(row["status"]),
        provenance=[_dict_to_prov(d) for d in json.loads(row["provenance"] or "[]")],
        valid_from=_dt(row["valid_from"]) or utcnow(),
        valid_to=_dt(row["valid_to"]),  # genuinely optional (None = still valid)
        recorded_at=_dt(row["recorded_at"]) or utcnow(),
        created_at=_dt(row["created_at"]) or utcnow(),
        updated_at=_dt(row["updated_at"]) or utcnow(),
        last_seen_at=_dt(row["last_seen_at"]) or utcnow(),
    )


def _fts_query(query: str) -> str:
    terms = _LIKE_TERMS_RE.findall(query.lower())[:12]
    if not terms:
        return ""
    return " OR ".join('"' + t.replace('"', '""') + '"' for t in terms)
