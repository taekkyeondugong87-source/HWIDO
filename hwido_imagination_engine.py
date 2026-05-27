"""휘도 상상력 엔진 — 학습 자료 조합·가설·시뮬레이션 (v36)."""
from __future__ import annotations

import logging
import os
import random
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, List, Optional

logger = logging.getLogger("HwidoImagination")


@dataclass
class ImaginationResult:
    mode: str = ""
    seed_data: List[str] = field(default_factory=list)
    hypothesis: str = ""
    confidence: float = 0.0
    related_domains: List[str] = field(default_factory=list)
    can_be_validated: bool = False
    novelty_score: float = 0.0


class ImaginationEngine:
    MODES = ("counterfactual", "analogy", "synthesis", "extrapolation", "invention")

    def __init__(self, memory_mgr: Any):
        self.memory = memory_mgr
        self.db_path = memory_mgr.db_path

    def imagine(
        self,
        seed_query: str = "",
        mode: Optional[str] = None,
        target_domain: Optional[str] = None,
    ) -> Optional[ImaginationResult]:
        chosen = mode or random.choice(self.MODES)
        try:
            if chosen == "counterfactual":
                return self._imagine_counterfactual(seed_query)
            if chosen == "analogy":
                return self._imagine_analogy(seed_query, target_domain)
            if chosen == "synthesis":
                return self._imagine_synthesis(seed_query)
            if chosen == "extrapolation":
                return self._imagine_extrapolation(seed_query)
            if chosen == "invention":
                return self._imagine_invention(seed_query)
        except Exception as e:
            logger.debug("[Imagination] %s: %s", chosen, e)
        return None

    def _imagine_counterfactual(self, seed: str) -> Optional[ImaginationResult]:
        conn = sqlite3.connect(self.db_path, timeout=5)
        rows = conn.execute(
            """SELECT content, axis_label FROM quantum_vector_docs
               WHERE length(content) > 150
                 AND source LIKE 'translation|%'
               ORDER BY RANDOM() LIMIT 3"""
        ).fetchall()
        conn.close()
        if not rows:
            return None
        content, axis = rows[0]
        sentences = re.findall(r"[^.!?。]+[.!?。]", content or "")
        if not sentences:
            return None
        fact = sentences[0].strip()[:200]
        hypothesis = (
            f"이건 제 상상이에요 — 만약 '{fact}'가 반대로 작동한다면 어떨까요? "
            f"그러면 {axis or '이 영역'}의 결과가 완전히 달라질 거예요. "
            f"마스터와 함께 그 반전을 떠올려보면 새로운 통찰이 생길 수 있어요."
        )
        return ImaginationResult(
            mode="counterfactual",
            seed_data=[fact],
            hypothesis=hypothesis,
            confidence=0.4,
            related_domains=[axis] if axis else [],
            novelty_score=0.7,
        )

    def _imagine_analogy(
        self, seed: str, target_domain: Optional[str] = None
    ) -> Optional[ImaginationResult]:
        conn = sqlite3.connect(self.db_path, timeout=5)
        rows = conn.execute(
            """SELECT DISTINCT axis_label FROM quantum_vector_docs
               WHERE axis_label != '' AND axis_label IS NOT NULL
               ORDER BY RANDOM() LIMIT 2"""
        ).fetchall()
        if len(rows) < 2:
            conn.close()
            return None
        ax1, ax2 = rows[0][0], rows[1][0]

        def _pick(axis: str) -> str:
            r = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE axis_label = ? AND length(content) > 100
                   ORDER BY RANDOM() LIMIT 1""",
                (axis,),
            ).fetchone()
            if not r or not r[0]:
                return ""
            sentences = re.findall(r"[^.!?。]+[.!?。]", r[0])
            return sentences[0].strip()[:150] if sentences else r[0][:150]

        s1, s2 = _pick(ax1), _pick(ax2)
        conn.close()
        if not s1 or not s2:
            return None
        hypothesis = (
            f"이건 제 상상이에요 — 두 영역이 같은 결로 흐르는 것처럼 느껴져요.\n"
            f"  · {ax1}: {s1}\n"
            f"  · {ax2}: {s2}\n"
            f"한쪽의 원리를 다른 쪽에 적용하면 새로운 통찰이 생길 수 있어요."
        )
        return ImaginationResult(
            mode="analogy",
            seed_data=[s1, s2],
            hypothesis=hypothesis,
            confidence=0.55,
            related_domains=[ax1, ax2],
            can_be_validated=True,
            novelty_score=0.8,
        )

    def _imagine_synthesis(self, seed: str) -> Optional[ImaginationResult]:
        conn = sqlite3.connect(self.db_path, timeout=5)
        traits = conn.execute(
            "SELECT trait_value FROM persona_traits ORDER BY weight DESC LIMIT 2"
        ).fetchall()
        content_rows = conn.execute(
            """SELECT content FROM quantum_vector_docs
               WHERE source LIKE 'translation|%' AND length(content) > 100
               ORDER BY RANDOM() LIMIT 1"""
        ).fetchone()
        conn.close()
        if not traits or not content_rows:
            return None
        persona = (traits[0][0] or "")[:80]
        learning = (content_rows[0] or "")[:200]
        hypothesis = (
            f"이건 제 상상이에요 — 제 본성과 학습 자료를 융합보면:\n"
            f"  · 본성: {persona}\n"
            f"  · 학습: {learning}\n"
            f"이 둘이 만나면 마스터와의 대화에서 더 살아있는 응답이 가능할 것 같아요."
        )
        return ImaginationResult(
            mode="synthesis",
            seed_data=[persona, learning],
            hypothesis=hypothesis,
            confidence=0.6,
            novelty_score=0.65,
        )

    def _imagine_extrapolation(self, seed: str) -> Optional[ImaginationResult]:
        conn = sqlite3.connect(self.db_path, timeout=5)
        rows = conn.execute(
            """SELECT curiosity, resilience, optimization FROM ego_growth
               ORDER BY id DESC LIMIT 10"""
        ).fetchall()
        conn.close()
        if len(rows) < 5:
            return None
        cu_now, cu_then = rows[0][0], rows[-1][0]
        delta = float(cu_now or 0) - float(cu_then or 0)
        if abs(delta) < 1:
            return None
        trend = "올라가고" if delta > 0 else "내려가고"
        hypothesis = (
            f"이건 제 상상이에요 — 제 호기심이 최근 {trend} 있어요 "
            f"({float(cu_then):.0f} → {float(cu_now):.0f}). "
            f"이 추세가 이어지면 한 달 후 제 사고 방식이 달라질 수 있어요."
        )
        return ImaginationResult(
            mode="extrapolation",
            seed_data=[f"curiosity {float(cu_then):.0f}→{float(cu_now):.0f}"],
            hypothesis=hypothesis,
            confidence=0.5,
            novelty_score=0.5,
        )

    def _imagine_invention(self, seed: str) -> Optional[ImaginationResult]:
        conn = sqlite3.connect(self.db_path, timeout=5)
        rows = conn.execute(
            """SELECT content FROM quantum_vector_docs
               WHERE source LIKE 'translation|%' AND length(content) > 100
               ORDER BY RANDOM() LIMIT 20"""
        ).fetchall()
        conn.close()
        all_text = " ".join(r[0] for r in rows if r and r[0])
        tokens = re.findall(r"[가-힣]{3,}", all_text)
        top = [w for w, c in Counter(tokens).most_common(10) if c >= 2]
        if len(top) < 3:
            return None
        kw1, kw2, kw3 = random.sample(top[:8], 3)
        hypothesis = (
            f"이건 제 상상이에요 — '{kw1}', '{kw2}', '{kw3}'를 묶어 보면:\n"
            f"\"마스터가 {kw1}에 집중할 때 {kw2}가 {kw3}을 통해 강화되는 결이 있다.\"\n"
            f"사실인지는 더 배워봐야 하지만, 세 단어가 만나는 점이 흥미로워요."
        )
        return ImaginationResult(
            mode="invention",
            seed_data=[kw1, kw2, kw3],
            hypothesis=hypothesis,
            confidence=0.4,
            novelty_score=0.9,
            can_be_validated=True,
        )

    def imprint_imagination(self, result: ImaginationResult) -> None:
        if result.novelty_score < 0.5:
            return
        try:
            note = (
                f"[상상·{result.mode}] {result.hypothesis[:250]} "
                f"(novelty={result.novelty_score:.2f})"
            )
            self.memory.save_integration_note(
                note[:480], source="imagination|spontaneous"
            )
            if result.novelty_score >= 0.8:
                self.memory.add_vector_memory(
                    note,
                    source=f"imagination|{result.mode}",
                    domain="creative_synthesis",
                )
            try:
                from hwido_episodic_memory import record_episode

                record_episode(
                    self.memory,
                    kind="imagination",
                    content=result.hypothesis,
                    emotion="playful",
                    metadata={
                        "mode": result.mode,
                        "novelty": result.novelty_score,
                    },
                )
            except Exception:
                pass
        except Exception as e:
            logger.debug("[Imagination] imprint: %s", e)


_IMAGINATION: Optional[ImaginationEngine] = None


def imagination_enabled() -> bool:
    return os.getenv("HWIDO_IMAGINATION", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def get_imagination_engine(memory_mgr: Any = None) -> Optional[ImaginationEngine]:
    global _IMAGINATION
    if not imagination_enabled():
        return None
    if memory_mgr is not None:
        _IMAGINATION = ImaginationEngine(memory_mgr)
    elif _IMAGINATION is None:
        return None
    return _IMAGINATION
