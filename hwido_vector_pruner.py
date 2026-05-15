"""v32.4-A: Vector index pruning — observation log, soft tombstone, grace purge."""
from __future__ import annotations

import logging
import os
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional, Sequence

logger = logging.getLogger("hwido.vector_pruner")

_PHASE_ACTIVE = "active"
_PHASE_TOMBSTONE = "tombstone"
_PHASE_PURGED = "purged"


def _enabled() -> bool:
    v = (os.getenv("HWIDO_EMBEDDING_GC") or "0").strip().lower()
    return v in ("1", "true", "yes", "on")


def _stale_days() -> float:
    return float(os.getenv("HWIDO_EMBEDDING_STALE_DAYS", "90") or 90)


def _grace_days() -> float:
    return float(os.getenv("HWIDO_EMBEDDING_GRACE_DAYS", "30") or 30)


def _batch_size() -> int:
    return max(1, int(os.getenv("HWIDO_EMBEDDING_GC_BATCH", "200") or 200))


def _dry_run() -> bool:
    return (os.getenv("HWIDO_EMBEDDING_GC_DRY", "0") or "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def ensure_vector_pruner_schema(db_path: str) -> None:
    """Sprint 1-A1: embedding_access_log + indexes."""
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS embedding_access_log (
            embedding_hash TEXT PRIMARY KEY,
            source_doc TEXT NOT NULL DEFAULT '',
            created_ts REAL NOT NULL,
            last_access_ts REAL NOT NULL,
            access_count INTEGER NOT NULL DEFAULT 0,
            phase TEXT NOT NULL DEFAULT 'active',
            tombstone_at REAL,
            purge_after REAL)"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_eal_phase_access "
            "ON embedding_access_log(phase, last_access_ts)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_eal_purge "
            "ON embedding_access_log(phase, purge_after)"
        )
        conn.commit()
    finally:
        conn.close()


