"""hwido_translation_engine.py — v32.14+ 다언어 학습 → 한국어 자기화.

영어·기타 외국어로 수집된 PDF·OA·RSS·자율학습 행은 **원문 그대로 VDB에 유지**하고,
추가로 translation|{id} 한국어 블록을 쌓는다.
「한국어 자료만 학습」이 아니라 「다 언어 학습 + 한국어화 습득」이다.
"""
from __future__ import annotations

import logging
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoTranslation")

_KOREAN_OFFICIAL_TERMS = {
    "artificial intelligence": "인공지능",
    "machine learning": "기계학습",
    "deep learning": "심층학습",
    "neural network": "신경망",
    "consciousness": "의식",
    "free energy": "자유에너지",
    "active inference": "능동추론",
    "habit": "습관",
    "deep work": "딥워크",
    "sleep": "수면",
    "growth mindset": "성장 마인드셋",
    "attachment": "애착",
    "empathy": "공감",
    "theory of mind": "마음이론",
    "self-compassion": "자기연민",
    "mindfulness": "마음챙김",
    "flow": "몰입",
    "resilience": "회복탄력성",
    "circadian": "일주기",
    "rem sleep": "렘수면",
    "communication": "의사소통",
    "learning": "학습",
    "psychology": "심리학",
    "neuroscience": "신경과학",
    "quantum": "양자",
    "economics": "경제학",
    "society": "사회",
}

# 번역 대상에서 제외 (이미 한국어 대화·메타·중복 자기화)
_SKIP_SOURCE_SQL = """
  q.source NOT LIKE 'translation|%'
  AND q.source NOT LIKE '%_dialogue'
  AND q.source NOT LIKE 'synapse%'
  AND q.source != 'local_corpus|library_index'
"""


