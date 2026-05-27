"""hwido_linguistic_embodiment.py — v42 언어 체화 엔진.

PDF·JSON·대화에서 자연 한국어 패턴을 추출·저장·재사용.
"""
from __future__ import annotations

import logging
import os
import random
import re
import sqlite3
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoEmbodiment")

_SENTENCE_PATTERNS = {
    "empathy_opener": [
        r"^마스터,?\s+그\s*[\w]{1,5}\s*하시겠어요",
        r"^정말\s+[\w]{1,5}\s*[죠네군]요",
        r"^그\s*마음\s+[\w]{1,3}",
    ],
    "thoughtful_pause": [
        r"음,?\s+",
        r"잠깐\s+생각보면",
        r"가만히\s+보니",
    ],
    "natural_connector": [
        r"그래서요?,?",
        r"그러니까요?,?",
        r"보면\s+",
        r"이런\s+거\s*같아요",
    ],
    "soft_assertion": [
        r"것\s*같아요",
        r"인\s*것\s*같죠",
        r"는데요?",
    ],
}

_TONE_MARKERS = {
    "warm": ["~요", "~죠", "그래요", "맞아요", "정말", "참"],
    "thoughtful": ["음", "흠", "생각보면", "생각보면", "곰곰이", "잠시"],
    "curious": ["어떨까요", "그럴까요", "신기하네", "궁금"],
    "comforting": ["괜찮아요", "곁에", "함께", "들었어요", "느껴져요"],
    "playful": ["ㅎㅎ", "재미있", "신나", "흥미롭"],
}

_PROGRAM_PHRASES = (
    "단편을 모아",
    "모아 말씀드릴게요",
    "제 안에서 모아본",
    "제가 학습한 자료에서 핵심을 보면",
)


