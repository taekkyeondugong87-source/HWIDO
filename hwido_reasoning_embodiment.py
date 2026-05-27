"""hwido_reasoning_embodiment.py — v43 추론 체화 엔진."""
from __future__ import annotations

import logging
import os
import random
import re
import sqlite3
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoReasoningEmbody")

_REASONING_PATTERNS = {
    "premise": [
        r"먼저|우선|첫째로|전제는|가정보면|만약\s+",
        r"가정\s*:|given\s+that|suppose\s+",
    ],
    "evidence": [
        r"왜냐하면|그\s*이유는|근거는|증거로는",
        r"예를\s*들어|구체적으로|실제로",
        r"because|since|the\s+reason\s+is",
    ],
    "conclusion": [
        r"따라서|그러므로|결론적으로|결과적으로|이로써",
        r"so|therefore|thus|hence|consequently",
    ],
    "counter": [
        r"반면|하지만|그러나|다만|그럼에도",
        r"however|nevertheless|on\s+the\s+other\s+hand",
    ],
    "causal": [
        r"\S+\s*때문에\s*\S+",
        r"\S+\s*로\s*인해\s*\S+",
        r"\S+\s*가\s*\S+\s*를\s*초래",
    ],
    "hypothesis": [
        r"\S+\s*라면\s*\S+\s*할\s*것",
        r"if\s+\S+\s+then\s+\S+",
        r"가설:|hypothesis:",
    ],
    "comparison": [
        r"\S+\s*보다\s*\S+\s*이\s*더",
        r"compared\s+to|in\s+contrast",
    ],
}

_DEPTH_MARKERS = {
    "shallow": ["간단히", "요약하면", "한마디로"],
    "medium": ["살보면", "분석하면", "고려하면"],
    "deep": ["근본적으로", "본질적으로", "심층적으로", "다층적으로", "구조적으로"],
}