class VectorPrunerCoordinator:
    """Observe on search hit; tombstone stale; purge after grace."""

    def __init__(self, memory_mgr: Any):
        self.memory_mgr = memory_mgr
        self.db_path = memory_mgr.db_path
        ensure_vector_pruner_schema(self.db_path)

    def upsert_on_ingest(
        self, embedding_hash: str, source_doc: str = ""
    ) -> None:
        if not embedding_hash:
            return
        now = time.time()
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            conn.execute(
                """INSERT OR IGNORE INTO embedding_access_log
                   (embedding_hash, source_doc, created_ts, last_access_ts, access_count, phase)
                   VALUES (?, ?, ?, ?, 0, 'active')""",
                (embedding_hash, (source_doc or "")[:500], now, now),
            )
            conn.execute(
                """UPDATE embedding_access_log SET source_doc=?
                   WHERE embedding_hash=? AND phase='active' AND source_doc=''""",
                ((source_doc or "")[:500], embedding_hash),
            )
            conn.commit()
        except Exception as e:
            logger.debug("[pruner] upsert ingest: %s", e)
        finally:
            conn.close()

    def record_observations(
        self, hits: Sequence[Dict[str, Any]]
    ) -> int:
        """Collapse: search hit bumps last_access_ts and access_count."""
        if not hits or not _enabled():
            return 0
        now = time.time()
        n = 0
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            for h in hits:
                eh = (h.get("embedding_hash") or h.get("id") or "").strip()
                if not eh:
                    continue
                src = (h.get("source") or h.get("source_doc") or "")[:500]
                conn.execute(
                    """INSERT INTO embedding_access_log
                       (embedding_hash, source_doc, created_ts, last_access_ts, access_count, phase)
                       VALUES (?, ?, ?, ?, 1, 'active')
                       ON CONFLICT(embedding_hash) DO UPDATE SET
                         last_access_ts=excluded.last_access_ts,
                         access_count=access_count+1,
                         source_doc=CASE WHEN excluded.source_doc!='' THEN excluded.source_doc
                                         ELSE embedding_access_log.source_doc END,
                         phase='active',
                         tombstone_at=NULL,
                         purge_after=NULL""",
                    (eh, src, now, now),
                )
                n += 1
            conn.commit()
        except Exception as e:
            logger.debug("[pruner] observe: %s", e)
        finally:
            conn.close()
        return n

    def _active_hashes_whitelist(self) -> set:
        """PDF chunk_hashes still referenced — do not tombstone."""
        out: set = set()
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(
                "SELECT hash FROM chunk_hashes WHERE ref_count > 0 LIMIT 50000"
            ).fetchall()
            conn.close()
            for r in rows:
                h = (r[0] or "").strip()
                if h:
                    out.add(h)
                    if not h.startswith("lpdf:"):
                        out.add(f"lpdf:{h}")
        except Exception:
            pass
        return out

    def run_gc_cycle(self) -> Dict[str, int]:
        """Tombstone stale actives; purge expired tombstones."""
        stats = {"tombstoned": 0, "purged": 0, "skipped_whitelist": 0}
        if not _enabled():
            return stats
        now = time.time()
        stale_cutoff = now - _stale_days() * 86400.0
        grace_sec = _grace_days() * 86400.0
        whitelist = self._active_hashes_whitelist()
        batch = _batch_size()
        dry = _dry_run()

        conn = sqlite3.connect(self.db_path, timeout=15)
        try:
            rows = conn.execute(
                """SELECT embedding_hash, source_doc, created_ts, last_access_ts, access_count
                   FROM embedding_access_log
                   WHERE phase='active'
                     AND last_access_ts < ?
                   ORDER BY last_access_ts ASC
                   LIMIT ?""",
                (stale_cutoff, batch),
            ).fetchall()
            for eh, _src, created_ts, last_access_ts, access_count in rows:
                if eh in whitelist or eh.replace("lpdf:", "") in whitelist:
                    stats["skipped_whitelist"] += 1
                    continue
                if access_count == 0 and created_ts > stale_cutoff:
                    continue
                if not dry:
                    conn.execute(
                        """UPDATE embedding_access_log SET
                           phase='tombstone', tombstone_at=?, purge_after=?
                           WHERE embedding_hash=? AND phase='active'""",
                        (now, now + grace_sec, eh),
                    )
                stats["tombstoned"] += 1

            purge_rows = conn.execute(
                """SELECT embedding_hash FROM embedding_access_log
                   WHERE phase='tombstone' AND purge_after IS NOT NULL AND purge_after < ?
                   LIMIT ?""",
                (now, batch),
            ).fetchall()
            for (eh,) in purge_rows:
                if not dry:
                    conn.execute(
                        """UPDATE embedding_access_log SET phase='purged'
                           WHERE embedding_hash=?""",
                        (eh,),
                    )
                    self._purge_chroma_id(eh)
                stats["purged"] += 1
            if not dry:
                conn.commit()
        except Exception as e:
            logger.warning("[pruner] gc_cycle: %s", e)
        finally:
            conn.close()
        return stats

    def _purge_chroma_id(self, embedding_hash: str) -> None:
        coll = getattr(self.memory_mgr, "_chroma_collection", None)
        if coll is None:
            return
        for cid in _chroma_ids_for_hash(embedding_hash):
            try:
                coll.delete(ids=[cid])
            except Exception as e:
                logger.debug("[pruner] chroma delete %s: %s", cid, e)

    def stats_lines(self) -> List[str]:
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            active = conn.execute(
                "SELECT COUNT(*) FROM embedding_access_log WHERE phase='active'"
            ).fetchone()[0]
            tomb = conn.execute(
                "SELECT COUNT(*) FROM embedding_access_log WHERE phase='tombstone'"
            ).fetchone()[0]
            purged = conn.execute(
                "SELECT COUNT(*) FROM embedding_access_log WHERE phase='purged'"
            ).fetchone()[0]
        except Exception:
            active = tomb = purged = 0
        finally:
            conn.close()
        return [
            f"[VectorGC] active={active} tombstone={tomb} purged={purged}",
            f"  stale>{_stale_days():.0f}d grace={_grace_days():.0f}d dry={_dry_run()}",
        ]

    def chroma_where_active(self) -> Optional[Dict]:
        if not _enabled():
            return None
        return {"phase": {"$eq": _PHASE_ACTIVE}}


def _chroma_ids_for_hash(embedding_hash: str) -> List[str]:
    h = (embedding_hash or "").strip()
    if not h:
        return []
    body = h[5:] if h.startswith("lpdf:") else h.lstrip("h")
    ids = []
    if h.startswith("lpdf:"):
        ids.append(f"lpdf_{body[:40]}")
    else:
        ids.append(f"doc_{abs(hash(body)) if body.isdigit() else abs(hash(h[:100]))}")
    return ids


def hits_from_chroma_results(results: Dict, limit: int = 10) -> List[Dict[str, Any]]:
    """Build observation hits from Chroma query payload."""
    out: List[Dict[str, Any]] = []
    if not results:
        return out
    ids = (results.get("ids") or [[]])[0] if results.get("ids") else []
    metas = (results.get("metadatas") or [[]])[0] if results.get("metadatas") else []
    for i, cid in enumerate(ids[:limit]):
        meta = (metas[i] if i < len(metas) else None) or {}
        eh = meta.get("embedding_hash") or cid
        out.append(
            {
                "id": cid,
                "embedding_hash": eh,
                "source": meta.get("source", ""),
            }
        )
    return out