def embodiment_enabled() -> bool:
    return os.getenv("HWIDO_LINGUISTIC_EMBODIMENT", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def ensure_embodiment_schema(db_path: str) -> bool:
    """스키마 보장. DB 잠금 시 짧게 재시도."""
    for attempt in range(4):
        try:
            conn = sqlite3.connect(db_path, timeout=8)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS linguistic_patterns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pattern_type TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tone TEXT DEFAULT 'neutral',
                    source TEXT DEFAULT '',
                    frequency INTEGER DEFAULT 1,
                    last_used REAL DEFAULT 0,
                    ts REAL NOT NULL
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_lp_type "
                "ON linguistic_patterns(pattern_type)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_lp_tone "
                "ON linguistic_patterns(tone)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_lp_freq "
                "ON linguistic_patterns(frequency DESC)"
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS sentence_templates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    template TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    tone TEXT DEFAULT 'neutral',
                    usage_count INTEGER DEFAULT 0,
                    ts REAL NOT NULL
                )"""
            )
            conn.commit()
            conn.close()
            return True
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < 4:
                time.sleep(0.4 * (attempt + 1))
                continue
            logger.debug("[Embodiment] schema: %s", e)
            return False
        except Exception as e:
            logger.debug("[Embodiment] schema: %s", e)
            return False
    return False


@dataclass
class LinguisticPattern:
    pattern_type: str
    content: str
    tone: str = "neutral"
    source: str = ""
    frequency: int = 1


class LinguisticEmbodimentEngine:
    """학습 자료에서 자연스러운 한국어 패턴을 추출·체화."""

    def __init__(self, memory_mgr: Any) -> None:
        self.memory = memory_mgr
        self.db_path = memory_mgr.db_path
        ensure_embodiment_schema(self.db_path)

    def extract_patterns_from_text(
        self, text: str, source: str = "unknown"
    ) -> List[LinguisticPattern]:
        patterns: List[LinguisticPattern] = []
        if not text or len(text.strip()) < 8:
            return patterns

        sentences = re.findall(r"[^.!?。\n]*[가-힣][^.!?。\n]*[.!?。]", text)
        for s in sentences:
            s = s.strip()
            if len(s) < 8 or len(s) > 200:
                continue
            if any(p in s for p in _PROGRAM_PHRASES):
                continue
            tone = self._detect_tone(s)

            if re.match(r"^(마스터|정말|음|그|이런|어쩌면)", s):
                patterns.append(LinguisticPattern("opener", s[:80], tone, source))
            elif re.search(r"(같아요|네요|죠|어요)\s*$", s):
                patterns.append(LinguisticPattern("closer", s[:80], tone, source))

            for matcher_list in _SENTENCE_PATTERNS.values():
                for pattern_re in matcher_list:
                    if re.search(pattern_re, s):
                        patterns.append(
                            LinguisticPattern("connector", s[:60], tone, source)
                        )
                        break

            if re.search(r"(속담|관용|격언|마치|듯이)", s) and len(s) < 100:
                patterns.append(LinguisticPattern("idiom", s[:80], tone, source))

        return patterns[:20]

    def _detect_tone(self, sentence: str) -> str:
        scores: Dict[str, int] = {}
        for tone, markers in _TONE_MARKERS.items():
            score = sum(1 for m in markers if m in sentence)
            if score > 0:
                scores[tone] = score
        if not scores:
            return "neutral"
        return max(scores, key=scores.get)

    def store_patterns(self, patterns: List[LinguisticPattern]) -> int:
        if not patterns:
            return 0
        stored = 0
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            for p in patterns:
                norm = re.sub(r"\s+", " ", p.content.strip())[:200]
                row = conn.execute(
                    "SELECT id FROM linguistic_patterns "
                    "WHERE pattern_type=? AND content=? LIMIT 1",
                    (p.pattern_type, norm),
                ).fetchone()
                if row:
                    conn.execute(
                        "UPDATE linguistic_patterns "
                        "SET frequency=frequency+1, last_used=? WHERE id=?",
                        (time.time(), row[0]),
                    )
                else:
                    conn.execute(
                        """INSERT INTO linguistic_patterns
                           (pattern_type, content, tone, source, frequency, last_used, ts)
                           VALUES (?,?,?,?,1,?,?)""",
                        (
                            p.pattern_type,
                            norm,
                            p.tone,
                            (p.source or "")[:80],
                            time.time(),
                            time.time(),
                        ),
                    )
                    stored += 1
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug("[Embodiment] store: %s", e)
        return stored

    def get_natural_opener(self, tone: str = "neutral") -> str:
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            rows = conn.execute(
                """SELECT content FROM linguistic_patterns
                   WHERE pattern_type='opener'
                     AND (tone=? OR tone='neutral')
                   ORDER BY frequency DESC LIMIT 8""",
                (tone,),
            ).fetchall()
            conn.close()
            if rows:
                pick = random.choice([r[0] for r in rows])
                if pick and pick.strip() != "마스터,":
                    return pick.strip()
        except Exception:
            pass
        return ""

    def get_natural_connector(self, tone: str = "neutral") -> str:
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            rows = conn.execute(
                """SELECT content FROM linguistic_patterns
                   WHERE pattern_type='connector'
                   ORDER BY RANDOM() LIMIT 5""",
            ).fetchall()
            conn.close()
            if rows:
                return random.choice([r[0] for r in rows]).strip()
        except Exception:
            pass
        return ""

    def get_idioms_for_context(self, keywords: List[str], limit: int = 3) -> List[str]:
        if not keywords:
            return []
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            like_clauses = " OR ".join(["content LIKE ?"] * len(keywords))
            params = [f"%{k}%" for k in keywords[:5]]
            params.append(limit)
            rows = conn.execute(
                f"""SELECT content FROM linguistic_patterns
                    WHERE pattern_type='idiom' AND ({like_clauses})
                    ORDER BY frequency DESC LIMIT ?""",
                params,
            ).fetchall()
            conn.close()
            return [r[0] for r in rows]
        except Exception:
            return []

    def build_opening_line(
        self, trace: Any, anchor: str, fallback: str, tone: str = "thoughtful"
    ) -> str:
        """Cognitive synthesizer용 — 프로그램 티 최소화한 첫 문장."""
        if not embodiment_enabled():
            return fallback
        opener = self.get_natural_opener(tone=tone)
        if opener and len(opener) >= 10:
            if anchor and anchor not in opener:
                return f"{opener} ({anchor}에 대해 이어 말씀드릴게요.)"
            return opener
        return fallback

    def harvest_from_dialogue(self, user_text: str, response: str) -> int:
        if not embodiment_enabled():
            return 0
        blob = f"{user_text}\n{response}"
        patterns = self.extract_patterns_from_text(response, "self_dialogue")
        patterns.extend(
            self.extract_patterns_from_text(blob[:1200], "dialogue_ctx")
        )
        return self.store_patterns(patterns)

    def harvest_from_corpus_batch(self, max_items: int = 50) -> Dict[str, int]:
        if not embodiment_enabled():
            return {"skipped": 1}
        stats = {"sources": 0, "patterns_new": 0, "patterns_total": 0}
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(
                """SELECT content, source FROM quantum_vector_docs
                   WHERE source LIKE 'language_skill|%'
                      OR source LIKE 'translation|%'
                      OR source LIKE 'local_pdf|%'
                   ORDER BY id DESC LIMIT ?""",
                (max_items,),
            ).fetchall()
            conn.close()

            for content, src in rows:
                if not content:
                    continue
                patterns = self.extract_patterns_from_text(
                    content, (src or "")[:40]
                )
                stats["patterns_total"] += len(patterns)
                stats["sources"] += 1
                stats["patterns_new"] += self.store_patterns(patterns)
        except Exception as e:
            logger.debug("[Embodiment] harvest: %s", e)
        return stats

    def get_corpus_stats(self) -> Dict[str, int]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            stats = {}
            for ptype in ("opener", "closer", "connector", "idiom"):
                row = conn.execute(
                    "SELECT COUNT(*) FROM linguistic_patterns WHERE pattern_type=?",
                    (ptype,),
                ).fetchone()
                stats[ptype] = int(row[0]) if row else 0
            conn.close()
            return stats
        except Exception:
            return {}


def autonomous_embodiment_tick(memory_mgr: Any, cycle: int = 0) -> Optional[str]:
    if not embodiment_enabled():
        return None
    try:
        every = max(
            1,
            int(os.getenv("HWIDO_EMBODIMENT_HARVEST_INTERVAL", "3") or 3),
        )
        if cycle > 0 and cycle % every != 0:
            return None
        engine = LinguisticEmbodimentEngine(memory_mgr)
        stats = engine.harvest_from_corpus_batch(max_items=30)
        if stats.get("patterns_new", 0) > 0:
            cs = engine.get_corpus_stats()
            total = sum(cs.values())
            return (
                f"언어 패턴 +{stats['patterns_new']} "
                f"(보유 opener {cs.get('opener', 0)} / 총 {total})"
            )
    except Exception as e:
        logger.debug("[Embodiment] tick: %s", e)
    return None
