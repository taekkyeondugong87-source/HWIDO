"""v32.4-A: Vector index pruning — soft-delete + grace (Hardening-α)."""
from __future__ import annotations

import functools
import logging
import os
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, TypeVar

logger = logging.getLogger("hwido.vector_pruner")

SOFT_ACTIVE = 0
SOFT_DELETED = 1
SOFT_GRACE_EXPIRED = 2

T = TypeVar("T")


def _pruner_enabled() -> bool:
    v = os.getenv("HWIDO_VECTOR_PRUNER") or os.getenv("HWIDO_EMBEDDING_GC") or "0"
    return v.strip().lower() in ("1", "true", "yes", "on")


def _stale_days() -> int:
    return int(
        os.getenv("HWIDO_VECTOR_PRUNE_STALE_DAYS")
        or os.getenv("HWIDO_EMBEDDING_STALE_DAYS")
        or "30"
    )


def _grace_days() -> int:
    return int(
        os.getenv("HWIDO_VECTOR_PRUNE_GRACE_DAYS")
        or os.getenv("HWIDO_EMBEDDING_GRACE_DAYS")
        or "30"
    )


def _batch_size() -> int:
    return max(1, int(os.getenv("HWIDO_VECTOR_PRUNE_BATCH", "500") or 500))


def _connect(db_path: str) -> sqlite3.Connection:
    return sqlite3.connect(db_path, timeout=5.0, isolation_level=None)


def ensure_vector_pruner_schema(db_path: str) -> None:
    conn = _connect(db_path)
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(embedding_access_log)").fetchall()]
        if cols and "embedding_id" not in cols:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS embedding_access_log_v324 (
                embedding_id TEXT PRIMARY KEY,
                source_doc TEXT NOT NULL,
                last_accessed INTEGER NOT NULL,
                access_count INTEGER DEFAULT 0,
                soft_deleted INTEGER DEFAULT 0,
                soft_deleted_at INTEGER,
                created_at INTEGER NOT NULL)"""
            )
            legacy_col = "embedding_hash" if "embedding_hash" in cols else cols[0]
            phase_col = "phase" if "phase" in cols else None
            rows = conn.execute("SELECT * FROM embedding_access_log LIMIT 500000").fetchall()
            for row in rows:
                d = dict(zip(cols, row))
                eid = d.get("embedding_hash") or d.get("embedding_id") or ""
                if not eid:
                    continue
                sd = SOFT_ACTIVE
                if phase_col and d.get("phase") in ("tombstone", "purged"):
                    sd = SOFT_DELETED
                ts = int(d.get("last_access_ts") or d.get("last_accessed") or time.time())
                ca = int(d.get("created_ts") or d.get("created_at") or ts)
                conn.execute(
                    """INSERT OR IGNORE INTO embedding_access_log_v324
                       (embedding_id, source_doc, last_accessed, access_count,
                        soft_deleted, soft_deleted_at, created_at)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        eid,
                        (d.get("source_doc") or "")[:500],
                        ts,
                        int(d.get("access_count") or 0),
                        sd,
                        int(d.get("tombstone_at") or d.get("soft_deleted_at") or 0) or None,
                        ca,
                    ),
                )
            conn.execute("DROP TABLE embedding_access_log")
            conn.execute(
                "ALTER TABLE embedding_access_log_v324 RENAME TO embedding_access_log"
            )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS embedding_access_log (
            embedding_id TEXT PRIMARY KEY,
            source_doc TEXT NOT NULL,
            last_accessed INTEGER NOT NULL,
            access_count INTEGER DEFAULT 0,
            soft_deleted INTEGER DEFAULT 0,
            soft_deleted_at INTEGER,
            created_at INTEGER NOT NULL)"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_eal_last_accessed "
            "ON embedding_access_log(last_accessed)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_eal_soft_deleted "
            "ON embedding_access_log(soft_deleted, soft_deleted_at)"
        )
        conn.commit()
    finally:
        conn.close()


def _safe_public(default_return: T) -> Callable:
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(self: "VectorPruner", *args: Any, **kwargs: Any) -> Any:
            try:
                return func(self, *args, **kwargs)
            except Exception as e:
                logger.error(
                    "%s.%s failed: %s",
                    self.__class__.__name__,
                    func.__name__,
                    type(e).__name__,
                )
                try:
                    self._heal_forward(
                        "vector_pruner_failed",
                        method=func.__name__,
                        err=type(e).__name__,
                    )
                except Exception:
                    pass
                return default_return

        return wrapper

    return decorator


