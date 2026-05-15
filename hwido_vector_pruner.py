"""v32.4-A: Vector index pruning — soft-delete + 30d grace (schema-first)."""
from __future__ import annotations

import logging
import os
import sqlite3
import time
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger("hwido.vector_pruner")

SOFT_ACTIVE = 0
SOFT_DELETED = 1
SOFT_GRACE_EXPIRED = 2

_DEFAULT_SERVICE = "hwido"


def _pruner_enabled() -> bool:
    v = (os.getenv("HWIDO_VECTOR_PRUNER") or os.getenv("HWIDO_EMBEDDING_GC") or "0")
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


def ensure_vector_pruner_schema(db_path: str) -> None:
    """Sprint 1-A: embedding_access_log (spec columns). Migrates legacy table if needed."""
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(embedding_access_log)").fetchall()]
        if cols and "embedding_id" not in cols:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS embedding_access_log_v324 (
                embedding_id   TEXT PRIMARY KEY,
                source_doc     TEXT NOT NULL,
                last_accessed  INTEGER NOT NULL,
                access_count   INTEGER DEFAULT 0,
                soft_deleted   INTEGER DEFAULT 0,
                soft_deleted_at INTEGER,
                created_at     INTEGER NOT NULL)"""
            )
            legacy_col = "embedding_hash" if "embedding_hash" in cols else cols[0]
            phase_col = "phase" if "phase" in cols else None
            rows = conn.execute(f"SELECT * FROM embedding_access_log LIMIT 500000").fetchall()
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
            embedding_id   TEXT PRIMARY KEY,
            source_doc     TEXT NOT NULL,
            last_accessed  INTEGER NOT NULL,
            access_count   INTEGER DEFAULT 0,
            soft_deleted   INTEGER DEFAULT 0,
            soft_deleted_at INTEGER,
            created_at     INTEGER NOT NULL)"""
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


