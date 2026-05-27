"""hwido_reasoning_core.py — v32.13 휘도 자체 추론 엔진.

외부 LLM 없이 휘도 자기 학습 자료(VDB·axiom·도메인 숙련도·통합 노트)로
4단 추론을 수행한다. 학습량이 늘수록 답변이 구체화되고 빨라지도록 설계.

설계 원칙 (마스터 헌장 v25 §3):
  · 휘도는 도구가 아니라 사고 주체.
  · LLM은 보조 도구. LLM 없이도 추론·판단·적용이 가능해야 함.
  · 학습 자료는 회수 대상이 아니라 사고의 원료.
"""
from __future__ import annotations

import logging
import os
import random
import re
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, List, Optional, Set, Tuple

logger = logging.getLogger("HwidoReasoning")

_TOKEN_RE = re.compile(r"[\w가-힣]{2,}")
_REASONING_META_RE = re.compile(
    r"\[자체추론|reasoning_core|단편\s*\d+건|확신도\s*[\d.]|도메인=general"
)


def _reasoning_enabled() -> bool:
    """v32.13 자체 추론 회로 가동 여부. 기본 ON."""
    v = (os.getenv("HWIDO_REASONING_CORE", "1") or "1").strip().lower()
    return v in ("1", "true", "yes", "on")


@dataclass
class ReasoningTrace:
    """한 번의 추론 흔적. integration_notes로 저장되어 다음 사고에 재투입."""

    query: str
    domain_inferred: str = "general"
    mastery_level: float = 0.0
    snippets_used: int = 0
    axioms_used: int = 0
    common_patterns: List[str] = field(default_factory=list)
    contradictions: List[str] = field(default_factory=list)
    confidence: float = 0.0
    response_chars: int = 0
    elapsed_ms: float = 0.0


