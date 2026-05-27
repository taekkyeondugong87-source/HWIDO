"""hwido_korean_synthesizer.py — v33 한국어 합성 (LLM 없이 axiom·통합노트 융합)."""
from __future__ import annotations

import logging
import re
import sqlite3
from typing import Any, List, Optional

logger = logging.getLogger("HwidoKoreanSynth")

_HANGUL_RE = re.compile(r"[가-힣]{4,}")


def synthesize_korean_from_memory(
    memory_manager: Any, topic_hint: str = "", max_sents: int = 4
) -> str:
    """
    axiom_table·integration_notes에서 한국어 문장을 모아 짧은 학습 요약 생성.
    번역 LLM 실패 시 폴백.
    """
    blobs: List[str] = []
    try:
        conn = sqlite3.connect(memory_manager.db_path, timeout=8)
        if topic_hint:
            like = f"%{topic_hint[:40]}%"
            rows = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source LIKE 'translation|%' AND content LIKE ?
                   ORDER BY id DESC LIMIT 6""",
                (like,),
            ).fetchall()
            for (c,) in rows:
                if c:
                    blobs.append(c[:400])
        rows = conn.execute(
            "SELECT note FROM integration_notes ORDER BY id DESC LIMIT 12"
        ).fetchall()
        for (n,) in rows:
            if n and _HANGUL_RE.search(n):
                blobs.append(n[:300])
        if topic_hint:
            like = f"%{topic_hint[:40]}%"
            ls_rows = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source LIKE 'language_skill|%' AND content LIKE ?
                   ORDER BY id DESC LIMIT 4""",
                (like,),
            ).fetchall()
        else:
            ls_rows = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source LIKE 'language_skill|%'
                     AND length(content) > 50
                   ORDER BY id DESC LIMIT 4"""
            ).fetchall()
        for (c,) in ls_rows:
            if c:
                blobs.append(c[:350])
        conn.close()
    except Exception as e:
        logger.debug("[KoreanSynth] recall: %s", e)
        return ""

    sents: List[str] = []
    for b in blobs:
        for m in _HANGUL_RE.findall(b):
            if len(m) >= 6 and m not in sents:
                sents.append(m[:120])
            if len(sents) >= max_sents:
                break
        if len(sents) >= max_sents:
            break
    if not sents:
        return ""
    head = "마스터, 제가 모은 한국어 학습 단편을 이어 말씀드리면"
    body = " ".join(sents[:max_sents])
    return f"{head} — {body}"[:900]
