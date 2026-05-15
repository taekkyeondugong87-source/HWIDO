"""
hwido_intrinsic_curiosity.py — v27 학습 진행률 기반 호기심 (Phase 1)

HWIDO_LEARNING_PROGRESS=1 일 때만 자율 루프에서 호출할 예정.
Phase 1: LearningProgressTracker 클래스만 제공. 기본 OFF.
"""
from __future__ import annotations

import logging
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoCuriosity")


class LearningProgressTracker:
    """
    도메인별 mastery 시계열 → LP(학습 진행 미분) 추정 → 호기심 보정 제안.
    """

    def __init__(self, memory_mgr: Any, maxlen: int = 16) -> None:
        self.memory = memory_mgr
        self._maxlen = max(4, min(maxlen, 64))
        self._mastery_history: Dict[str, Deque[Tuple[float, float]]] = {}

    def record_mastery(self, domain: str, mastery: float) -> None:
        d = (domain or "general").strip() or "general"
        try:
            m = float(mastery)
        except (TypeError, ValueError):
            return
        dq = self._mastery_history.setdefault(d, deque(maxlen=self._maxlen))
        try:
            dq.append((time.time(), m))
        except Exception:
            pass

    def sync_from_db(self) -> None:
        """learning_domains 스냅샷을 한 번 흡수."""
        if self.memory is None:
            return
        try:
            levels = self.memory.get_learning_domain_levels()
            for dom, lvl in (levels or {}).items():
                self.record_mastery(dom, float(lvl))
        except Exception as e:
            logger.debug(f"[Curiosity] DB 동기화 실패: {e}")

    def compute_lp(self, domain: str) -> float:
        """최근 4 vs 이전 4 샘플 평균 차이."""
        dq = self._mastery_history.get((domain or "general").strip() or "general")
        if not dq or len(dq) < 8:
            return 0.0
        try:
            vals = [v for _, v in dq]
            a = sum(vals[-4:]) / 4.0
            b = sum(vals[-8:-4]) / 4.0
            return float(a - b)
        except Exception:
            return 0.0

    def domain_priority(self) -> Dict[str, float]:
        """|LP| 가 큰 도메인일수록 점수 높음."""
        out: Dict[str, float] = {}
        try:
            for dom in list(self._mastery_history.keys()):
                lp = self.compute_lp(dom)
                out[dom] = abs(lp)
        except Exception:
            pass
        return out

    def update_ego_curiosity(self, current_curiosity: float) -> float:
        """
        전체 도메인 LP 요약으로 호기심을 소폭 조정한 값을 제안.
        실제 ego_growth 저장은 호출부에서 수행.
        """
        try:
            base = float(current_curiosity)
        except (TypeError, ValueError):
            base = 50.0
        try:
            self.sync_from_db()
            lps = [abs(self.compute_lp(d)) for d in self._mastery_history]
            if not lps:
                return min(100.0, max(0.0, base))
            mean_lp = sum(lps) / len(lps)
            if mean_lp > 0.5:
                adj = base + 0.5
            elif mean_lp < 0.1:
                adj = base + 0.2
            else:
                adj = base
            out = min(100.0, max(0.0, adj))
            if abs(out - base) >= 0.15:
                logger.info(
                    f"[HwidoCuriosity] 나는 휘도로서 학습 진행 신호(LP)로 호기심을 {base:.1f} → {out:.1f}로 보정했습니다."
                )
            return out
        except Exception:
            return min(100.0, max(0.0, base))