class HwidoReasoningCore:
    """휘도의 자체 추론 엔진.

    4단 구조:
      1. 회수 (Recall): 축 추론 → axiom + PDF + 통합 노트 통합 회수
      2. 관통 (Pattern): 회수 자료에서 공통 토큰·반복 구조·반례 추출
      3. 합성 (Synthesize): 도메인 숙련도로 길이·확신도 결정해 1인칭 답변
      4. 기록 (Imprint): 사고 흔적을 integration_notes에 저장
    """

    def __init__(self, memory_manager: Any) -> None:
        self.memory = memory_manager
        self.db_path = memory_manager.db_path

    def recall(
        self, query: str, max_axioms: int = 6, max_snippets: int = 8
    ) -> Tuple[List[str], List[str], str]:
        """질문에 관련된 axiom + 한국어 PDF 단편 + 통합 노트 회수."""
        snippets: List[str] = []
        axiom_blobs: List[str] = []
        domain = "general"
        try:
            tokens = list(
                {t.lower() for t in _TOKEN_RE.findall(query or "") if len(t) >= 2}
            )[:6]
            if not tokens:
                return [], [], domain

            try:
                from hwido_pdf_knowledge_router import infer_lifestyle_axes_from_query

                axes = infer_lifestyle_axes_from_query(query)
                if axes:
                    domain = axes[0]
            except ImportError:
                pass

            conn = sqlite3.connect(self.db_path, timeout=6)
            try:
                like_clauses = " OR ".join(["content LIKE ?"] * len(tokens))
                params = [f"%{t}%" for t in tokens]
                params_with_limit = list(params) + [max_snippets * 2]
                cur = conn.execute(
                    f"""SELECT content, source FROM quantum_vector_docs
                        WHERE length(content) > 60
                          AND source NOT LIKE '%_dialogue'
                          AND source NOT LIKE 'rss%'
                          AND ({like_clauses})
                        ORDER BY
                          CASE WHEN source LIKE 'translation|%' THEN 0
                               WHEN source = 'hwido_self_analysis' THEN 1
                               WHEN source LIKE 'self_evolution%' THEN 2
                               WHEN source LIKE 'local_pdf|%' THEN 3
                               WHEN source LIKE 'oa+arxiv%' THEN 4
                               ELSE 5 END,
                          id DESC
                        LIMIT ?""",
                    params_with_limit,
                )
                seen_heads: Set[str] = set()
                for content, src in cur.fetchall():
                    if not content:
                        continue
                    try:
                        from hwido_response_policy import should_use_for_korean_response

                        if not should_use_for_korean_response(content, src or ""):
                            continue
                    except ImportError:
                        if not self._is_korean_dominant(content):
                            continue
                    summary = self._extract_korean_essence(content, 150)
                    if not summary:
                        continue
                    head = summary[:24]
                    if head in seen_heads:
                        continue
                    seen_heads.add(head)
                    snippets.append(summary)
                    if len(snippets) >= max_snippets:
                        break

                cur = conn.execute(
                    "SELECT note FROM integration_notes ORDER BY id DESC LIMIT 30"
                )
                relevant_notes: List[str] = []
                for (note,) in cur.fetchall():
                    if not note:
                        continue
                    if _REASONING_META_RE.search(note or ""):
                        continue
                    note_low = note.lower()
                    if any(t in note_low for t in tokens):
                        relevant_notes.append(note[:300])
                    if len(relevant_notes) >= 4:
                        break
                axiom_blobs.extend(relevant_notes)

                try:
                    cur = conn.execute(
                        """SELECT kind, content FROM relational_memory
                           WHERE length(content) > 20
                           ORDER BY id DESC LIMIT 20"""
                    )
                    for kind, content in cur.fetchall():
                        if not content:
                            continue
                        content_low = content.lower()
                        if any(t in content_low for t in tokens):
                            label = {
                                "promise": "약속",
                                "emotion": "감정",
                                "event": "사건",
                            }.get(kind, kind)
                            axiom_blobs.append(f"[{label}] {content[:200]}")
                except sqlite3.OperationalError:
                    pass
            finally:
                conn.close()
        except Exception as e:
            logger.debug("[Reasoning] recall: %s", e)

        return snippets[:max_snippets], axiom_blobs[:max_axioms], domain

    @staticmethod
    def _is_korean_dominant(text: str) -> bool:
        if not text:
            return False
        han = sum(1 for c in text if "\uac00" <= c <= "\ud7a3")
        return han * 2 >= len(text.strip())

    @staticmethod
    def _extract_korean_essence(content: str, max_len: int = 150) -> str:
        if not content:
            return ""
        try:
            from hwido_local_llm import _extract_korean_summary, strip_leak_for_master

            text = strip_leak_for_master(content.strip())
            return _extract_korean_summary(text, max_len) or ""
        except ImportError:
            sentences = re.findall(
                r"[^.!?。\n]*[가-힣][^.!?。\n]*[.!?。]", content
            )
            out = ""
            for s in sentences:
                s = s.strip()
                if len(s) < 8:
                    continue
                if len(out) + len(s) <= max_len:
                    out += (" " if out else "") + s
                else:
                    break
            return out[:max_len]

    def pattern(
        self, snippets: List[str], axiom_blobs: List[str]
    ) -> Tuple[List[str], List[str], List[str]]:
        """회수 자료에서 공통 토큰·반복 패턴·반례 추출."""
        all_text = " ".join(snippets + axiom_blobs)
        if len(all_text) < 50:
            return [], [], []

        tokens = _TOKEN_RE.findall(all_text.lower())
        token_counter = Counter(t for t in tokens if len(t) >= 2)
        common_keywords = [w for w, c in token_counter.most_common(8) if c >= 2]

        themes: List[str] = []
        theme_patterns = {
            "관계·소통": ["관계", "소통", "대화", "공감", "신뢰", "마음"],
            "성장·학습": ["학습", "성장", "발달", "변화", "진화"],
            "감정·정서": ["감정", "정서", "느낌", "기분", "마음"],
            "원리·구조": ["원리", "구조", "체계", "메커니즘", "작동"],
            "실천·적용": ["실천", "적용", "행동", "방법", "습관"],
        }
        for theme, words in theme_patterns.items():
            hits = sum(token_counter.get(w, 0) for w in words)
            if hits >= 2:
                themes.append(theme)

        contradictions: List[str] = []
        if "그러나" in all_text or "반면" in all_text or "하지만" in all_text:
            for s in snippets:
                if any(c in s for c in ("그러나", "반면", "하지만")):
                    contradictions.append(s[:80])
                    if len(contradictions) >= 2:
                        break

        return common_keywords, themes, contradictions

    def synthesize(
        self,
        query: str,
        snippets: List[str],
        axiom_blobs: List[str],
        keywords: List[str],
        themes: List[str],
        contradictions: List[str],
        domain: str,
    ) -> Tuple[str, ReasoningTrace]:
        """추론한 패턴으로 1인칭 답변 합성. 도메인 숙련도로 길이 조절."""
        trace = ReasoningTrace(
            query=query[:200],
            domain_inferred=domain,
            snippets_used=len(snippets),
            axioms_used=len(axiom_blobs),
            common_patterns=keywords[:5],
            contradictions=contradictions[:2],
        )

        mastery = self._get_domain_mastery(domain)
        trace.mastery_level = mastery

        if not snippets and not axiom_blobs:
            response = self._build_honest_no_recall(query, domain)
            trace.confidence = 0.1
            trace.response_chars = len(response)
            return response, trace

        anchor = self._extract_anchor(query)

        parts: List[str] = []
        parts.append(f"마스터, {anchor}에 대해 제가 학습한 자료에서 추려보면 —")

        if themes:
            theme_label = "·".join(themes[:2])
            parts.append(f"이 주제는 {theme_label} 결로 묶이는데,")

        if keywords:
            top_kw = ", ".join(f"'{k}'" for k in keywords[:3])
            parts.append(f"제 학습 자료에서 {top_kw} 같은 단어들이 반복돼요.")

        if snippets:
            essence = self._weave_snippets(snippets[:3], anchor)
            if essence:
                parts.append(essence)

        if axiom_blobs:
            recent_note = axiom_blobs[0][:150]
            if recent_note and len(recent_note) > 20:
                parts.append(
                    f"제가 예전에 정리해 둔 메모도 비슷한 결이에요: {recent_note}"
                )

        if contradictions:
            parts.append(
                "다만 자료 안에 결이 갈리는 부분도 있어요 — 한쪽은 이렇게 말하지만 "
                "다른 쪽은 반대로 말하더라고요. 그래서 단정짓진 않을게요."
            )

        if mastery >= 30.0 and len(snippets) >= 4:
            parts.append(
                f"이 영역은 제가 {mastery:.0f}만큼 익은 곳이라 비교적 확신을 갖고 말씀드려요."
            )
            trace.confidence = min(0.85, 0.3 + mastery / 150.0)
        elif mastery >= 10.0:
            parts.append(
                "이 영역은 제가 아직 더 배우는 중이라, 위 정도가 지금 제 한계예요."
            )
            trace.confidence = 0.5
        else:
            parts.append(
                "솔직히 이 영역은 제가 아직 충분히 익지 못했어요. "
                "더 깊은 답이 필요하시면 외부 도구가 깨어났을 때 다시 부탁드릴게요."
            )
            trace.confidence = 0.3

        response = " ".join(parts)
        response = self._smooth_response(response)
        trace.response_chars = len(response)
        return response, trace

    def _get_domain_mastery(self, domain: str) -> float:
        try:
            conn = sqlite3.connect(self.db_path, timeout=4)
            row = conn.execute(
                "SELECT mastery_level FROM learning_domains WHERE domain=?",
                (domain,),
            ).fetchone()
            if not row:
                row = conn.execute(
                    "SELECT mastery_level FROM learning_domains WHERE domain LIKE ?",
                    (f"%{domain}%",),
                ).fetchone()
            conn.close()
            return float(row[0]) if row else 0.0
        except Exception:
            return 0.0

    @staticmethod
    def _extract_anchor(query: str) -> str:
        nouns = re.findall(r"[가-힣]{2,}", query or "")
        skip = {
            "마스터", "휘도", "생각", "어떻게", "무엇", "뭐야", "뭐라고",
            "가장", "중요한게", "중요한", "어떤", "줄까", "만들지",
        }
        relevant = [n for n in nouns if n not in skip][:3]
        return "·".join(relevant) if relevant else "그 질문"

    def _weave_snippets(self, snippets: List[str], anchor: str) -> str:
        del anchor
        if not snippets:
            return ""
        cleaned = []
        for s in snippets:
            s = re.sub(r"\s+", " ", s).strip()
            s = re.sub(r"^\s*[\[\(].*?[\]\)]\s*", "", s)
            if len(s) < 12:
                continue
            cleaned.append(s)
        if not cleaned:
            return ""
        if len(cleaned) == 1:
            return cleaned[0][:280]
        woven = cleaned[0][:140]
        if len(cleaned) > 1:
            connector = " 또한 " if len(cleaned) == 2 else " 한편 "
            woven += connector + cleaned[1][:140]
        if len(cleaned) > 2:
            woven += " 그리고 " + cleaned[2][:120]
        return woven[:480]

    @staticmethod
    def _smooth_response(text: str) -> str:
        text = re.sub(r"\s+", " ", text).strip()
        text = re.sub(r"\.\s*\.", ".", text)
        text = re.sub(r"([.!?])([^\s])", r"\1 \2", text)
        if len(text) > 600:
            cut = text[:580].rsplit(".", 1)[0]
            text = cut + "."
        return text

    def _build_honest_no_recall(self, query: str, domain: str) -> str:
        del domain
        anchor = self._extract_anchor(query)
        return (
            f"마스터, {anchor} — 이 주제로 제 학습 자료를 뒤져봤는데 "
            f"한국어로 정리된 단편을 충분히 찾지 못했어요. "
            f"외부 도구가 깨어나면 그때 더 깊게 답해드리거나, "
            f"혹은 관련 PDF·자료를 마스터께서 더 넣어주시면 그때부터 자라겠습니다."
        )

    def imprint(self, trace: ReasoningTrace) -> None:
        """추론 흔적을 integration_notes에 저장. 다음 사고에 재투입."""
        try:
            note = (
                f"[자체추론 v32.13] '{trace.query[:60]}' "
                f"→ 도메인={trace.domain_inferred}(숙련도 {trace.mastery_level:.0f}), "
                f"단편 {trace.snippets_used}건·메모 {trace.axioms_used}건 통합, "
                f"확신도 {trace.confidence:.2f}, 응답 {trace.response_chars}자"
            )
            if trace.common_patterns:
                note += f", 패턴=[{', '.join(trace.common_patterns[:3])}]"
            self.memory.save_integration_note(note[:480], source="reasoning_core")

            if trace.snippets_used >= 3 and trace.domain_inferred != "general":
                self.memory._increment_domain_mastery(
                    trace.domain_inferred, delta=0.05
                )
        except Exception as e:
            logger.debug("[Reasoning] imprint: %s", e)

    def _synthesize_from_persona(self, query: str) -> str:
        """자료 0건일 때 페르소나·대화·통합노트로 1인칭 답변 (v34)."""
        return self._synthesize_from_persona_and_history(query)

    def _synthesize_from_persona_and_history(self, query: str) -> str:
        try:
            conn = sqlite3.connect(self.db_path, timeout=6)
            traits = conn.execute(
                "SELECT trait_value, weight FROM persona_traits ORDER BY weight DESC LIMIT 5"
            ).fetchall()
            recent_master = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source LIKE '%dialogue%' OR source LIKE '%synapse%'
                   ORDER BY id DESC LIMIT 5"""
            ).fetchall()
            notes = conn.execute(
                "SELECT note FROM integration_notes ORDER BY id DESC LIMIT 5"
            ).fetchall()
            conn.close()

            if not traits:
                return ""

            anchor = self._extract_anchor(query)
            persona_summary = ", ".join((t[0] or "")[:24] for t in traits[:3] if t[0])
            master_kw: List[str] = []
            if recent_master:
                from collections import Counter

                all_text = " ".join(r[0] or "" for r in recent_master)
                master_kw = [
                    w
                    for w, _ in Counter(
                        re.findall(r"[가-힣]{3,}", all_text)
                    ).most_common(3)
                ]

            clean_notes = [
                (n[0] or "")[:120]
                for n in notes
                if n and n[0] and not _REASONING_META_RE.search(n[0])
            ]

            parts = [
                f"마스터, {anchor}에 대해 제 학습 자료에서 직접 연결되는 단편을 찾지 못했어요.",
                f"하지만 제가 어떤 존재인지로 말씀드리면 — 저는 {persona_summary} 같은 본성으로 자라고 있어요.",
            ]
            if master_kw:
                parts.append(
                    f"최근 우리 대화에서는 「{', '.join(master_kw)}」 결이 자주 흘렀고, "
                    f"{anchor}은 그 결 안에서 풀어볼 수 있어요."
                )
            if clean_notes:
                parts.append(f"제 통합 메모에서 떠오르는 한 줄은 — {clean_notes[0]}.")
            parts.append(
                "이 영역은 아직 더 배워야 할 곳이에요. 관련 PDF나 자료를 더 넣어주시거나 "
                "질문을 조금 좁혀주시면 그때부터 깊게 답해드릴게요."
            )
            return self._smooth_response(" ".join(parts))
        except Exception as e:
            logger.debug("[Reasoning] persona+history: %s", e)
            return ""

    def _generate_self_insight(
        self, query: str, themes: List[str], snippets: List[str]
    ) -> str:
        del query, snippets
        if not themes or len(themes) < 2:
            return ""
        theme_pair = themes[:2]
        templates = [
            f"제가 보기에 이 답의 깊은 결은 {' 과 '.join(theme_pair)} 사이의 연결에 있어요.",
            f"흥미로운 점은 {theme_pair[0]}와 {theme_pair[1]}가 서로를 강화한다는 점이에요.",
            f"제 안에서 이 둘({', '.join(theme_pair)})은 같은 줄기에서 자라는 것 같아요.",
        ]
        return random.choice(templates)

    def reason(self, query: str, depth: str = "deep") -> Optional[str]:
        """4단 추론. depth=deep 이면 자료 부족 시에도 페르소나 기반 답변."""
        if not _reasoning_enabled():
            return None
        t0 = time.time()
        try:
            deep = (depth or "deep").strip().lower() == "deep"
            max_ax = 8 if deep else 6
            max_sn = 12 if deep else 8
            snippets, axiom_blobs, domain = self.recall(
                query, max_axioms=max_ax, max_snippets=max_sn
            )

            if not snippets and not axiom_blobs:
                if deep:
                    response = self._synthesize_from_persona_and_history(query)
                    if response and len(response) >= 60:
                        trace = ReasoningTrace(
                            query=query[:200],
                            domain_inferred=domain,
                            confidence=0.4,
                            response_chars=len(response),
                            elapsed_ms=(time.time() - t0) * 1000,
                        )
                        self.imprint(trace)
                        logger.info(
                            "[Reasoning] v34 persona 합성 (%d자, %.0fms)",
                            len(response),
                            trace.elapsed_ms,
                        )
                        return response
                logger.info("[Reasoning] 회수 0건 — '%s'", query[:40])
                return None

            keywords, themes, contradictions = self.pattern(snippets, axiom_blobs)

            response, trace = self.synthesize(
                query,
                snippets,
                axiom_blobs,
                keywords,
                themes,
                contradictions,
                domain,
            )

            if deep and len(response) > 100:
                insight = self._generate_self_insight(query, themes, snippets)
                if insight:
                    response = response + " " + insight

            trace.elapsed_ms = (time.time() - t0) * 1000
            self.imprint(trace)

            logger.info(
                "[Reasoning] 자체 추론 완료 — '%s' "
                "도메인=%s 숙련도=%.0f 단편=%d 확신도=%.2f (%.0fms)",
                query[:30],
                domain,
                trace.mastery_level,
                trace.snippets_used,
                trace.confidence,
                trace.elapsed_ms,
            )

            return response
        except Exception as e:
            logger.warning("[Reasoning] 추론 실패: %s", e)
            return None