class VectorPruner:
    def __init__(self, db_path: str, chroma_client: Any = None, kv_store: Any = None):
        self.db_path = db_path
        self.chroma_client = chroma_client
        self.kv_store = kv_store
        self._last_run_ms: float = 0.0
        ensure_vector_pruner_schema(db_path)

    def _heal_forward(self, category: str, **detail: object) -> None:
        try:
            from hwido_self_healing import heal_exception

            heal_exception(
                RuntimeError(f"{category}: {detail}"),
                {"category_hint": category, **{k: str(v) for k, v in detail.items()}},
                self.kv_store,
            )
        except Exception:
            pass

    def _kv_set(self, key: str, val: str) -> None:
        if self.kv_store is None:
            return
        try:
            self.kv_store.set_system_kv(key, val)
        except Exception as e:
            logger.debug("[VectorPruner] kv_set %s: %s", key, type(e).__name__)

    def _kv_get(self, key: str, default: str = "") -> str:
        if self.kv_store is None:
            return default
        try:
            return self.kv_store.get_system_kv(key, default) or default
        except Exception:
            return default

    @_safe_public(None)
    def record_access(self, embedding_id: str, source_doc: str = "") -> None:
        if not embedding_id:
            return
        now = int(time.time())
        conn = _connect(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """INSERT INTO embedding_access_log
                   (embedding_id, source_doc, last_accessed, access_count,
                    soft_deleted, created_at)
                   VALUES (?, ?, ?, 1, 0, ?)
                   ON CONFLICT(embedding_id) DO UPDATE SET
                     last_accessed=excluded.last_accessed,
                     access_count=access_count+1,
                     source_doc=CASE WHEN excluded.source_doc!='' THEN excluded.source_doc
                                     ELSE embedding_access_log.source_doc END,
                     soft_deleted=0,
                     soft_deleted_at=NULL""",
                (embedding_id, (source_doc or "")[:500], now, now),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @_safe_public([])
    def scan_stale(self, stale_days: Optional[int] = None, limit: Optional[int] = None) -> List[str]:
        stale_days = _stale_days() if stale_days is None else stale_days
        lim = limit or _batch_size()
        if int(stale_days) <= 0:
            cutoff = int(time.time()) + 1
        else:
            cutoff = int(time.time()) - int(stale_days) * 86400

        try:
            coll = self.chroma_client
            if coll is not None:
                try:
                    coll.count()
                    self._kv_set("vector_pruner_chroma_unreachable", "0")
                except Exception as e:
                    logger.warning("[VectorPruner] Chroma unreachable: %s", type(e).__name__)
                    self._kv_set("vector_pruner_chroma_unreachable", "1")
                    self._heal_forward("vector_pruner_failed", phase="chroma_count")
        except Exception:
            self._kv_set("vector_pruner_chroma_unreachable", "1")

        conn = _connect(self.db_path)
        try:
            rows = conn.execute(
                """SELECT embedding_id FROM embedding_access_log
                   WHERE soft_deleted=0 AND last_accessed < ?
                   ORDER BY access_count ASC, last_accessed ASC LIMIT ?""",
                (cutoff, lim),
            ).fetchall()
            return [r[0] for r in rows if r[0]]
        finally:
            conn.close()

    @_safe_public(0)
    def soft_delete(self, ids: List[str]) -> int:
        if not ids:
            return 0
        now = int(time.time())
        n = 0
        conn = _connect(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            for eid in ids:
                if self._is_whitelisted(eid):
                    continue
                cur = conn.execute(
                    """UPDATE embedding_access_log SET soft_deleted=1, soft_deleted_at=?
                       WHERE embedding_id=? AND soft_deleted=0""",
                    (now, eid),
                )
                if cur.rowcount:
                    n += 1
                    self._chroma_mark_tombstone(eid)
            conn.execute("COMMIT")
            if n:
                self._kv_set("vector_pruner_last_pruned", str(n))
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        return n

    @_safe_public(0)
    def hard_delete_expired(self, grace_days: Optional[int] = None) -> int:
        grace = _grace_days() if grace_days is None else int(grace_days)
        cutoff = int(time.time()) - grace * 86400

        pending_raw = self._kv_get("vector_pruner_pending_chroma_delete", "")
        pending_first = [x for x in pending_raw.split(",") if x][: _batch_size()]

        conn = _connect(self.db_path)
        try:
            rows = conn.execute(
                """SELECT embedding_id, source_doc FROM embedding_access_log
                   WHERE soft_deleted=1 AND soft_deleted_at IS NOT NULL
                     AND soft_deleted_at < ?
                   ORDER BY soft_deleted_at ASC LIMIT ?""",
                (cutoff, _batch_size()),
            ).fetchall()
        finally:
            conn.close()

        candidates = list({r[0] for r in rows if r[0]} | set(pending_first))
        if not candidates:
            return 0

        deleted_ids: List[str] = []
        still_pending: List[str] = []
        for emb_id in candidates:
            if self._chroma_delete_ids(emb_id):
                deleted_ids.append(emb_id)
            else:
                still_pending.append(emb_id)

        if deleted_ids:
            conn = _connect(self.db_path)
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.executemany(
                    "DELETE FROM embedding_access_log WHERE embedding_id=?",
                    [(i,) for i in deleted_ids],
                )
                conn.execute(
                    """UPDATE embedding_access_log SET soft_deleted=2
                       WHERE soft_deleted=1 AND soft_deleted_at IS NOT NULL
                         AND soft_deleted_at < ?""",
                    (cutoff,),
                )
                conn.execute("COMMIT")
            except Exception as e:
                conn.execute("ROLLBACK")
                self._heal_forward("vector_pruner_failed", phase="hard_delete_sqlite")
                logger.warning("[VectorPruner] hard_delete sqlite: %s", type(e).__name__)
                return 0
            finally:
                conn.close()

        if still_pending:
            self._kv_set(
                "vector_pruner_pending_chroma_delete",
                ",".join(still_pending[:1000]),
            )
            self._heal_forward(
                "vector_pruner_failed",
                phase="hard_delete_chroma_partial",
                pending=len(still_pending),
            )
        else:
            self._kv_set("vector_pruner_pending_chroma_delete", "")

        return len(deleted_ids)

    @_safe_public(False)
    def restore_if_referenced(self, embedding_id: str) -> bool:
        if not embedding_id or not self._is_whitelisted(embedding_id):
            return False
        now = int(time.time())
        conn = _connect(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                """UPDATE embedding_access_log
                   SET soft_deleted=0, soft_deleted_at=NULL,
                       access_count=access_count+1, last_accessed=?
                   WHERE embedding_id=? AND soft_deleted=1""",
                (now, embedding_id),
            )
            conn.execute("COMMIT")
            if cur.rowcount > 0:
                self._kv_set(
                    "vector_pruner_last_restored",
                    str(int(self._kv_get("vector_pruner_last_restored", "0") or 0) + 1),
                )
            return cur.rowcount > 0
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @_safe_public({})
    def stats(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "active": 0,
            "soft": 0,
            "expired_candidates": 0,
            "last_run_ms": None,
            "last_run_ts": None,
            "last_pruned": 0,
            "last_restored": 0,
            "pending_chroma_delete": 0,
            "chroma_unreachable": False,
        }
        conn = _connect(self.db_path)
        try:
            out["active"] = conn.execute(
                "SELECT COUNT(*) FROM embedding_access_log WHERE soft_deleted=0"
            ).fetchone()[0]
            out["soft"] = conn.execute(
                "SELECT COUNT(*) FROM embedding_access_log WHERE soft_deleted=1"
            ).fetchone()[0]
            cutoff = int(time.time()) - _grace_days() * 86400
            out["expired_candidates"] = conn.execute(
                """SELECT COUNT(*) FROM embedding_access_log
                   WHERE soft_deleted=1 AND soft_deleted_at IS NOT NULL
                     AND soft_deleted_at < ?""",
                (cutoff,),
            ).fetchone()[0]
        finally:
            conn.close()

        kv_ms = self._kv_get("vector_pruner_last_run_ms", "")
        out["last_run_ms"] = int(kv_ms) if kv_ms.isdigit() else int(self._last_run_ms)
        out["last_run_ts"] = self._kv_get("vector_pruner_last_run_ts") or None
        out["last_pruned"] = int(self._kv_get("vector_pruner_last_pruned") or 0)
        out["last_restored"] = int(self._kv_get("vector_pruner_last_restored") or 0)
        pending = self._kv_get("vector_pruner_pending_chroma_delete", "")
        out["pending_chroma_delete"] = len([x for x in pending.split(",") if x])
        out["chroma_unreachable"] = self._kv_get("vector_pruner_chroma_unreachable", "0") == "1"
        return out

    def stats_lines(self) -> List[str]:
        s = self.stats()
        return [
            f"[Vector] active={s['active']} soft={s['soft']} expired_cand={s['expired_candidates']}",
            f"  last_run={s['last_run_ms']}ms pending_chroma={s['pending_chroma_delete']}",
            f"  pruned={s['last_pruned']} restored={s['last_restored']} chroma_down={s['chroma_unreachable']}",
            f"  stale>{_stale_days()}d grace>{_grace_days()}d batch={_batch_size()}",
        ]

    @_safe_public({"stale": 0, "soft": 0, "hard": 0})
    def run_full_cycle(self, force: bool = False) -> Dict[str, int]:
        t0 = time.time()
        if not _pruner_enabled() and not force:
            return {"stale": 0, "soft": 0, "hard": 0}
        stale_ids = self.scan_stale()
        soft_n = self.soft_delete(stale_ids)
        hard_n = self.hard_delete_expired()
        self._last_run_ms = (time.time() - t0) * 1000.0
        self._kv_set("vector_pruner_last_run_ms", str(int(self._last_run_ms)))
        self._kv_set("vector_pruner_last_run_ts", str(int(time.time())))
        return {"stale": len(stale_ids), "soft": soft_n, "hard": hard_n}

    def chroma_where_active(self) -> Optional[Dict]:
        if not _pruner_enabled():
            return None
        return {"phase": {"$eq": "active"}}

    def _is_whitelisted(self, embedding_id: str) -> bool:
        body = embedding_id[5:] if embedding_id.startswith("lpdf:") else embedding_id
        try:
            conn = _connect(self.db_path)
            row = conn.execute(
                "SELECT ref_count FROM chunk_hashes WHERE hash=? LIMIT 1",
                (body,),
            ).fetchone()
            conn.close()
            return row is not None and int(row[0] or 0) > 0
        except Exception:
            return False

    def _chroma_mark_tombstone(self, embedding_id: str) -> None:
        coll = self.chroma_client
        if coll is None:
            return
        for cid in _chroma_ids_for_hash(embedding_id):
            try:
                coll.update(ids=[cid], metadatas=[{"phase": "tombstone", "soft_deleted": True}])
            except Exception:
                pass

    def _chroma_delete_ids(self, embedding_id: str) -> bool:
        coll = self.chroma_client
        if coll is None:
            return True
        ok_any = False
        for cid in _chroma_ids_for_hash(embedding_id):
            try:
                coll.delete(ids=[cid])
                ok_any = True
            except Exception as e:
                logger.warning(
                    "chroma_delete_failed id=%s err=%s",
                    cid,
                    type(e).__name__,
                )
        return ok_any


class VectorPrunerCoordinator:
    def __init__(self, memory_mgr: Any):
        self.memory_mgr = memory_mgr
        self._pr = VectorPruner(
            memory_mgr.db_path,
            getattr(memory_mgr, "_chroma_collection", None),
            memory_mgr,
        )

    def upsert_on_ingest(self, embedding_id: str, source_doc: str = "") -> None:
        if _pruner_enabled():
            self._pr.record_access(embedding_id, source_doc)

    def record_observations(self, hits: Sequence[Dict[str, Any]]) -> int:
        n = 0
        for h in hits:
            eid = (h.get("embedding_hash") or h.get("embedding_id") or h.get("id") or "").strip()
            if eid:
                self._pr.record_access(eid, h.get("source") or h.get("source_doc") or "")
                n += 1
        return n

    def run_gc_cycle(self) -> Dict[str, int]:
        return self._pr.run_full_cycle(force=False)

    def stats_lines(self) -> List[str]:
        return self._pr.stats_lines()

    def chroma_where_active(self) -> Optional[Dict]:
        return self._pr.chroma_where_active()

    @property
    def pruner(self) -> VectorPruner:
        return self._pr


def _chroma_ids_for_hash(embedding_id: str) -> List[str]:
    h = (embedding_id or "").strip()
    if not h:
        return []
    body = h[5:] if h.startswith("lpdf:") else h.lstrip("h")
    if h.startswith("lpdf:"):
        return [f"lpdf_{body[:40]}"]
    return [f"doc_{abs(hash(body)) if body.isdigit() else abs(hash(h[:100]))}"]


def hits_from_chroma_results(results: Dict, limit: int = 10) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not results:
        return out
    ids = (results.get("ids") or [[]])[0] if results.get("ids") else []
    metas = (results.get("metadatas") or [[]])[0] if results.get("metadatas") else []
    for i, cid in enumerate(ids[:limit]):
        meta = (metas[i] if i < len(metas) else None) or {}
        if meta.get("phase") == "tombstone" or meta.get("soft_deleted"):
            continue
        eh = meta.get("embedding_hash") or meta.get("embedding_id") or cid
        out.append({"id": cid, "embedding_hash": eh, "source": meta.get("source", "")})
    return out


if __name__ == "__main__":
    import tempfile

    db = os.path.join(tempfile.gettempdir(), "vector_pruner_smoke.db")
    p = VectorPruner(db, None, None)
    p.record_access("lpdf:abc", "t.pdf")
    print("vector_pruner smoke", p.stats())