def reasoning_embodiment_enabled() -> bool:
    return os.getenv("HWIDO_REASONING_EMBODIMENT", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def ensure_reasoning_schema(db_path: str) -> bool:
    for attempt in range(4):
        try:
            conn = sqlite3.connect(db_path, timeout=8)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS reasoning_patterns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pattern_type TEXT NOT NULL,
                    content TEXT NOT NULL,
                    depth TEXT DEFAULT 'medium',
                    domain TEXT DEFAULT '',
                    source TEXT DEFAULT '',
                    frequency INTEGER DEFAULT 1,
                    quality_score REAL DEFAULT 0.5,
                    last_used REAL DEFAULT 0,
                    ts REAL NOT NULL
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rp_type "
                "ON reasoning_patterns(pattern_type)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rp_depth "
                "ON reasoning_patterns(depth)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rp_freq "
                "ON reasoning_patterns(frequency DESC)"
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS cot_traces (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question TEXT NOT NULL,
                    step_premise TEXT,
                    step_evidence TEXT,
                    step_reasoning TEXT,
                    step_conclusion TEXT,
                    domain TEXT DEFAULT 'general',
                    quality REAL DEFAULT 0.5,
                    ts REAL NOT NULL
                )"""
            )
            conn.commit()
            conn.close()
            return True
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < 3:
                time.sleep(0.4 * (attempt + 1))
                continue
            logger.debug("[ReasoningEmbody] schema: %s", e)
            return False
        except Exception as e:
            logger.debug("[ReasoningEmbody] schema: %s", e)
            return False
    return False


@dataclass
class ReasoningPattern:
    pattern_type: str
    content: str
    depth: str = "medium"
    domain: str = "general"
    source: str = ""
    quality_score: float = 0.5


class ReasoningEmbodimentEngine:
    def __init__(self, memory_mgr: Any) -> None:
        self.memory = memory_mgr
        self.db_path = memory_mgr.db_path
        ensure_reasoning_schema(self.db_path)

    def extract_reasoning_patterns(
        self, text: str, source: str = "unknown"
    ) -> List[ReasoningPattern]:
        patterns: List[ReasoningPattern] = []
        if not text or len(text.strip()) < 15:
            return patterns

        sentences = re.findall(
            r"[^.!?。\n]*[가-힣a-zA-Z][^.!?。\n]*[.!?。]", text
        )
        for s in sentences:
            s = s.strip()
            if len(s) < 12 or len(s) > 300:
                continue
            depth = self._detect_depth(s)

            for pattern_type, regex_list in _REASONING_PATTERNS.items():
                for pat in regex_list:
                    if re.search(pat, s, re.IGNORECASE):
                        quality = self._score_quality(s, pattern_type)
                        if quality >= 0.4:
                            patterns.append(
                                ReasoningPattern(
                                    pattern_type=pattern_type,
                                    content=s[:200],
                                    depth=depth,
                                    source=source,
                                    quality_score=quality,
                                )
                            )
                        break

        return patterns[:30]

    def _detect_depth(self, sentence: str) -> str:
        for depth, markers in _DEPTH_MARKERS.items():
            if any(m in sentence for m in markers):
                return depth
        if len(sentence) > 120:
            return "deep"
        if len(sentence) > 60:
            return "medium"
        return "shallow"

    def _score_quality(self, text: str, pattern_type: str) -> float:
        score = 0.5
        if 30 <= len(text) <= 200:
            score += 0.1
        han = sum(1 for c in text if "\uac00" <= c <= "\ud7a3")
        if han / max(len(text), 1) > 0.3:
            score += 0.15
        keyword_count = sum(
            1
            for p in _REASONING_PATTERNS.get(pattern_type, [])
            if re.search(p, text, re.IGNORECASE)
        )
        score += min(0.2, keyword_count * 0.1)
        if any(
            noise in text
            for noise in ("HTTP", "arXiv", "tone:", "[로컬 PDF:")
        ):
            score -= 0.4
        return max(0.0, min(1.0, score))

    def store_patterns(self, patterns: List[ReasoningPattern]) -> int:
        if not patterns:
            return 0
        stored = 0
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            for p in patterns:
                norm = re.sub(r"\s+", " ", p.content.strip())[:300]
                row = conn.execute(
                    "SELECT id FROM reasoning_patterns "
                    "WHERE pattern_type=? AND content=? LIMIT 1",
                    (p.pattern_type, norm),
                ).fetchone()
                if row:
                    conn.execute(
                        "UPDATE reasoning_patterns "
                        "SET frequency=frequency+1, last_used=? WHERE id=?",
                        (time.time(), row[0]),
                    )
                else:
                    conn.execute(
                        """INSERT INTO reasoning_patterns
                           (pattern_type, content, depth, domain, source,
                            frequency, quality_score, last_used, ts)
                           VALUES (?,?,?,?,?,1,?,?,?)""",
                        (
                            p.pattern_type,
                            norm,
                            p.depth,
                            p.domain,
                            (p.source or "")[:80],
                            p.quality_score,
                            time.time(),
                            time.time(),
                        ),
                    )
                    stored += 1
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug("[ReasoningEmbody] store: %s", e)
        return stored

    def build_cot_skeleton(
        self, question: str, depth: str = "medium"
    ) -> Dict[str, str]:
        skeleton = {
            "premise": "",
            "evidence": "",
            "reasoning": "",
            "conclusion": "",
        }
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            for ptype in ("premise", "evidence", "conclusion"):
                row = conn.execute(
                    """SELECT content FROM reasoning_patterns
                       WHERE pattern_type=? AND (depth=? OR depth='medium')
                       ORDER BY quality_score DESC, frequency DESC, RANDOM()
                       LIMIT 1""",
                    (ptype, depth),
                ).fetchone()
                if row:
                    skeleton[ptype] = row[0]
            conn.close()
        except Exception:
            pass
        return skeleton

    def is_reasoning_question(self, text: str) -> Tuple[bool, str]:
        t = (text or "").lower()
        if not t.strip():
            return False, "shallow"

        reasoning_triggers = (
            "왜",
            "어떻게",
            "분석",
            "이유",
            "원인",
            "결과",
            "비교",
            "차이",
            "장단점",
            "근거",
            "증명",
            "추론",
            "왜냐하면",
            "어째서",
            "근본적",
            "본질",
        )
        depth_triggers_deep = (
            "근본",
            "본질",
            "심층",
            "구조적",
            "다층",
            "철학적",
            "메타",
            "원리",
            "법칙",
        )

        has_reasoning = any(k in t for k in reasoning_triggers)
        is_deep = any(k in t for k in depth_triggers_deep) or len(t) > 50

        if not has_reasoning:
            return False, "shallow"
        return True, ("deep" if is_deep else "medium")

    def harvest_from_dialogue(self, user_text: str, response: str) -> int:
        if not reasoning_embodiment_enabled():
            return 0
        patterns = self.extract_reasoning_patterns(response, "self_dialogue")
        return self.store_patterns(patterns)

    def harvest_from_corpus_batch(self, max_items: int = 50) -> Dict[str, int]:
        if not reasoning_embodiment_enabled():
            return {"skipped": 1}
        stats = {"sources": 0, "patterns_new": 0, "patterns_total": 0}
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(
                """SELECT content, source FROM quantum_vector_docs
                   WHERE source LIKE 'local_pdf|%'
                      OR source LIKE 'translation|%'
                      OR source LIKE 'language_skill|%'
                      OR source LIKE 'oa+arxiv%'
                   ORDER BY id DESC LIMIT ?""",
                (max_items,),
            ).fetchall()
            conn.close()

            for content, src in rows:
                if not content:
                    continue
                patterns = self.extract_reasoning_patterns(
                    content, (src or "")[:40]
                )
                stats["patterns_total"] += len(patterns)
                stats["sources"] += 1
                stats["patterns_new"] += self.store_patterns(patterns)
        except Exception as e:
            logger.debug("[ReasoningEmbody] harvest: %s", e)
        return stats

    def get_corpus_stats(self) -> Dict[str, int]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            stats = {}
            for ptype in (
                "premise",
                "evidence",
                "conclusion",
                "counter",
                "causal",
                "hypothesis",
            ):
                row = conn.execute(
                    "SELECT COUNT(*) FROM reasoning_patterns WHERE pattern_type=?",
                    (ptype,),
                ).fetchone()
                stats[ptype] = int(row[0]) if row else 0
            conn.close()
            return stats
        except Exception:
            return {}


def autonomous_reasoning_tick(
    memory_mgr: Any, cycle: int = 0
) -> Optional[str]:
    if not reasoning_embodiment_enabled():
        return None
    try:
        every = max(
            1,
            int(os.getenv("HWIDO_EMBODIMENT_HARVEST_INTERVAL", "3") or 3),
        )
        if cycle > 0 and cycle % every != 0:
            return None
        engine = ReasoningEmbodimentEngine(memory_mgr)
        stats = engine.harvest_from_corpus_batch(max_items=30)
        if stats.get("patterns_new", 0) > 0:
            return (
                f"추론 패턴 +{stats['patterns_new']} "
                f"(총 {stats.get('patterns_total', 0)})"
            )
    except Exception as e:
        logger.debug("[ReasoningEmbody] tick: %s", e)
    return None
