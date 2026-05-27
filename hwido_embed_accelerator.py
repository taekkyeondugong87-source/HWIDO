"""실시간 임베딩 — 습득(PDF·메모리)과 동시에 비동기 벡터화."""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoEmbedAccel")

_POOL: Optional[ThreadPoolExecutor] = None
_POOL_LOCK = threading.Lock()
_KV_PULSE_TS = "hwido_embed_pulse_last_ts"


def realtime_embed_enabled() -> bool:
    if os.getenv("HWIDO_EMBED_REALTIME_ON_INGEST", "1").strip().lower() not in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return False
    try:
        from hwido_system_load import realtime_embed_allowed

        return realtime_embed_allowed()
    except Exception:
        return True


def pulse_with_learning_enabled() -> bool:
    if os.getenv("HWIDO_EMBED_PULSE_WITH_LEARNING", "1").strip().lower() not in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return False
    try:
        from hwido_system_load import embed_pulse_allowed

        return embed_pulse_allowed()
    except Exception:
        return True


def _worker_count() -> int:
    try:
        return max(1, min(8, int(os.getenv("HWIDO_EMBED_INGEST_WORKERS", "4") or 4)))
    except (TypeError, ValueError):
        return 4


def _pool() -> ThreadPoolExecutor:
    global _POOL
    with _POOL_LOCK:
        if _POOL is None:
            _POOL = ThreadPoolExecutor(
                max_workers=_worker_count(),
                thread_name_prefix="HwidoEmbed",
            )
    return _POOL


def _embed_one(content: str) -> Optional[List[float]]:
    try:
        from hwido_local_embeddings import embed_text, is_local_embed_enabled

        if not is_local_embed_enabled():
            return None
        return embed_text((content or "")[:2000])
    except Exception as e:
        logger.debug("[EmbedAccel] embed: %s", e)
        return None


def _chroma_add(
    memory_mgr: Any,
    content: str,
    source: str,
    domain: str,
    body_hash: str,
    hash_val: str,
    embedding: List[float],
) -> bool:
    coll = getattr(memory_mgr, "_chroma_collection", None)
    if coll is None:
        return False
    try:
        doc_id = f"lpdf_{body_hash[:40]}"
        meta = {
            "source": source,
            "domain": domain,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "phase": "active",
            "embedding_hash": hash_val,
        }
        coll.add(
            documents=[content[:2000]],
            embeddings=[embedding],
            metadatas=[meta],
            ids=[doc_id],
        )
        pruner = getattr(memory_mgr, "_pruner_upsert", None)
        if callable(pruner):
            pruner(hash_val, source)
        return True
    except Exception as e:
        logger.debug("[EmbedAccel] chroma: %s", e)
        return False


def schedule_chunk_embedding(
    memory_mgr: Any,
    content: str,
    source: str,
    domain: str,
    body_hash: str,
    hash_val: str,
) -> None:
    """PDF/메모리 저장 직후 비동기 임베딩 — 인제스트 루프 블로킹 최소화."""
    if not realtime_embed_enabled() or memory_mgr is None:
        return
    raw = (content or "").strip()
    if len(raw) < 10:
        return

    def _job() -> None:
        vec = _embed_one(raw)
        if not vec:
            return
        if _chroma_add(memory_mgr, raw, source, domain, body_hash, hash_val, vec):
            try:
                n = int(memory_mgr.get_system_kv("hwido_realtime_embed_ok", "0") or 0)
                memory_mgr.set_system_kv("hwido_realtime_embed_ok", str(n + 1))
            except Exception:
                pass

    try:
        _pool().submit(_job)
    except Exception as e:
        logger.debug("[EmbedAccel] schedule: %s", e)


def run_learning_embed_pulse(
    memory_mgr: Any,
    *,
    batch_size: Optional[int] = None,
    hud_log: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    자율 학습 주기와 병행 — 최근 습득 청크를 임베딩 큐에서 처리.
    Chroma가 있으면 벡터 적재, 없으면 hashing/ST 웜업만 수행.
    """
    from hwido_local_embeddings import (
        get_status,
        is_local_embed_enabled,
        persist_embedding_status,
    )

    if not is_local_embed_enabled():
        return {"skipped": True, "reason": "embeddings_off"}

    batch = batch_size or int(os.getenv("HWIDO_EMBED_PULSE_BATCH", "80") or 80)
    batch = max(10, min(500, batch))

    with sqlite3.connect(memory_mgr.db_path, timeout=12) as conn:
        rows = conn.execute(
            """SELECT id, content, source FROM quantum_vector_docs
               WHERE source LIKE 'local_pdf|%'
                  OR source LIKE 'local_json|%'
                  OR source LIKE 'language_skill|%'
                  OR source LIKE 'synapse%'
                  OR source LIKE 'self_evolution%'
               ORDER BY id DESC LIMIT ?""",
            (batch,),
        ).fetchall()

    if not rows:
        return {"skipped": True, "reason": "no_rows", "batch": 0}

    ok = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=_worker_count()) as ex:
        futures = [ex.submit(_embed_one, (r[1] or "")[:2000]) for r in rows]
        for fut in futures:
            try:
                vec = fut.result(timeout=30)
                if vec and any(abs(v) > 1e-9 for v in vec[:8]):
                    ok += 1
            except Exception:
                pass

    persist_embedding_status(memory_mgr)
    elapsed = time.time() - t0
    _kv_set(memory_mgr, _KV_PULSE_TS, str(time.time()))

    msg = (
        f"[임베딩·실시간] 습득 동시 처리 {ok}/{len(rows)}건 "
        f"({elapsed:.1f}s, 백엔드 {get_status().get('backend', '?')})"
    )
    logger.info(msg)
    if hud_log and ok > 0:
        try:
            hud_log(msg)
        except Exception:
            pass

    return {
        "skipped": False,
        "batch": len(rows),
        "ok": ok,
        "elapsed_sec": round(elapsed, 2),
        "backend": get_status().get("backend", ""),
    }


def _kv_set(mm: Any, key: str, val: str) -> None:
    try:
        mm.set_system_kv(key, val)
    except Exception:
        pass


def pulse_due(memory_mgr: Any, interval_sec: float) -> bool:
    try:
        last = float(memory_mgr.get_system_kv(_KV_PULSE_TS, "0") or 0)
        return (time.time() - last) >= interval_sec
    except (TypeError, ValueError):
        return True


def tick_realtime_with_learning(
    memory_mgr: Any,
    *,
    hud_log: Optional[Any] = None,
) -> None:
    """자율 루프·임베딩 타이머에서 호출."""
    if not pulse_with_learning_enabled():
        return
    try:
        interval = float(os.getenv("HWIDO_EMBED_PULSE_INTERVAL_SEC", "90") or 90)
    except (TypeError, ValueError):
        interval = 90.0
    if not pulse_due(memory_mgr, interval):
        return
    run_learning_embed_pulse(memory_mgr, hud_log=hud_log)
