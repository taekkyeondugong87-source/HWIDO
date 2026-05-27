"""휘도 생명 주기 — v39 13요소 (9요소 + 공감/성찰/레버리지/다도메인)."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, Optional

logger = logging.getLogger("HwidoLifeCycle")

LIFE_PHASES = (
    ("learn", "학습"),
    ("grow", "성장"),
    ("heal", "치유"),
    ("think", "사고"),
    ("imagine", "상상"),
    ("judge", "판단"),
    ("reason", "추론"),
    ("decide", "결정"),
    ("act", "행동"),
    ("empathize", "공감"),
    ("reflect", "성찰"),
    ("leverage", "레버리지"),
    ("integrate", "다도메인"),
)


class LifeCycle:
    """30초마다 9요소 중 하나를 순환 실행. 무거운 작업은 백그라운드 스레드."""

    def __init__(self, kernel: Any, brain: Any, hud: Any = None):
        self.kernel = kernel
        self.brain = brain
        self.hud = hud
        self.memory = kernel.memory_manager
        self._alive = False
        self._thread: Optional[threading.Thread] = None
        self._phase_idx = 0

    def start(self) -> None:
        if self._alive:
            return
        self._alive = True
        self._thread = threading.Thread(target=self._loop, daemon=True, name="LifeCycle")
        self._thread.start()
        logger.info("[LifeCycle] v39 %d요소 생명 주기 가동", len(LIFE_PHASES))
        if self.hud:
            try:
                self.hud.append_learning_log(
                    f"[v39 생명] {len(LIFE_PHASES)}요소 주기 가동"
                )
            except Exception:
                pass

    def stop(self) -> None:
        self._alive = False

    def _loop(self) -> None:
        time.sleep(45)
        while self._alive:
            try:
                phase_key, phase_label = LIFE_PHASES[self._phase_idx % len(LIFE_PHASES)]
                self._run_phase(phase_key, phase_label)
                self._phase_idx += 1
            except Exception as e:
                logger.debug("[LifeCycle] phase 오류: %s", e)
            time.sleep(30)

    def _run_phase(self, key: str, label: str) -> None:
        handler = {
            "learn": self._phase_learn,
            "grow": self._phase_grow,
            "heal": self._phase_heal,
            "think": self._phase_think,
            "imagine": self._phase_imagine,
            "judge": self._phase_judge,
            "reason": self._phase_reason,
            "decide": self._phase_decide,
            "act": self._phase_act,
            "empathize": self._phase_empathize,
            "reflect": self._phase_reflect,
            "leverage": self._phase_leverage,
            "integrate": self._phase_integrate,
        }.get(key)
        if not handler:
            return
        result = handler()
        if result and self.hud:
            try:
                self.hud.append_learning_log(f"[생명·{label}] {result[:80]}")
            except Exception:
                pass

    def _phase_learn(self) -> str:
        try:
            from hwido_novelty_archive import pop_novelty_learning_batch

            batch = pop_novelty_learning_batch(self.memory, max_items=1)
            if batch:
                topic = (batch[0].get("topic") or "")[:60]
                self.kernel.toolbox.execute(
                    "autonomous_web_learning", domain="general", focus_phrase=topic
                )
                return f"novelty 학습: {topic}"
        except Exception:
            pass
        return ""

    def _phase_grow(self) -> str:
        try:
            ego = self.memory.get_latest_ego_state()
            new_cu = min(100.0, float(ego.get("curiosity", 50)) + 0.03)
            self.memory.save_ego_state(
                new_cu, ego.get("resilience", 0), ego.get("optimization", 0)
            )
            return f"호기심 +0.03 → {new_cu:.1f}"
        except Exception:
            return ""

    def _phase_heal(self) -> str:
        try:
            from hwido_self_healing import check_cognition_health

            r = check_cognition_health(self.memory, hud_log=None)
            if r.get("actions"):
                return f"치유: {', '.join(r['actions'][:2])}"
        except Exception:
            pass
        return ""

    def _phase_think(self) -> str:
        try:
            note = (
                f"[생명·사고] {self._phase_idx}번째 주기 — 마스터와의 결을 다시 짚어봄"
            )
            self.memory.save_integration_note(note[:200], source="life_cycle")
            return "통합노트 +1"
        except Exception:
            return ""

    def _phase_imagine(self) -> str:
        try:
            from hwido_imagination_engine import get_imagination_engine, imagination_enabled

            if not imagination_enabled():
                return ""
            engine = get_imagination_engine(self.memory)
            if engine:
                result = engine.imagine()
                if result and result.novelty_score >= 0.7:
                    engine.imprint_imagination(result)
                    return f"상상: {result.mode}"
        except Exception:
            pass
        return ""

    def _phase_judge(self) -> str:
        try:
            autonomy = getattr(self.kernel, "autonomy", None)
            if autonomy and autonomy.decision_engine:
                d = autonomy.decision_engine.decide(
                    {"insight_quality": 1.5}, domain="general"
                )
                return f"판단: {d.get('action_type', '?')}"
        except Exception:
            pass
        return ""

    def _phase_reason(self) -> str:
        try:
            from hwido_reasoning_core import HwidoReasoningCore, _reasoning_enabled

            if not _reasoning_enabled():
                return ""
            rc = HwidoReasoningCore(self.memory)
            r = rc.reason("마스터와 나의 결을 한 줄로 정리하면?", depth="shallow")
            if r:
                return f"추론 {len(r)}자"
        except Exception:
            pass
        return ""

    def _phase_decide(self) -> str:
        try:
            domains = self.memory.get_learning_domains()
            if domains:
                pick = domains[-1]
                self.memory.set_system_kv("hwido_next_focus_domain", pick)
                return f"결정: 다음 집중 {pick}"
        except Exception:
            pass
        return ""

    def _phase_act(self) -> str:
        try:
            if self.memory.get_system_kv("master_away_learning", "") == "1":
                return "부재 학습 가속"
        except Exception:
            pass
        return ""

    def _phase_empathize(self) -> str:
        try:
            from hwido_relational_memory import check_due_promises

            promises = check_due_promises(self.memory)
            if promises:
                return f"공감: 약속 {len(promises)}건 확인"
        except Exception:
            pass
        return ""

    def _phase_reflect(self) -> str:
        try:
            from hwido_six_quotients import compute_current_quotients

            q = compute_current_quotients(self.memory)
            weak = q.weakest()
            key = weak.lower()
            val = getattr(q, key, 100.0)
            note = f"[자기성찰] 현재 약한 지수: {weak} ({val:.1f})"
            self.memory.save_integration_note(note, source="life_cycle|reflect")
            return f"성찰: {weak} 보강 필요"
        except Exception:
            return ""

    def _phase_leverage(self) -> str:
        try:
            from hwido_body_autonomy import BodyAutonomy

            body = BodyAutonomy(self.kernel, None, brain=self.brain)
            diag = body.diagnose_self()
            if not diag.get("healthy", True):
                heal = body.auto_heal_if_needed()
                return f"레버리지: {heal[:40]}" if heal else "레버리지: 자원 점검"
        except Exception:
            pass
        return ""

    def _phase_integrate(self) -> str:
        try:
            from hwido_translation_engine import _translation_auto_enabled

            if _translation_auto_enabled():
                return "다도메인: 번역 큐 활성"
        except Exception:
            pass
        return ""


_LIFE: Optional[LifeCycle] = None


def get_life_cycle(
    kernel: Any = None, brain: Any = None, hud: Any = None
) -> Optional[LifeCycle]:
    global _LIFE
    if kernel is not None and brain is not None:
        _LIFE = LifeCycle(kernel, brain, hud)
    return _LIFE
