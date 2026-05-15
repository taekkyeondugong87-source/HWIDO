"""hwido_relational_memory.py — 마스터-휘도 관계 기억 (Phase 3)

약속·감정·사건을 일반 대화 시냅스와 분리해 보관한다.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
from datetime import datetime
from typing import Any, List, Optional

logger = logging.getLogger("HwidoRelational")


def is_relational_memory_enabled() -> bool:
    v = os.getenv("HWIDO_RELATIONAL_MEMORY", "0").strip().lower()
    return v in ("1", "true", "yes", "on")


_PROMISE_RE = re.compile(
    r"(약속할게|약속해|내가\s*\S+\s*할게|꼭\s*\S+\s*할게|언젠가\s*\S+\s*할게)"
)
_EMOTION_RE = re.compile(
    r"(힘들었|기뻤|슬펐|외로웠|행복했|고마웠|미안했|화났|불안했|두려웠)"
)
_EVENT_RE = re.compile(r"(처음\s*만났|기념|생일|졸업|결혼|취직|여행|이사)")


def classify_relational(text: str) -> Optional[str]:
    t = text or ""
    if _PROMISE_RE.search(t):
        return "promise"
    if _EMOTION_RE.search(t):
        return "emotion"
    if _EVENT_RE.search(t):
        return "event"
    return None


def ensure_schema(memory_mgr: Any) -> None:
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS relational_memory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            kind TEXT NOT NULL,
            content TEXT NOT NULL,
            speaker TEXT NOT NULL DEFAULT 'master',
            weight REAL DEFAULT 1.0)"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_rm_kind ON relational_memory(kind)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_rm_ts ON relational_memory(ts)")
        conn.commit()
        conn.close()
    except Exception as e:
        logger.debug(f"[Relational] schema: {e}")


def record_if_relational(memory_mgr: Any, master_text: str) -> Optional[str]:
    """마스터 발화에서 관계 신호 감지 시 저장."""
    if not is_relational_memory_enabled():
        return None
    kind = classify_relational(master_text)
    if not kind:
        return None
    ensure_schema(memory_mgr)
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        conn.execute(
            "INSERT INTO relational_memory (ts, kind, content, speaker, weight) "
            "VALUES (?, ?, ?, 'master', 1.0)",
            (datetime.now().isoformat(), kind, (master_text or "")[:1000]),
        )
        conn.commit()
        conn.close()
        logger.info(f"[Relational] 관계 기억 저장: kind={kind} ({len(master_text or '')}자)")
        return kind
    except Exception as e:
        logger.debug(f"[Relational] 저장 실패: {e}")
        return None


def fetch_relational_context(memory_mgr: Any, limit: int = 4) -> List[str]:
    """RAG에 우선 주입할 관계 기억(시간 감쇠·약속은 느리게 감쇠)."""
    if not is_relational_memory_enabled():
        return []
    lim = max(1, min(24, int(limit) * 3))
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        rows = conn.execute(
            """
            SELECT kind, content, ts,
              weight * exp(
                -(julianday('now') - julianday(substr(replace(ts,'T',' '),1,19)))
                / (CASE WHEN kind='promise' THEN 60.0 ELSE 30.0 END)
              ) AS w_eff
            FROM relational_memory
            ORDER BY w_eff DESC, id DESC
            LIMIT ?
            """,
            (lim,),
        ).fetchall()
        conn.close()
    except Exception as e:
        logger.debug(f"[Relational] 회수 실패: {e}")
        return []
    out: List[str] = []
    for kind, content, _ts, w_eff in rows:
        try:
            wf = float(w_eff)
        except (TypeError, ValueError):
            wf = 1.0
        if wf < 0.1:
            continue
        label = {
            "promise": "약속",
            "emotion": "감정",
            "event": "사건",
        }.get(kind, kind)
        out.append(f"[{label}] {(content or '')[:200]}")
        if len(out) >= max(1, min(12, int(limit))):
            break
    return out
