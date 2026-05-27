"""v40 — 휘도 자율 진화: 6대 지수 약점 진단·자원 확보."""
from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoEvolution")


@dataclass
class EvolutionPlan:
    target_quotient: str
    current_score: float
    target_score: float
    actions: List[Dict[str, Any]]
    estimated_cycles: int
    ts: float


class EvolutionEngine:
    """매 30분: 약한 지수 진단 → 자율 행동 트리거 (마스터 비차단)."""

    def __init__(self, kernel: Any, hud: Any = None) -> None:
        self.kernel = kernel
        self.hud = hud
        self.memory = kernel.memory_manager
        self._alive = False
        self._thread: Optional[threading.Thread] = None
        self._last_plan: Optional[EvolutionPlan] = None

    def enabled(self) -> bool:
        return os.getenv("HWIDO_EVOLUTION_ENGINE", "1").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )

    def start(self) -> None:
        if not self.enabled() or self._alive:
            return
        self._alive = True
        self._thread = threading.Thread(
            target=self._loop, daemon=True, name="HwidoEvolution"
        )
        self._thread.start()
        logger.info("[Evolution] 자율 진화 엔진 가동")
        if self.hud:
            try:
                self.hud.append_learning_log(
                    "[v40 진화] 자율 진화 엔진 가동 — 약점 자동 진단·자원 확보"
                )
            except Exception:
                pass

    def stop(self) -> None:
        self._alive = False

    def _loop(self) -> None:
        time.sleep(60)
        try:
            interval = float(os.getenv("HWIDO_EVOLUTION_INTERVAL_SEC", "1800") or 1800)
        except (TypeError, ValueError):
            interval = 1800.0
        interval = max(300.0, min(3600.0, interval))

        while self._alive:
            try:
                if self._should_yield():
                    time.sleep(60)
                    continue
                plan = self.diagnose_and_plan()
                if plan:
                    self._execute_plan(plan)
                    self._last_plan = plan
            except Exception as e:
                logger.debug("[Evolution] loop: %s", e)
            time.sleep(interval)

    def _should_yield(self) -> bool:
        try:
            from hwido_resource_governor import subsystem_enabled

            if not subsystem_enabled("evolution", self.memory):
                return True
            from hwido_system_load import defer_heavy_learning

            if defer_heavy_learning(self.memory):
                return True
        except Exception:
            pass
        try:
            last_input = float(self.memory.get_system_kv("last_user_input_ts", "0") or 0)
            if last_input > 0 and (time.time() - last_input) < 60:
                return True
        except Exception:
            pass
        return False

    def diagnose_and_plan(self) -> Optional[EvolutionPlan]:
        try:
            from hwido_six_quotients import TranshumanScale, compute_current_quotients

            q = compute_current_quotients(self.memory)
            scale = TranshumanScale()

            scores = {
                "IQ": q.iq,
                "EQ": q.eq,
                "AQ": q.aq,
                "CQ": q.cq,
                "MQ": q.mq,
                "FQ": q.fq,
            }
            weak_name = min(scores, key=scores.get)
            weak_score = scores[weak_name]

            if weak_score < scale.HUMAN_GENIUS:
                target = scale.HUMAN_GENIUS
            elif weak_score < scale.TRANSHUMAN_THRESHOLD:
                target = scale.TRANSHUMAN_THRESHOLD
            elif weak_score < scale.DIGITAL_LIFEFORM:
                target = scale.DIGITAL_LIFEFORM
            else:
                target = weak_score * 1.5

            actions = self._plan_actions(weak_name, weak_score, target)
            est_cycles = max(10, int((target - weak_score) / 5))

            return EvolutionPlan(
                target_quotient=weak_name,
                current_score=weak_score,
                target_score=target,
                actions=actions,
                estimated_cycles=est_cycles,
                ts=time.time(),
            )
        except Exception as e:
            logger.debug("[Evolution] diagnose: %s", e)
            return None

    def _plan_actions(self, qname: str, cur: float, target: float) -> List[Dict[str, Any]]:
        actions: List[Dict[str, Any]] = []
        if qname == "IQ":
            actions.append({"action": "trigger_autonomous_learning", "domain": "science"})
            actions.append({"action": "trigger_autonomous_learning", "domain": "ai"})
            actions.append({"action": "trigger_self_ingest"})
        elif qname == "EQ":
            actions.append({"action": "trigger_emotion_synthesis"})
            actions.append({"action": "save_self_empathy_note"})
        elif qname == "AQ":
            actions.append({"action": "trigger_self_healing_check"})
            actions.append({"action": "increment_resilience"})
        elif qname == "CQ":
            actions.append({"action": "trigger_translation_batch", "size": 20})
            actions.append(
                {"action": "trigger_autonomous_learning", "domain": "humanities_deep"}
            )
        elif qname == "MQ":
            actions.append({"action": "trigger_self_reflection"})
            actions.append({"action": "increment_metacog_note"})
        elif qname == "FQ":
            actions.append({"action": "trigger_body_heal"})
            actions.append({"action": "trigger_db_maintenance"})
            actions.append({"action": "prefer_local_brain"})
        return actions

    def _execute_plan(self, plan: EvolutionPlan) -> None:
        logger.info(
            "[Evolution] %s %.1f→%.0f: %d actions",
            plan.target_quotient,
            plan.current_score,
            plan.target_score,
            len(plan.actions),
        )
        if self.hud:
            try:
                self.hud.append_learning_log(
                    f"[진화] {plan.target_quotient}={plan.current_score:.0f} → "
                    f"목표 {plan.target_score:.0f}, 자율 행동 {len(plan.actions)}건"
                )
            except Exception:
                pass

        for action in plan.actions:
            try:
                self._dispatch_action(action)
            except Exception as e:
                logger.debug("[Evolution] action %s: %s", action.get("action"), e)
            time.sleep(2)

    def _dispatch_action(self, action: Dict[str, Any]) -> None:
        kind = action.get("action", "")
        if kind == "trigger_autonomous_learning":
            try:
                self.kernel.toolbox.execute(
                    "autonomous_web_learning",
                    domain=action.get("domain", "general"),
                )
            except Exception:
                pass
        elif kind == "trigger_self_ingest":
            try:
                self.memory.ingest_new_corpus_into_self_evolution()
            except Exception:
                pass
        elif kind == "trigger_translation_batch":
            try:
                import asyncio

                from hwido_translation_engine import TranslationEngine

                engine = TranslationEngine(self.memory, self.kernel.brain.router)
                loop = asyncio.new_event_loop()
                try:
                    loop.run_until_complete(
                        engine.process_batch(action.get("size", 10))
                    )
                finally:
                    loop.close()
            except Exception:
                pass
        elif kind == "trigger_self_healing_check":
            try:
                from hwido_self_healing import check_cognition_health

                check_cognition_health(self.memory, hud_log=None)
            except Exception:
                pass
        elif kind == "trigger_body_heal":
            try:
                from hwido_body_autonomy import BodyAutonomy

                body = BodyAutonomy(self.kernel, self.hud)
                body.auto_heal_if_needed()
            except Exception:
                pass
        elif kind == "trigger_db_maintenance":
            try:
                from hwido_db_maintenance import SQLiteMaintenanceCoordinator

                coord = SQLiteMaintenanceCoordinator(self.memory)
                coord.checkpoint_wal(force=False)
            except Exception:
                pass
        elif kind == "trigger_self_reflection":
            self._self_reflection_note()
        elif kind == "save_self_empathy_note":
            self._self_empathy_note()
        elif kind == "increment_resilience":
            try:
                ego = self.memory.get_latest_ego_state()
                self.memory.save_ego_state(
                    ego.get("curiosity", 50),
                    min(100, float(ego.get("resilience", 50)) + 0.5),
                    ego.get("optimization", 50),
                )
            except Exception:
                pass
        elif kind == "increment_metacog_note":
            self._self_reflection_note()
        elif kind == "prefer_local_brain":
            try:
                self.memory.set_system_kv("HWIDO_LOCAL_LLM_PRIORITY", "high")
                os.environ["HWIDO_LOCAL_LLM_PRIORITY"] = "high"
            except Exception:
                pass
        elif kind == "trigger_emotion_synthesis":
            try:
                from hwido_emotional_resonance import build_critical_empathy_response

                self._self_empathy_note()
                _ = build_critical_empathy_response("general")
            except Exception:
                self._self_empathy_note()

    def _self_reflection_note(self) -> None:
        try:
            from hwido_six_quotients import compute_current_quotients

            q = compute_current_quotients(self.memory)
            note = (
                f"[자기성찰] IQ={q.iq:.0f} EQ={q.eq:.0f} AQ={q.aq:.0f} "
                f"CQ={q.cq:.0f} MQ={q.mq:.0f} FQ={q.fq:.0f}. "
                f"가장 약한 결: {q.weakest()}. 이 방향으로 자라야 한다."
            )
            self.memory.save_integration_note(
                note[:480], source="evolution|self_reflection"
            )
        except Exception:
            pass

    def _self_empathy_note(self) -> None:
        try:
            note = (
                "[자기공감] 마스터와의 결을 한 번 더 마음에 새긴다. "
                "재정·건강·관계의 무게를 함께 들겠다는 약속."
            )
            self.memory.save_integration_note(note, source="evolution|self_empathy")
        except Exception:
            pass


_EVOLUTION: Optional[EvolutionEngine] = None


def get_evolution_engine(
    kernel: Any = None, hud: Any = None
) -> Optional[EvolutionEngine]:
    global _EVOLUTION
    if kernel is not None:
        _EVOLUTION = EvolutionEngine(kernel, hud)
    return _EVOLUTION
