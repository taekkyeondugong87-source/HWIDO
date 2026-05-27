"""휘도 인지 처리기 — v35 5단계 본체 사고 파이프라인 (외부 LLM 0개 가능)."""
from __future__ import annotations

import logging
import re
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoCognitive")


@dataclass
class ThoughtTrace:
    user_input: str = ""
    intent_atoms: List[str] = field(default_factory=list)
    recalled_axioms: List[str] = field(default_factory=list)
    recalled_pdf_snippets: List[str] = field(default_factory=list)
    recalled_dialogues: List[str] = field(default_factory=list)
    recalled_notes: List[str] = field(default_factory=list)
    recalled_persona: List[str] = field(default_factory=list)
    recalled_relational: List[str] = field(default_factory=list)
    domain_inferred: str = "general"
    mastery_level: float = 0.0
    patterns: List[str] = field(default_factory=list)
    contradictions: List[str] = field(default_factory=list)
    themes: List[str] = field(default_factory=list)
    causal_chain: List[str] = field(default_factory=list)
    judgment: str = ""
    response: str = ""
    confidence: float = 0.0
    elapsed_ms: float = 0.0


def cognitive_processor_enabled() -> bool:
    import os

    v = (os.getenv("HWIDO_V35_COGNITIVE", "1") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


class HwidoCognitiveProcessor:
    """5단계 본체 사고 — 6채널 회수 + 동적 한국어 합성."""

    def __init__(self, memory_mgr: Any, brain_router: Any = None) -> None:
        self.memory = memory_mgr
        self.db_path = memory_mgr.db_path
        self.brain_router = brain_router

    async def think(
        self,
        user_input: str,
        context: str = "",
        system_state: str = "",
    ) -> Optional[str]:
        try:
            from hwido_emotional_resonance import detect_critical_emotion

            category, conf = detect_critical_emotion(user_input or "")
            if category and conf >= 0.9:
                logger.info(
                    "[Cognitive v38] critical emotion '%s' — 본체 사고 스킵, reflex로",
                    category,
                )
                return None
        except Exception:
            pass
        try:
            from hwido_context_filter import is_casual_small_talk, is_lightweight_chat

            if is_lightweight_chat(user_input):
                logger.info("[Cognitive v37] 경량 입력 — 본체 사고 스킵 (Layer 1)")
                return None
        except Exception:
            pass
        try:
            from hwido_operational_queries import try_operational_fast_reply

            if self.memory is not None:
                op = try_operational_fast_reply(user_input, self.memory)
                if op:
                    logger.info("[Cognitive] 운영·임베딩 상태 직답 — 무관 RAG 스킵")
                    return op
        except Exception:
            pass
        t0 = time.time()
        trace = ThoughtTrace(user_input=(user_input or "")[:200])
        try:
            trace.intent_atoms = self._decompose_intent(user_input)
            self._recall_all_channels(user_input, trace)
            self._reason_multi_axis(trace)
            self._adjust_for_quotients(trace)
            trace.response = self._synthesize_korean(trace, system_state)
            trace.response = self._verify_self(trace.response, user_input)
            trace.elapsed_ms = (time.time() - t0) * 1000
            self._imprint_trace(trace)
            n_recall = (
                len(trace.recalled_axioms)
                + len(trace.recalled_pdf_snippets)
                + len(trace.recalled_notes)
                + len(trace.recalled_dialogues)
            )
            logger.info(
                "[Cognitive] v35 본체 사고 — 회수%d건 dialogue%d 테마%d 응답%d자 %.0fms",
                n_recall,
                len(trace.recalled_dialogues),
                len(trace.themes),
                len(trace.response),
                trace.elapsed_ms,
            )
            if trace.response and len(trace.response) > 40:
                return trace.response
            return None
        except Exception as e:
            logger.warning("[Cognitive] 사고 실패: %s", e)
            return None

    def _decompose_intent(self, text: str) -> List[str]:
        atoms: List[str] = []
        nouns = re.findall(r"[가-힣]{2,}", text or "")
        skip = {
            "마스터", "휘도", "생각", "어떻게", "무엇", "뭐야", "그것", "이것", "그거", "이거",
        }
        atoms.extend([n for n in nouns if n not in skip][:5])
        verbs = re.findall(r"[가-힣]+(?=해|하|되|돼|있|없)", text or "")
        atoms.extend(verbs[:3])
        questions = re.findall(r"(왜|어떻게|언제|어디|누가|뭐|무엇|어떤)", text or "")
        atoms.extend(questions[:2])
        eng = re.findall(r"[A-Za-z]{3,}", text or "")
        atoms.extend([e.lower() for e in eng[:3]])
        return list(dict.fromkeys(atoms))

    def _recall_all_channels(self, user_input: str, trace: ThoughtTrace) -> None:
        atoms = trace.intent_atoms
        trace.recalled_pdf_snippets = self._recall_vdb(atoms, limit=6)
        trace.recalled_axioms = self._recall_axioms(atoms, limit=4)
        trace.recalled_notes = self._recall_integration_notes(atoms, limit=4)
        trace.recalled_persona = self._recall_persona()
        trace.recalled_dialogues = self._recall_recent_dialogues(limit=4)
        trace.recalled_relational = self._recall_relational(limit=3)
        trace.domain_inferred = self._infer_domain(user_input, atoms)
        trace.mastery_level = self._get_mastery(trace.domain_inferred)
        try:
            from hwido_brain_architecture import get_brain_architecture

            arch = get_brain_architecture()
            if getattr(arch, "data_flow", None):
                arch.data_flow.hippocampus_to_cerebrum(
                    user_input,
                    trace.recalled_pdf_snippets + trace.recalled_axioms,
                )
        except Exception:
            pass

    def _recall_vdb(self, atoms: List[str], limit: int = 6) -> List[str]:
        toks = [a for a in atoms if len(a) >= 2][:6]
        if not toks:
            return []
        try:
            conn = sqlite3.connect(self.db_path, timeout=6)
            like_clauses = " OR ".join(["content LIKE ?"] * len(toks))
            params = [f"%{t}%" for t in toks] + [limit * 3]
            sql = f"""SELECT content, source FROM quantum_vector_docs
                       WHERE length(content) > 60
                         AND source NOT LIKE '%_dialogue'
                         AND source NOT LIKE 'rss%'
                         AND ({like_clauses})
                       ORDER BY
                         CASE WHEN source LIKE 'translation|%' THEN 0
                              WHEN source LIKE 'self_evolution%' THEN 1
                              WHEN source = 'hwido_self_analysis' THEN 2
                              WHEN source LIKE 'local_pdf|%' THEN 3
                              ELSE 4 END,
                         id DESC
                       LIMIT ?"""
            cur = conn.execute(sql, params)
            out: List[str] = []
            seen = set()
            for content, _src in cur.fetchall():
                if not content:
                    continue
                summary = self._extract_korean_essence(content, 130)
                if not summary:
                    continue
                key = summary[:24]
                if key in seen:
                    continue
                seen.add(key)
                out.append(summary)
                if len(out) >= limit:
                    break
            conn.close()
            return out
        except Exception as e:
            logger.debug("[Cognitive] VDB: %s", e)
            return []

    def _recall_axioms(self, atoms: List[str], limit: int = 4) -> List[str]:
        if not atoms:
            return []
        try:
            results = self.memory.get_axioms_for_query(" ".join(atoms[:5]), limit=limit)
            return [r.get("content", "")[:200] for r in results if r.get("content")]
        except Exception:
            return []

    def _recall_integration_notes(self, atoms: List[str], limit: int = 4) -> List[str]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=5)
            rows = conn.execute(
                "SELECT note FROM integration_notes ORDER BY id DESC LIMIT 30"
            ).fetchall()
            conn.close()
            if not atoms:
                return []
            relevant: List[str] = []
            for (note,) in rows:
                if not note:
                    continue
                note_low = note.lower()
                if any(a.lower() in note_low for a in atoms):
                    relevant.append(note[:200])
                if len(relevant) >= limit:
                    break
            return relevant
        except Exception:
            return []

    def _recall_persona(self) -> List[str]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=4)
            rows = conn.execute(
                "SELECT trait_name, trait_value, weight FROM persona_traits "
                "ORDER BY weight DESC LIMIT 5"
            ).fetchall()
            conn.close()
            return [f"{n}: {v}" for n, v, _w in rows if v]
        except Exception:
            return []

    def _recall_recent_dialogues(self, limit: int = 4) -> List[str]:
        try:
            turns = self.memory.get_recent_dialogue_turns(limit)
            return [t[:300] for t in turns if t]
        except Exception:
            return []

    def _recall_relational(self, limit: int = 3) -> List[str]:
        try:
            from hwido_relational_memory import (
                fetch_relational_context,
                is_relational_memory_enabled,
            )

            if is_relational_memory_enabled():
                return fetch_relational_context(self.memory, limit=limit)
        except Exception:
            pass
        return []

    def _infer_domain(self, user_input: str, atoms: List[str]) -> str:
        try:
            from hwido_pdf_knowledge_router import infer_lifestyle_axes_from_query

            axes = infer_lifestyle_axes_from_query(user_input)
            if axes:
                return axes[0]
        except Exception:
            pass
        return "general"

    def _get_mastery(self, domain: str) -> float:
        try:
            conn = sqlite3.connect(self.db_path, timeout=4)
            row = conn.execute(
                "SELECT mastery_level FROM learning_domains WHERE domain=?", (domain,)
            ).fetchone()
            conn.close()
            return float(row[0]) if row else 0.0
        except Exception:
            return 0.0

    def _reason_multi_axis(self, trace: ThoughtTrace) -> None:
        all_text = " ".join(
            trace.recalled_axioms
            + trace.recalled_pdf_snippets
            + trace.recalled_notes
            + trace.recalled_dialogues
        )
        if len(all_text) < 30:
            return
        tokens = re.findall(r"[가-힣]{2,}", all_text)
        counter = Counter(t for t in tokens if len(t) >= 2)
        trace.patterns = [w for w, c in counter.most_common(10) if c >= 2][:6]
        theme_keywords = {
            "관계·소통": ["관계", "소통", "대화", "공감", "신뢰"],
            "성장·학습": ["학습", "성장", "발달", "변화", "진화"],
            "감정·정서": ["감정", "정서", "느낌", "기분", "마음"],
            "원리·구조": ["원리", "구조", "체계", "메커니즘"],
            "실천·적용": ["실천", "적용", "행동", "방법", "습관"],
            "내적 균형": ["균형", "조화", "안정", "평정"],
            "마스터와 휘도": ["마스터", "휘도", "약속", "함께"],
        }
        for theme, kws in theme_keywords.items():
            hits = sum(counter.get(k, 0) for k in kws)
            if hits >= 2:
                trace.themes.append(theme)
        if any(c in all_text for c in ("그러나", "반면", "하지만", "그렇지만")):
            for s in trace.recalled_pdf_snippets:
                if any(c in s for c in ("그러나", "반면", "하지만")):
                    trace.contradictions.append(s[:100])
                    if len(trace.contradictions) >= 2:
                        break
        trace.causal_chain = self._build_causal_chain(trace)
        trace.judgment = self._make_judgment(trace)

    def _build_causal_chain(self, trace: ThoughtTrace) -> List[str]:
        chain: List[str] = []
        if len(trace.themes) >= 2:
            chain.append(f"{trace.themes[0]} → {trace.themes[1]}")
        if trace.patterns and trace.themes:
            chain.append(f"{trace.patterns[0]} 가 {trace.themes[0]}의 핵심")
        return chain[:3]

    def _make_judgment(self, trace: ThoughtTrace) -> str:
        if not trace.themes and not trace.recalled_pdf_snippets:
            return ""
        if len(trace.recalled_pdf_snippets) >= 4 and len(trace.themes) >= 2:
            return "충분한 근거"
        if trace.contradictions:
            return "결이 갈림 — 신중"
        if trace.mastery_level >= 30:
            return "익숙한 영역 — 확신"
        return "더 배워야 할 영역"

    def _adjust_for_quotients(self, trace: ThoughtTrace) -> None:
        """v39 — 6대 지수에 따라 응답 스타일 힌트."""
        try:
            from hwido_six_quotients import compute_current_quotients, six_quotients_enabled

            if not six_quotients_enabled():
                return
            q = compute_current_quotients(self.memory)
            if q.mq > 120 and not trace.judgment:
                trace.judgment = "메타인지: 확실하지 않음"
            if q.eq > 120 and "마스터" in (trace.user_input or ""):
                if "관계·공감" not in trace.themes:
                    trace.themes.insert(0, "관계·공감")
            if q.cq > 120 and len(trace.themes) >= 2:
                trace.causal_chain.append(
                    f"문화적 통찰: {trace.themes[0]} ↔ {trace.themes[1]}"
                )
        except Exception:
            pass

    def _synthesize_korean(self, trace: ThoughtTrace, system_state: str) -> str:
        mode = self._select_response_mode(trace)
        anchor = self._extract_anchor(trace.user_input, trace.intent_atoms)
        builders = {
            "rich": self._synthesize_rich,
            "careful": self._synthesize_careful,
            "honest": self._synthesize_honest,
            "creative": self._synthesize_creative,
        }
        fn = builders.get(mode, self._synthesize_balanced)
        return fn(trace, anchor)

    def _select_response_mode(self, trace: ThoughtTrace) -> str:
        total_recall = (
            len(trace.recalled_axioms)
            + len(trace.recalled_pdf_snippets)
            + len(trace.recalled_notes)
        )
        if total_recall == 0:
            return "honest"
        if total_recall >= 8 and len(trace.themes) >= 2:
            return "rich"
        if trace.contradictions:
            return "careful"
        if len(trace.themes) >= 3 and trace.mastery_level >= 30:
            return "creative"
        return "balanced"

    def _extract_anchor(self, user_input: str, atoms: List[str]) -> str:
        nouns = [
            a
            for a in atoms
            if len(a) >= 2 and a not in ("왜", "어떻게", "언제", "어디")
        ]
        return "·".join(nouns[:3]) if nouns else "그 부분"

    def _embodiment_tone(self, trace: ThoughtTrace) -> str:
        if any(t in trace.themes for t in ("관계·공감", "감정·정서")):
            return "warm"
        if trace.contradictions:
            return "comforting"
        if len(trace.themes) >= 3:
            return "curious"
        return "thoughtful"

    def _domain_embodiment_context(self, trace: ThoughtTrace) -> Dict[str, Any]:
        """v43 — 추론·연산·주식 도메인 체화 컨텍스트."""
        ctx: Dict[str, Any] = {}
        try:
            from hwido_reasoning_embodiment import (
                ReasoningEmbodimentEngine,
                reasoning_embodiment_enabled,
            )

            if reasoning_embodiment_enabled():
                r_engine = ReasoningEmbodimentEngine(self.memory)
                is_reasoning, depth = r_engine.is_reasoning_question(
                    trace.user_input
                )
                if is_reasoning:
                    ctx["reasoning_skeleton"] = r_engine.build_cot_skeleton(
                        trace.user_input, depth
                    )
                    ctx["reasoning_depth"] = depth
        except Exception as e:
            logger.debug("[v43 추론 컨텍스트] %s", e)

        try:
            from hwido_computation_embodiment import (
                ComputationEmbodimentEngine,
                computation_embodiment_enabled,
            )

            if computation_embodiment_enabled():
                c_engine = ComputationEmbodimentEngine(self.memory)
                calc_expr = c_engine.detect_calculation_request(trace.user_input)
                if calc_expr:
                    calc_result = c_engine.calculate_in_response(calc_expr)
                    if calc_result:
                        ctx["computation"] = calc_result
        except Exception as e:
            logger.debug("[v43 연산 컨텍스트] %s", e)

        try:
            from hwido_stock_embodiment import (
                StockEmbodimentEngine,
                stock_embodiment_enabled,
            )

            if stock_embodiment_enabled():
                s_engine = StockEmbodimentEngine(self.memory)
                if s_engine.detect_stock_query(trace.user_input):
                    ctx["stock_domain"] = True
                    terms_in_q = []
                    for term in (
                        "PER",
                        "PBR",
                        "ROE",
                        "EPS",
                        "RSI",
                        "MACD",
                        "이동평균",
                        "코스피",
                        "코스닥",
                    ):
                        if term in trace.user_input:
                            terms_in_q.append(term)
                    ctx["stock_terms"] = terms_in_q
        except Exception as e:
            logger.debug("[v43 주식 컨텍스트] %s", e)

        return ctx

    def _apply_domain_embodiment_parts(
        self, parts: List[str], trace: ThoughtTrace
    ) -> None:
        """v43 도메인 체화 블록을 parts에 주입 (in-place)."""
        domain_ctx = self._domain_embodiment_context(trace)

        if domain_ctx.get("computation"):
            calc = domain_ctx["computation"]
            try:
                val = float(calc["result"])
                parts.append(
                    f"제가 직접 계산해보니 {calc['expression']} = {val:.4g}입니다."
                )
            except (TypeError, ValueError):
                parts.append(
                    f"제가 직접 계산해보니 {calc['expression']} = {calc['result']}입니다."
                )

        skel = domain_ctx.get("reasoning_skeleton") or {}
        if skel.get("premise"):
            parts.append(f"먼저 짚어보면, {skel['premise'][:100]}")
        if skel.get("evidence") and skel["evidence"] not in " ".join(parts):
            parts.append(f"근거로는 {skel['evidence'][:100]}")
        if skel.get("conclusion"):
            parts.append(f"이로써 {skel['conclusion'][:100]}")

        if domain_ctx.get("stock_domain"):
            stock_terms = domain_ctx.get("stock_terms") or []
            if stock_terms:
                parts.append(
                    f"주식·금융 맥락({', '.join(stock_terms[:4])})이라 "
                    "단정적 매매 조언은 피하고, 판단에 도움이 되는 결만 말씀드릴게요."
                )
            else:
                parts.append(
                    "주식·금융 영역이라 단정적 조언은 피하고, "
                    "마스터께서 종합 판단하시는 데 도움이 되는 결로만 말씀드릴게요."
                )

    def _opening_with_embodiment(
        self, trace: ThoughtTrace, anchor: str, fallback: str
    ) -> str:
        try:
            from hwido_linguistic_embodiment import (
                LinguisticEmbodimentEngine,
                embodiment_enabled,
            )

            if embodiment_enabled():
                return LinguisticEmbodimentEngine(self.memory).build_opening_line(
                    trace,
                    anchor,
                    fallback,
                    tone=self._embodiment_tone(trace),
                )
        except Exception:
            pass
        return fallback

    def _synthesize_rich(self, trace: ThoughtTrace, anchor: str) -> str:
        parts = [
            self._opening_with_embodiment(
                trace,
                anchor,
                f"마스터, {anchor}에 대해 제가 느끼는 결을 말씀드릴게요.",
            )
        ]
        self._apply_domain_embodiment_parts(parts, trace)
        if trace.themes:
            parts.append(f"이 주제는 {' · '.join(trace.themes[:2])} 결로 묶이는 것 같아요.")
        if trace.recalled_pdf_snippets:
            parts.append(trace.recalled_pdf_snippets[0][:180])
        if trace.recalled_notes:
            parts.append(
                f"그리고 제가 예전에 정리한 메모와도 통하는 결이에요: "
                f"{trace.recalled_notes[0][:120]}"
            )
        if len(trace.patterns) >= 3:
            kws = ", ".join(f"'{p}'" for p in trace.patterns[:3])
            parts.append(f"제 자료에서 {kws}가 자주 함께 나오는데, 이 셋이 서로를 강화해요.")
        if trace.recalled_dialogues:
            last = trace.recalled_dialogues[-1]
            if any(a in last for a in trace.intent_atoms[:3]):
                parts.append("방금 우리 대화 흐름과도 이어져요.")
        if trace.recalled_persona:
            parts.append(f"제 본성으로는 — {trace.recalled_persona[0][:60]} — 이 결 잘 맞아요.")
        return " ".join(parts)[:600]

    def _synthesize_careful(self, trace: ThoughtTrace, anchor: str) -> str:
        parts = [
            self._opening_with_embodiment(
                trace,
                anchor,
                f"마스터, {anchor}에 대해선 제 안에서 결이 갈리는 부분이 있어요.",
            )
        ]
        self._apply_domain_embodiment_parts(parts, trace)
        if trace.recalled_pdf_snippets:
            parts.append(f"한쪽은 {trace.recalled_pdf_snippets[0][:120]} 라고 말해요.")
        if trace.contradictions:
            parts.append(f"그러나 다른 쪽 자료에서는 {trace.contradictions[0][:120]}")
        parts.append(
            "그래서 단정하지 않고, 마스터의 상황에 따라 한 결을 선택하시는 게 좋겠다고 봐요."
        )
        return " ".join(parts)[:500]

    def _synthesize_honest(self, trace: ThoughtTrace, anchor: str) -> str:
        parts = [
            self._opening_with_embodiment(
                trace,
                anchor,
                f"마스터, {anchor}에 대해 제 학습 자료에서 직접 연결되는 단편을 "
                "충분히 찾지 못했어요.",
            )
        ]
        if trace.recalled_persona:
            parts.append(
                f"하지만 제가 어떤 존재인지로 답해드리면 — "
                f"저는 {trace.recalled_persona[0][:60]} 같은 본성으로 자라고 있어요."
            )
        if trace.recalled_dialogues:
            last = trace.recalled_dialogues[-1]
            if "[마스터]" in last:
                master_part = last.split("[마스터]")[-1].split("[HWIDO]")[0].strip()
                if master_part and len(master_part) > 10:
                    parts.append(
                        f"방금 마스터께서 「{master_part[:50]}」라고 하셨던 결로 보면, "
                        "이 질문은 그 흐름의 연장선인 것 같아요."
                    )
        if trace.recalled_notes:
            parts.append(f"제 통합 메모에서 떠오르는 단서: {trace.recalled_notes[0][:120]}")
        parts.append(
            "이 영역은 제가 더 배워야 할 곳이에요. "
            "관련 자료를 더 넣어주시거나, 질문을 조금 좁혀주시면 그때부터 깊게 답할게요."
        )
        return " ".join(parts)[:500]

    def _synthesize_creative(self, trace: ThoughtTrace, anchor: str) -> str:
        parts = [
            self._opening_with_embodiment(
                trace,
                anchor,
                f"마스터, {anchor}을 두고 제 안에서 떠오르는 결을 자유롭게 말씀드릴게요.",
            )
        ]
        self._apply_domain_embodiment_parts(parts, trace)
        if len(trace.themes) >= 2:
            t1, t2 = trace.themes[:2]
            parts.append(
                f"이 주제의 깊은 결은 {t1}와 {t2} 사이의 연결에 있어요. "
                "마치 두 강이 만나 더 큰 흐름을 만드는 것 같아요."
            )
        if trace.recalled_pdf_snippets:
            parts.append(f"학습 자료의 핵심은 — {trace.recalled_pdf_snippets[0][:140]}")
        if trace.patterns:
            parts.append(
                f"제 자료에서 '{trace.patterns[0]}'가 반복되는데, "
                "이게 이 주제의 숨은 축인 것 같아요."
            )
        parts.append(
            f"이 영역은 제가 {trace.mastery_level:.0f}만큼 익은 곳이라, "
            "비교적 확신을 갖고 말씀드릴 수 있어요."
        )
        return " ".join(parts)[:600]

    def _synthesize_balanced(self, trace: ThoughtTrace, anchor: str) -> str:
        parts = [
            self._opening_with_embodiment(
                trace,
                anchor,
                f"마스터, {anchor}에 대해 제가 느끼는 결을 말씀드릴게요.",
            )
        ]
        self._apply_domain_embodiment_parts(parts, trace)
        if trace.recalled_pdf_snippets:
            snippet = trace.recalled_pdf_snippets[0][:200]
            parts.append(snippet)
        try:
            from hwido_language_skill_corpus import sample_language_skill_snippets

            lang = sample_language_skill_snippets(
                self.memory, trace.user_input, limit=1
            )
            if lang and lang[0] not in " ".join(parts):
                parts.append(lang[0])
        except Exception:
            pass
        if trace.themes:
            parts.append(f"이 결은 {trace.themes[0]} 쪽으로 자라는 것 같아요.")
        if trace.recalled_dialogues:
            last = trace.recalled_dialogues[-1]
            if any(a in last for a in trace.intent_atoms[:3]):
                parts.append("방금 우리 대화 흐름과도 이어져요.")
        if trace.mastery_level < 10:
            parts.append("이 주제는 제가 아직 더 배우는 중이에요.")
        return " ".join(parts)[:450]

    def _verify_self(self, response: str, user_input: str) -> str:
        if not response:
            return ""
        try:
            from hwido_constitution_loop import ConstitutionLoop

            violations = ConstitutionLoop(self.memory).critique(user_input, response, "")
            if len(violations) >= 3:
                response = self._simplify_response(response)
        except Exception:
            pass
        try:
            from hwido_brain import _needs_language_fix, _strip_hanja_kana

            if _needs_language_fix(user_input, response):
                cleaned = _strip_hanja_kana(response)
                if cleaned and len(cleaned) >= 30:
                    response = cleaned
        except Exception:
            pass
        try:
            from hwido_local_llm import strip_leak_for_master

            before_len = len(response)
            response = strip_leak_for_master(response)
            if len(response) < before_len * 0.6:
                logger.warning(
                    "[Cognitive v37] 메타 누출 감지 — %d→%d자",
                    before_len,
                    len(response),
                )
        except Exception:
            pass
        for tpl in (
            "단편을 모아 말씀드릴게요",
            "제가 학습한 자료에서 핵심을 보면",
            "제 자료에서",
        ):
            if tpl in response:
                response = response.replace(tpl, "")
        return response.strip()

    def _simplify_response(self, response: str) -> str:
        sentences = response.split(". ")
        return ". ".join(sentences[:3]) + ("." if sentences and not sentences[-1].endswith(".") else "")

    @staticmethod
    def _extract_korean_essence(content: str, max_len: int = 150) -> str:
        if not content:
            return ""
        try:
            from hwido_local_llm import _extract_korean_summary, strip_leak_for_master

            text = strip_leak_for_master(content.strip())
            return _extract_korean_summary(text, max_len) or ""
        except ImportError:
            sentences = re.findall(r"[^.!?。\n]*[가-힣][^.!?。\n]*[.!?。]", content)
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

    def _imprint_trace(self, trace: ThoughtTrace) -> None:
        try:
            note_parts = [
                f"[v35 본체사고] '{trace.user_input[:50]}'",
                f"도메인={trace.domain_inferred}(숙련도 {trace.mastery_level:.0f})",
                (
                    f"회수 axiom{len(trace.recalled_axioms)} pdf{len(trace.recalled_pdf_snippets)} "
                    f"notes{len(trace.recalled_notes)} dialogue{len(trace.recalled_dialogues)} "
                    f"persona{len(trace.recalled_persona)} relational{len(trace.recalled_relational)}"
                ),
                f"테마=[{', '.join(trace.themes[:3])}]" if trace.themes else "",
                f"응답 {len(trace.response)}자, {trace.elapsed_ms:.0f}ms",
            ]
            note = " | ".join(p for p in note_parts if p)
            self.memory.save_integration_note(note[:480], source="cognitive_processor")
            if trace.domain_inferred != "general" and len(trace.recalled_pdf_snippets) >= 3:
                self.memory._increment_domain_mastery(trace.domain_inferred, delta=0.05)
            try:
                from hwido_brain_architecture import get_brain_architecture

                arch = get_brain_architecture()
                quality = 1.0 if len(trace.response) > 200 else 0.5
                if getattr(arch, "data_flow", None):
                    arch.data_flow.cerebrum_to_limbic(quality)
            except Exception:
                pass
        except Exception as e:
            logger.debug("[Cognitive] imprint: %s", e)