def _translation_enabled() -> bool:
    return (os.getenv("HWIDO_TRANSLATION_ENGINE", "1") or "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _translation_auto_enabled() -> bool:
    return (os.getenv("HWIDO_TRANSLATION_AUTO", "1") or "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _translation_batch_size() -> int:
    try:
        n = int(os.getenv("HWIDO_TRANSLATION_BATCH_SIZE", "8") or 8)
    except ValueError:
        n = 8
    return max(1, min(100, n))


def push_translation_priority(memory_manager: Any, row_id: int) -> None:
    """novelty 등으로 번역 우선 큐에 ID 추가."""
    if (os.getenv("HWIDO_TRANSLATION_PRIORITY_NOVELTY", "1") or "1").strip().lower() not in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return
    try:
        raw = memory_manager.get_system_kv("translation_priority_ids", "") or ""
        ids = [x.strip() for x in raw.split(",") if x.strip()]
        sid = str(int(row_id))
        if sid in ids:
            ids.remove(sid)
        ids.insert(0, sid)
        memory_manager.set_system_kv(
            "translation_priority_ids", ",".join(ids[:80])
        )
    except Exception as e:
        logger.debug("[Translation] priority push: %s", e)


def build_korean_translation_status(memory_manager: Any) -> str:
    """!한국어상태 — translation|* 누적·대기·비율."""
    try:
        conn = sqlite3.connect(memory_manager.db_path, timeout=10)
        total = int(
            conn.execute("SELECT COUNT(*) FROM quantum_vector_docs").fetchone()[0]
        )
        tr = int(
            conn.execute(
                "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'translation|%'"
            ).fetchone()[0]
        )
        pending = len(
            TranslationEngine(memory_manager).find_pending_english_chunks(500)
        )
        conn.close()
    except Exception as e:
        return f"한국어 상태 조회 실패: {e}"
    pct = (100.0 * tr / total) if total else 0.0
    return (
        f"🇰🇷 [한국어 자기화 v33]\n"
        f"· translation|* {tr}건 / VDB 전체 {total}건 ({pct:.1f}%)\n"
        f"· 번역 대기(영문) ~{pending}건\n"
        f"· 목표: translation ≥100건 (24h 자율)\n"
        f"· 가속: !한국어가속 또는 HWIDO_TRANSLATION_BATCH_SIZE=8"
    )


def _english_ratio(text: str) -> float:
    if not text:
        return 0.0
    total = len(text)
    english = sum(1 for c in text if c.isascii() and c.isalpha())
    return english / max(1, total)


def _min_english_ratio() -> float:
    try:
        return float(os.getenv("HWIDO_TRANSLATION_MIN_ENGLISH_RATIO", "0.42") or 0.42)
    except ValueError:
        return 0.42


class TranslationEngine:
    """영문 학습 행 → 한국어 자기화."""

    def __init__(self, memory_manager: Any, brain_router: Any = None) -> None:
        self.memory = memory_manager
        self.brain_router = brain_router
        self.db_path = memory_manager.db_path

    def find_pending_english_chunks(self, limit: int = 20) -> List[Tuple[int, str, str]]:
        """번역 대기 영문 학습 행 (PDF·OA·RSS·기타 VDB)."""
        out: List[Tuple[int, str, str]] = []
        min_en = _min_english_ratio()
        priority_ids: List[int] = []
        try:
            raw = self.memory.get_system_kv("translation_priority_ids", "") or ""
            priority_ids = [int(x) for x in raw.split(",") if x.strip().isdigit()]
        except Exception:
            priority_ids = []
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            for pid in priority_ids[:limit]:
                row = conn.execute(
                    f"""SELECT q.id, q.content, q.source FROM quantum_vector_docs q
                        WHERE q.id=? AND length(q.content)>80
                          AND {_SKIP_SOURCE_SQL}
                          AND NOT EXISTS (
                            SELECT 1 FROM quantum_vector_docs t
                            WHERE t.source='translation|' || q.id
                          )""",
                    (pid,),
                ).fetchone()
                if not row:
                    continue
                rid, content, src = int(row[0]), row[1] or "", row[2] or ""
                if _english_ratio(content) >= min_en:
                    out.append((rid, content, src))
            cur = conn.execute(
                f"""SELECT q.id, q.content, q.source FROM quantum_vector_docs q
                   WHERE length(q.content) > 80
                     AND {_SKIP_SOURCE_SQL}
                     AND NOT EXISTS (
                       SELECT 1 FROM quantum_vector_docs t
                       WHERE t.source = 'translation|' || q.id
                     )
                   ORDER BY
                     CASE WHEN q.source LIKE 'oa+arxiv%' THEN 0
                          WHEN q.source LIKE 'local_pdf|%' THEN 1
                          WHEN q.source LIKE 'rss%' THEN 2
                          WHEN q.source LIKE 'news%' THEN 3
                          ELSE 4 END,
                     q.id DESC
                   LIMIT ?""",
                (limit * 4,),
            )
            for rid, content, src in cur.fetchall():
                text = content or ""
                if _english_ratio(text) < min_en:
                    continue
                try:
                    from hwido_response_policy import is_korean_dominant

                    if is_korean_dominant(text):
                        continue
                except ImportError:
                    pass
                out.append((int(rid), text, src or ""))
                if len(out) >= limit:
                    break
            conn.close()
        except Exception as e:
            logger.debug("[Translation] find pending: %s", e)
        return out

    def translate_with_glossary(self, english_text: str) -> str:
        text_low = (english_text or "").lower()
        found_terms: List[Tuple[str, str]] = []
        for en, ko in _KOREAN_OFFICIAL_TERMS.items():
            if en in text_low:
                found_terms.append((en, ko))
        if not found_terms:
            return ""
        bullets = "\n".join(f"  · {en} = {ko}" for en, ko in found_terms[:10])
        return (
            f"[학습 자료 한국어 해석 — 표준 용어 매핑]\n{bullets}\n"
            f"위 개념을 한국어 사고·설명의 기준으로 삼는다."
        )

    async def translate_with_llm(self, english_text: str, source: str = "") -> str:
        if not self.brain_router:
            return ""
        try:
            src_hint = f" (출처: {source[:40]})" if source else ""
            prompt = (
                "당신은 한국인 마스터를 위한 학습 비서다. "
                "다음 영문 학습 텍스트를 **한국어로만** 4~6문장으로 재서술하시오. "
                "국립국어원 표준 용어를 쓰고, 한국인이 읽기 쉬운 어순으로 사고한 것처럼 쓸 것. "
                "영문 문장을 그대로 남기지 말 것. 수치·고유명사만 필요 시 영문 병기.\n"
                f"{src_hint}\n\n"
                f"[영문 학습 원문]\n{(english_text or '')[:1500]}\n\n[한국어 학습 요약]"
            )
            engine = "Gemini"
            if getattr(self.brain_router, "gemini_api_key", None):
                engine = "Gemini"
            elif getattr(self.brain_router, "groq_api_key", None):
                engine = "Groq"
            elif getattr(self.brain_router, "openrouter_api_key", None):
                engine = "OpenRouter"
            result = await self.brain_router._retry_with_same_engine(
                engine, prompt, "", ""
            )
            text = (result or "").strip()
            try:
                from hwido_response_policy import is_korean_dominant

                if text and not is_korean_dominant(text):
                    return ""
            except ImportError:
                pass
            return text
        except Exception as e:
            logger.debug("[Translation] LLM 번역 실패: %s", e)
            return ""

    def imprint_korean_axiom(
        self, original_id: int, original_source: str, korean_text: str
    ) -> bool:
        if len((korean_text or "").strip()) < 30:
            return False
        try:
            blob = (
                f"[한국어 학습 자기화]\n"
                f"원본 ID: {original_id} · 출처: {(original_source or '')[:72]}\n\n"
                f"{korean_text[:1500]}"
            )
            self.memory.add_vector_memory(
                blob,
                source=f"translation|{original_id}",
                domain="korean_imprint",
            )
            return True
        except Exception as e:
            logger.debug("[Translation] 자기화 실패: %s", e)
            return False

    async def process_batch(self, max_items: int = 10) -> Dict[str, int]:
        stats: Dict[str, int] = {
            "found": 0,
            "translated_llm": 0,
            "translated_glossary": 0,
            "imprinted": 0,
            "skipped_korean": 0,
        }
        if not _translation_enabled():
            return stats
        pending = self.find_pending_english_chunks(limit=max_items)
        stats["found"] = len(pending)

        for rid, content, src in pending:
            korean = ""
            if self.brain_router and (
                getattr(self.brain_router, "gemini_api_key", None)
                or getattr(self.brain_router, "groq_api_key", None)
                or getattr(self.brain_router, "openrouter_api_key", None)
            ):
                try:
                    korean = await self.translate_with_llm(content, src)
                    if korean and len(korean) > 50:
                        stats["translated_llm"] += 1
                except Exception:
                    pass

            if not korean or len(korean) < 50:
                glossary = self.translate_with_glossary(content)
                if glossary:
                    korean = glossary
                    stats["translated_glossary"] += 1

            if not korean or len(korean) < 50:
                try:
                    from hwido_korean_synthesizer import synthesize_korean_from_memory

                    hint = (src or "")[:30]
                    synth = synthesize_korean_from_memory(self.memory, hint, max_sents=3)
                    if synth and len(synth) > 50:
                        korean = synth
                        stats["translated_glossary"] += 1
                except Exception:
                    pass

            if korean and self.imprint_korean_axiom(rid, src, korean):
                stats["imprinted"] += 1

        if stats["imprinted"]:
            logger.info(
                "[Translation] 전체 학습 코퍼스 한국어 자기화 +%d (LLM=%d 사전=%d)",
                stats["imprinted"],
                stats["translated_llm"],
                stats["translated_glossary"],
            )
        return stats

    async def process_bulk(self, max_items: int = 100) -> Dict[str, int]:
        """!한국어가속 — 대량 배치."""
        return await self.process_batch(max_items=max(1, min(100, max_items)))
