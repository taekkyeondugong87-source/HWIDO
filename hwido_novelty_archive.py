"""hwido_novelty_archive.py — v32.0 Phase 6 NoveltyArchive (내재 동기)."""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import struct
import time
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoNovelty")

_MEM_CACHE: List[Dict[str, Any]] = []
_MEM_NOVELTY_HISTORY: List[float] = []
_QUEUE_KEY = "hwido_novelty_learning_queue"
_CLUSTER_COS = 0.85

try:
    import numpy as np

    _HAS_NUMPY = True
except ImportError:
    np = None  # type: ignore
    _HAS_NUMPY = False


def _env_on() -> bool:
    return (os.getenv("HWIDO_NOVELTY_ARCHIVE", "0") or "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _capacity() -> int:
    try:
        return max(100, int(os.getenv("HWIDO_NOVELTY_CAPACITY", "10000") or "10000"))
    except (TypeError, ValueError):
        return 10000


def _topk() -> int:
    try:
        return max(1, int(os.getenv("HWIDO_NOVELTY_TOPK", "5") or "5"))
    except (TypeError, ValueError):
        return 5


def _trigger_threshold() -> float:
    try:
        return float(os.getenv("HWIDO_NOVELTY_TRIGGER_THRESHOLD", "0.55") or "0.55")
    except (TypeError, ValueError):
        return 0.55


def _reward_weight() -> float:
    try:
        return float(os.getenv("HWIDO_INTRINSIC_REWARD_WEIGHT", "1.0") or "1.0")
    except (TypeError, ValueError):
        return 1.0


def _embed_dim() -> int:
    try:
        return max(8, int(os.getenv("HWIDO_NOVELTY_EMBED_DIM", "384") or "384"))
    except (TypeError, ValueError):
        return 384


def ensure_novelty_schema(db_path: str) -> None:
    """v32 novelty_archive 테이블·인덱스 (구 v27 descriptor 스키마 마이그레이션)."""
    for attempt in range(3):
        try:
            conn = sqlite3.connect(db_path, timeout=10)
            cols = [r[1] for r in conn.execute("PRAGMA table_info(novelty_archive)").fetchall()]
            if cols and "embedding" not in cols:
                conn.execute("ALTER TABLE novelty_archive RENAME TO novelty_archive_legacy_v27")
                conn.commit()
                cols = []
            if not cols:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS novelty_archive (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    embedding BLOB NOT NULL,
                    meta TEXT NOT NULL DEFAULT '{}',
                    novelty REAL NOT NULL DEFAULT 0,
                    intrinsic_reward REAL NOT NULL DEFAULT 0,
                    ts REAL NOT NULL
                )"""
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_novelty_ts ON novelty_archive(ts)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_novelty_score ON novelty_archive(novelty)"
            )
            conn.commit()
            conn.close()
            return
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < 2:
                time.sleep(0.15 * (attempt + 1))
                continue
            logger.warning(f"[Novelty] schema: {e}")
            return
        except Exception as e:
            logger.warning(f"[Novelty] schema: {e}")
            return


def embed_user_text(text: str) -> Optional[Any]:
    """로컬 임베딩 또는 해시 폴백."""
    if not _HAS_NUMPY:
        return None
    try:
        from hwido_local_embeddings import embed_text

        vec = embed_text((text or "")[:2000])
        if vec:
            return _normalize_vec(np.array(vec, dtype=np.float32))
    except Exception:
        pass
    # hash fallback
    dim = _embed_dim()
    h = abs(hash((text or "")[:500])) % (2**31)
    rng = np.random.RandomState(h)
    return _normalize_vec(rng.randn(dim).astype(np.float32))


def _normalize_vec(v: Any) -> Any:
    if not _HAS_NUMPY:
        return v
    n = float(np.linalg.norm(v))
    if n < 1e-9:
        return v
    return v / n


def _align_dim(v: Any, dim: int) -> Any:
    if not _HAS_NUMPY:
        return v
    cur = len(v)
    if cur == dim:
        return v
    logger.warning(f"[Novelty] embedding dim {cur} → {dim} pad/trunc")
    if cur > dim:
        return v[:dim]
    out = np.zeros(dim, dtype=np.float32)
    out[:cur] = v
    return _normalize_vec(out)


def _blob_pack(v: Any) -> bytes:
    if not _HAS_NUMPY:
        return b""
    arr = np.asarray(v, dtype=np.float32)
    return struct.pack(f"{len(arr)}f", *arr.tolist())


def _blob_unpack(blob: bytes, dim: int) -> Any:
    if not _HAS_NUMPY or not blob:
        return None
    n = len(blob) // 4
    vec = np.array(struct.unpack(f"{n}f", blob), dtype=np.float32)
    return _align_dim(vec, dim)


def _cosine(a: Any, b: Any) -> float:
    if not _HAS_NUMPY:
        return 0.0
    return float(np.dot(a, b))


def _db_connect(db_path: str) -> Optional[sqlite3.Connection]:
    for attempt in range(3):
        try:
            return sqlite3.connect(db_path, timeout=10)
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < 2:
                time.sleep(0.2 * (attempt + 1))
                continue
            logger.warning(f"[Novelty] DB locked → memory fallback: {e}")
            return None
    return None


class NoveltyArchive:
    def __init__(self, db_path: str, capacity: Optional[int] = None) -> None:
        self.db_path = db_path
        self.capacity = capacity or _capacity()
        self._use_mem = False
        ensure_novelty_schema(db_path)
        self._dim = _embed_dim()

    def _fetch_vectors(self, limit: int = 500) -> List[Tuple[int, Any, float, str]]:
        conn = _db_connect(self.db_path)
        if conn is None:
            self._use_mem = True
            out = []
            for i, row in enumerate(_MEM_CACHE[-limit:]):
                out.append((i, row["vec"], row.get("novelty", 0.0), row.get("meta", "{}")))
            return out
        try:
            rows = conn.execute(
                "SELECT id, embedding, novelty, meta FROM novelty_archive ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            conn.close()
            out = []
            for rid, blob, nov, meta in rows:
                vec = _blob_unpack(blob, self._dim)
                if vec is not None:
                    out.append((rid, vec, float(nov or 0), meta or "{}"))
            return out
        except Exception as e:
            logger.warning(f"[Novelty] fetch: {e}")
            self._use_mem = True
            return []

    def novelty_score(self, embedding: Any) -> float:
        if not _HAS_NUMPY or embedding is None:
            return 0.5
        embedding = _align_dim(embedding, self._dim)
        rows = self._fetch_vectors(800)
        if not rows:
            return 1.0
        sims: List[float] = []
        for _, vec, _, _ in rows:
            sims.append(_cosine(embedding, vec))
        sims.sort(reverse=True)
        k = min(_topk(), len(sims))
        mean_top = sum(sims[:k]) / k if k else 0.0
        return max(0.0, min(1.0, 1.0 - mean_top))

    def learning_progress(self) -> float:
        hist = _MEM_NOVELTY_HISTORY[-100:]
        if len(hist) < 3 or not _HAS_NUMPY:
            return 0.1
        x = np.arange(len(hist), dtype=np.float32)
        y = np.array(hist, dtype=np.float32)
        slope = float(np.polyfit(x, y, 1)[0])
        return max(0.0, min(1.0, 0.5 + slope * 10.0))

    def intrinsic_reward(self, embedding: Any) -> float:
        nov = self.novelty_score(embedding)
        lp = self.learning_progress()
        return max(0.0, min(1.0, nov * max(lp, 0.1) * _reward_weight()))

    def add(self, embedding: Any, meta: Optional[Dict[str, Any]] = None) -> Tuple[float, float]:
        if not _env_on() or not _HAS_NUMPY or embedding is None:
            return 0.0, 0.0
        embedding = _align_dim(embedding, self._dim)
        nov = self.novelty_score(embedding)
        ir = self.intrinsic_reward(embedding)
        _MEM_NOVELTY_HISTORY.append(nov)
        if len(_MEM_NOVELTY_HISTORY) > 500:
            del _MEM_NOVELTY_HISTORY[:-500]
        meta_j = json.dumps(meta or {}, ensure_ascii=False)
        ts = time.time()
        row = {"vec": embedding, "meta": meta_j, "novelty": nov, "intrinsic_reward": ir, "ts": ts}
        if self._use_mem:
            _MEM_CACHE.append(row)
            if len(_MEM_CACHE) > self.capacity:
                del _MEM_CACHE[: len(_MEM_CACHE) - self.capacity]
        else:
            conn = _db_connect(self.db_path)
            if conn is None:
                self._use_mem = True
                _MEM_CACHE.append(row)
            else:
                try:
                    conn.execute(
                        "INSERT INTO novelty_archive (embedding, meta, novelty, intrinsic_reward, ts) VALUES (?,?,?,?,?)",
                        (_blob_pack(embedding), meta_j, nov, ir, ts),
                    )
                    cnt = conn.execute("SELECT COUNT(*) FROM novelty_archive").fetchone()[0]
                    if cnt > self.capacity:
                        conn.execute(
                            "DELETE FROM novelty_archive WHERE id IN (SELECT id FROM novelty_archive ORDER BY ts ASC LIMIT ?)",
                            (cnt - self.capacity,),
                        )
                    conn.commit()
                    conn.close()
                except Exception as e:
                    logger.warning(f"[Novelty] add DB: {e}")
                    self._use_mem = True
                    _MEM_CACHE.append(row)
        return nov, ir

    def get_top_novel(self, n: int = 10) -> List[Dict[str, Any]]:
        conn = _db_connect(self.db_path)
        rows: List[Tuple] = []
        if conn:
            try:
                rows = conn.execute(
                    "SELECT novelty, intrinsic_reward, meta, ts FROM novelty_archive ORDER BY novelty DESC LIMIT ?",
                    (n,),
                ).fetchall()
                conn.close()
            except Exception:
                pass
        if not rows and _MEM_CACHE:
            tmp = sorted(_MEM_CACHE, key=lambda r: r.get("novelty", 0), reverse=True)[:n]
            out = []
            for r in tmp:
                try:
                    meta = json.loads(r.get("meta", "{}"))
                except json.JSONDecodeError:
                    meta = {}
                out.append(
                    {
                        "novelty": r.get("novelty", 0),
                        "intrinsic_reward": r.get("intrinsic_reward", 0),
                        "meta": meta,
                        "ts": r.get("ts", 0),
                    }
                )
            return out
        out = []
        for nov, ir, meta_j, ts in rows:
            try:
                meta = json.loads(meta_j or "{}")
            except json.JSONDecodeError:
                meta = {}
            out.append(
                {
                    "novelty": float(nov),
                    "intrinsic_reward": float(ir),
                    "meta": meta,
                    "ts": float(ts),
                }
            )
        return out


def _queue_read(memory_mgr: Any) -> List[Dict[str, Any]]:
    try:
        raw = memory_mgr.get_system_kv(_QUEUE_KEY, "[]") or "[]"
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []


def _queue_write(memory_mgr: Any, items: List[Dict[str, Any]]) -> None:
    memory_mgr.set_system_kv(_QUEUE_KEY, json.dumps(items[-200:], ensure_ascii=False))


def _cluster_duplicate(queue: List[Dict[str, Any]], embedding: Any) -> bool:
    if not _HAS_NUMPY or embedding is None:
        return False
    emb = _align_dim(embedding, _embed_dim())
    for item in queue:
        prev = item.get("embedding")
        if prev is None:
            continue
        pv = np.array(prev, dtype=np.float32)
        if _cosine(emb, _align_dim(pv, len(emb))) >= _CLUSTER_COS:
            return True
    return False


def enqueue_deep_learning(
    memory_mgr: Any,
    embedding: Any,
    meta: Dict[str, Any],
    intrinsic_reward: float,
) -> bool:
    """심화 학습 큐 등록 — 중복 군집 스킵."""
    if intrinsic_reward < _trigger_threshold():
        return False
    if _cluster_duplicate(_queue_read(memory_mgr), embedding):
        return False
    q = _queue_read(memory_mgr)
    entry = {
        "ts": time.time(),
        "meta": meta,
        "intrinsic_reward": intrinsic_reward,
        "embedding": embedding.tolist() if _HAS_NUMPY and hasattr(embedding, "tolist") else [],
        "topic": (meta.get("text") or meta.get("intent") or "")[:120],
    }
    q.insert(0, entry)
    _queue_write(memory_mgr, q)
    try:
        memory_mgr.set_system_kv("hwido_novelty_last_enqueue_ts", str(time.time()))
    except Exception:
        pass
    return True


def pop_novelty_learning_batch(memory_mgr: Any, max_items: int = 3) -> List[Dict[str, Any]]:
    q = _queue_read(memory_mgr)
    if not q:
        return []
    batch = q[:max_items]
    _queue_write(memory_mgr, q[max_items:])
    return batch


def novelty_queue_length(memory_mgr: Any) -> int:
    return len(_queue_read(memory_mgr))


def novelty_after_turn(
    memory_mgr: Any,
    user_text: str,
    intent: str = "",
) -> Dict[str, Any]:
    """Brain 턴 종료 — add + belief_state + 큐 트리거."""
    out: Dict[str, Any] = {"novelty": 0.0, "intrinsic_reward": 0.0, "queued": False}
    if not _env_on():
        return out
    vec = embed_user_text(user_text)
    if vec is None:
        return out
    arch = NoveltyArchive(memory_mgr.db_path)
    nov, ir = arch.add(vec, {"text": user_text[:500], "intent": intent})
    out["novelty"] = nov
    out["intrinsic_reward"] = ir
    try:
        memory_mgr.set_system_kv(
            "belief_state_novelty",
            json.dumps({"novelty": nov, "intrinsic_reward": ir, "ts": time.time()}),
        )
    except Exception:
        pass
    if enqueue_deep_learning(memory_mgr, vec, {"text": user_text, "intent": intent}, ir):
        out["queued"] = True
        memory_mgr.set_system_kv("hwido_novelty_queue_pending_hud", "1")
    return out


def build_curiosity_report(memory_mgr: Any) -> str:
    arch = NoveltyArchive(memory_mgr.db_path)
    recent = _MEM_NOVELTY_HISTORY[-50:]
    avg50 = sum(recent) / len(recent) if recent else 0.0
    top = arch.get_top_novel(10)
    qlen = novelty_queue_length(memory_mgr)
    lines = [
        "v32.0 NoveltyArchive — 호기심 보고",
        f"최근 50턴 novelty 평균: {avg50:.3f}",
        f"learning_progress: {arch.learning_progress():.3f}",
        f"자율 심화 학습 큐: {qlen}건",
        "",
        "Top 10 novel 입력:",
    ]
    for i, row in enumerate(top, 1):
        txt = (row.get("meta") or {}).get("text", "")[:50]
        lines.append(
            f"  {i}. novelty={row.get('novelty', 0):.3f} ir={row.get('intrinsic_reward', 0):.3f} «{txt}»"
        )
    # histogram 5 bins
    hist = [0, 0, 0, 0, 0]
    conn = _db_connect(memory_mgr.db_path)
    scores: List[float] = list(recent)
    if conn:
        try:
            rows = conn.execute(
                "SELECT intrinsic_reward FROM novelty_archive ORDER BY id DESC LIMIT 200"
            ).fetchall()
            scores.extend(float(r[0]) for r in rows)
            conn.close()
        except Exception:
            pass
    for s in scores:
        b = min(4, int(max(0.0, min(0.999, s)) * 5))
        hist[b] += 1
    lines.append("\nintrinsic_reward 히스토그램 (5구간):")
    labels = ["0.0-0.2", "0.2-0.4", "0.4-0.6", "0.6-0.8", "0.8-1.0"]
    for lab, cnt in zip(labels, hist):
        lines.append(f"  {lab}: {cnt}")
    return "\n".join(lines)