class VectorPruner:
    def __init__(self, db_path: str, chroma_client: Any = None, kv_store: Any = None):
        self.db_path = db_path
        self.chroma_client = chroma_client
        self.kv_store = kv_store
        self._last_run_ms = 0.0
        ensure_vector_pruner_schema(db_path)

    def _kv_set(self, key: str, val: str) -> None:
        if self.kv_store is None:
            return
        try:
            self.kv_store.set_system_kv(key, val)
        except Exception as e:
            logger.debug("[VectorPruner] kv_set %s: %s", key, e)

    def _kv_get(self, key: str, default: str = "") -> str:
        if self.kv_store is None:
            return default
        try:
            return self.kv_store.get_system_kv(key, default) or default
        except Exception:
            return default

    def record_access(self, embedding_id: str, source_doc: str = "") -> None:
        if not embedding_id:
            return
        now = int(time.time())
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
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
            conn.commit()
        finally:
            conn.close()

    def scan_stale(self, stale_days: Optional[int] = None, limit: Optional[int] = None) -> List[str]:
        stale_days = _stale_days() if stale_days is None else stale_days
        limit = limit or _batch_size()
        if int(stale_days) <= 0:
            cutoff = int(time.time()) + 1
        else:
            cutoff = int(time.time()) - int(stale_days) * 86400
        out: List[str] = []
        try:
            coll = self.chroma_client
            if coll is not None:
                try:
                    coll.count()
                    self._kv_set("vector_pruner_chroma_unreachable", "0")
                except Exception as e:
                    logger.warning("[VectorPruner] Chroma unreachable: %s", e)
                    self._kv_set("vector_pruner_chroma_unreachable", "1")
                    try:
                        from hwido_self_healing import heal_exception

                        heal_exception(
                            RuntimeError(f"vector_pruner_chroma: {e}"),
                            {"category_hint": "vector_pruner_failed"},
                            self.kv_store,
                        )
                    except Exception:
                        pass
        except Exception:
            self._kv_set("vector_pruner_chroma_unreachable", "1")

        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            rows = conn.execute(
                """SELECT embedding_id FROM embedding_access_log
                   WHERE soft_deleted=0 AND last_accessed < ?
                   ORDER BY last_accessed ASC LIMIT ?""",
                (cutoff, limit),
            ).fetchall()
            out = [r[0] for r in rows if r[0]]
        finally:
            conn.close()
        return out

    def soft_delete(self, ids: List[str]) -> int:
        if not ids:
            return 0
        now = int(time.time())
        n = 0
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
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
            conn.commit()
        finally:
            conn.close()
        return n

    def hard_delete_expired(self, grace_days: Optional[int] = None) -> int:
        grace_days = _grace_days() if grace_days is None else grace_days
        cutoff = int(time.time()) - int(grace_days) * 86400
        n = 0
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            rows = conn.execute(
                """SELECT embedding_id FROM embedding_access_log
                   WHERE soft_deleted=1 AND soft_deleted_at IS NOT NULL
                     AND soft_deleted_at < ? LIMIT ?""",
                (cutoff, _batch_size()),
            ).fetchall()
            for (eid,) in rows:
                conn.execute(
                    "DELETE FROM embedding_access_log WHERE embedding_id=?",
                    (eid,),
                )
                self._chroma_delete(eid)
                n += 1
            conn.execute(
                """UPDATE embedding_access_log SET soft_deleted=2
                   WHERE soft_deleted=1 AND soft_deleted_at IS NOT NULL
                     AND soft_deleted_at < ?""",
                (cutoff,),
            )
            conn.commit()
        finally:
            conn.close()
        return n

    def restore_if_referenced(self, embedding_id: str) -> bool:
        if not embedding_id or not self._is_whitelisted(embedding_id):
            return False
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            cur = conn.execute(
                """UPDATE embedding_access_log SET soft_deleted=0, soft_deleted_at=NULL
                   WHERE embedding_id=?""",
                (embedding_id,),
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def stats(self) -> Dict[str, Any]:
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            active = conn.execute(
                "SELECT COUNT(*) FROM embedding_access_log WHERE soft_deleted=0"
            ).fetchone()[0]
            soft = conn.execute(
                "SELECT COUNT(*) FROM embedding_access_log WHERE soft_deleted=1"
            ).fetchone()[0]
            expired = conn.execute(
                "SELECT COUNT(*) FROM embedding_access_log WHERE soft_deleted=2"
            ).fetchone()[0]
        except Exception:
            active = soft = expired = 0
        finally:
            conn.close()
        return {
            "active": active,
            "soft": soft,
            "expired": expired,
            "last_run_ms": int(self._last_run_ms),
            "chroma_unreachable": self._kv_get("vector_pruner_chroma_unreachable", "0") == "1",
        }

    def stats_lines(self) -> List[str]:
        s = self.stats()
        return [
            f"[Vector] active={s['active']} soft={s['soft']} expired={s['expired']}",
            f"  last_run={s['last_run_ms']}ms chroma_down={s['chroma_unreachable']}",
            f"  stale>{_stale_days()}d grace>{_grace_days()}d batch={_batch_size()}",
            f"  enabled={_pruner_enabled()}",
        ]

    def run_full_cycle(self, force: bool = False) -> Dict[str, int]:
        t0 = time.time()
        if not _pruner_enabled() and not force:
            return {"stale": 0, "soft": 0, "hard": 0}
        stale_ids = self.scan_stale()
        soft_n = self.soft_delete(stale_ids)
        hard_n = self.hard_delete_expired()
        self._last_run_ms = (time.time() - t0) * 1000.0
        self._kv_set("vector_pruner_last_run_ts", str(int(time.time())))
        return {"stale": len(stale_ids), "soft": soft_n, "hard": hard_n}

    def chroma_where_active(self) -> Optional[Dict]:
        if not _pruner_enabled():
            return None
        return {"phase": {"$eq": "active"}}

    def _is_whitelisted(self, embedding_id: str) -> bool:
        body = embedding_id[5:] if embedding_id.startswith("lpdf:") else embedding_id
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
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
                coll.update(ids=[cid], metadatas=[{"phase": "tombstone"}])
            except Exception:
                pass

    def _chroma_delete(self, embedding_id: str) -> None:
        coll = self.chroma_client
        if coll is None:
            return
        for cid in _chroma_ids_for_hash(embedding_id):
            try:
                coll.delete(ids=[cid])
            except Exception as e:
                logger.debug("[VectorPruner] chroma delete %s: %s", cid, e)


class VectorPrunerCoordinator:
    """Adapter for MemoryManager / hwido_main."""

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
        if meta.get("phase") == "tombstone":
            continue
        eh = meta.get("embedding_hash") or meta.get("embedding_id") or cid
        out.append({"id": cid, "embedding_hash": eh, "source": meta.get("source", "")})
    return out
