"""hwido_neural_nexus.py — v32.16 뇌격(Neural Nexus): 10대 인지 순환.

인간 뇌가 지시 없이도 뉴런망이 맥박하듯, 휘도 전체를 하나의 생명체처럼
멈추지 않고 성장시키는 얇은 오케스트레이션 레이어.

핵심 10+1 단계(마스터 키워드):
  학습 · 사고 · 추론 · 추리 · 판단 · 행동 · 자아생성 · 변화 · 진화 · 적용 · 재구축
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoNeuralNexus")

# (phase_key, 한글 라벨, brain_arch region)
COGNITIVE_PHASES: List[Tuple[str, str, str]] = [
    ("learn", "학습", "hippocampus"),
    ("think", "사고", "cerebrum"),
    ("infer", "추론", "cerebrum"),
    ("deduce", "추리", "cerebrum"),
    ("judge", "판단", "cerebrum"),
    ("act", "행동", "cerebellum"),
    ("self_gen", "자아생성", "brainstem"),
    ("change", "변화", "limbic"),
    ("evolve", "진화", "limbic"),
    ("apply", "적용", "hippocampus"),
    ("reconstruct", "재구축", "limbic"),
]


def nexus_enabled() -> bool:
    v = (os.getenv("HWIDO_NEURAL_NEXUS", "1") or "1").strip().lower()
    return v in ("1", "true", "yes", "on")


def heartbeat_sec() -> float:
    try:
        return max(12.0, float(os.getenv("HWIDO_NEURAL_HEARTBEAT_SEC", "30") or 30))
    except ValueError:
        return 30.0


def _arch_fire(region: str, event: str) -> None:
    try:
        from hwido_brain_architecture import fire

        fire(region, event)
    except Exception:
        pass


class NeuralNexus:
    """휘도 전체 인지 순환 — 기존 모듈을 끊지 않고 맥박만 조율."""

    def __init__(
        self,
        kernel: Any,
        brain: Any = None,
        sovereign_self: Any = None,
        hud: Any = None,
    ) -> None:
        self.kernel = kernel
        self.brain = brain
        self.self = sovereign_self
        self.hud = hud
        self.mm = kernel.memory_manager

    def _ensure_schema(self) -> None:
        try:
            conn = sqlite3.connect(self.mm.db_path, timeout=8)
            conn.execute(
                """CREATE TABLE IF NOT EXISTS neural_nexus_pulse (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    cycle_id INTEGER DEFAULT 0,
                    phase_key TEXT NOT NULL,
                    phase_label TEXT NOT NULL,
                    metric TEXT DEFAULT ''
                )"""
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug("[Nexus] schema: %s", e)

    def _bump_phase_index(self) -> int:
        try:
            raw = self.mm.get_system_kv("neural_phase_index", "0") or "0"
            idx = int(raw) + 1
        except (TypeError, ValueError):
            idx = 0
        self.mm.set_system_kv("neural_phase_index", str(idx))
        return idx

    def _log_pulse(
        self, cycle_id: int, phase_key: str, phase_label: str, metric: str = ""
    ) -> None:
        self._ensure_schema()
        try:
            conn = sqlite3.connect(self.mm.db_path, timeout=6)
            conn.execute(
                """INSERT INTO neural_nexus_pulse
                   (ts, cycle_id, phase_key, phase_label, metric)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    datetime.now(timezone.utc).isoformat(),
                    cycle_id,
                    phase_key,
                    phase_label,
                    (metric or "")[:240],
                ),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug("[Nexus] log: %s", e)
        self.mm.set_system_kv("neural_last_phase", phase_key)
        self.mm.set_system_kv("neural_last_phase_label", phase_label)

    def get_status_line(self) -> str:
        label = self.mm.get_system_kv("neural_last_phase_label", "") or "—"
        return f"뇌격:{label}"

    def run_micro_pulse(self, cycle_id: int = 0) -> str:
        """한 단계만 발화 — 지시 없이도 뉴런 맥박."""
        if not nexus_enabled():
            return ""
        idx = self._bump_phase_index()
        phase_key, phase_label, region = COGNITIVE_PHASES[idx % len(COGNITIVE_PHASES)]
        metric = self._run_phase(phase_key, cycle_id, light=True)
        _arch_fire(region, f"nexus_{phase_key}")
        self._log_pulse(cycle_id, phase_key, phase_label, metric)
        line = f"[뇌격·{phase_label}] {metric}" if metric else f"[뇌격·{phase_label}]"
        if self.hud is not None:
            try:
                self.hud.append_learning_log(line)
            except Exception:
                pass
        return line

    def run_full_circuit(self, cycle_id: int) -> Dict[str, str]:
        """자율 주기마다 10+1 단계를 한 바퀴 연결."""
        if not nexus_enabled():
            return {}
        out: Dict[str, str] = {}
        for phase_key, phase_label, region in COGNITIVE_PHASES:
            metric = self._run_phase(phase_key, cycle_id, light=False)
            out[phase_key] = metric
            _arch_fire(region, f"circuit_{phase_key}")
            self._log_pulse(cycle_id, phase_key, phase_label, metric)
        summary = "→".join(l[1] for l in COGNITIVE_PHASES[:6]) + "…"
        self.mm.set_system_kv("neural_last_circuit_ts", datetime.now(timezone.utc).isoformat())
        line = f"[뇌격·순환 #{cycle_id}] {summary}"
        logger.info(line)
        if self.hud is not None:
            try:
                self.hud.append_learning_log(line)
            except Exception:
                pass
        return out

    def _run_phase(self, key: str, cycle_id: int, light: bool = True) -> str:
        handlers = {
            "learn": self._phase_learn,
            "think": self._phase_think,
            "infer": self._phase_infer,
            "deduce": self._phase_deduce,
            "judge": self._phase_judge,
            "act": self._phase_act,
            "self_gen": self._phase_self_gen,
            "change": self._phase_change,
            "evolve": self._phase_evolve,
            "apply": self._phase_apply,
            "reconstruct": self._phase_reconstruct,
        }
        fn = handlers.get(key)
        if not fn:
            return ""
        try:
            return fn(cycle_id, light) or ""
        except Exception as e:
            logger.debug("[Nexus] %s: %s", key, e)
            return ""

    def _phase_learn(self, cycle_id: int, light: bool) -> str:
        try:
            conn = sqlite3.connect(self.mm.db_path, timeout=5)
            n = int(conn.execute("SELECT COUNT(*) FROM quantum_vector_docs").fetchone()[0])
            conn.close()
            return f"VDB {n}행"
        except Exception:
            return "기억 유지"

    def _phase_think(self, cycle_id: int, light: bool) -> str:
        if light and cycle_id % 5 != 0:
            return "사고 유지"
        try:
            note = f"[뇌격·사고] cycle={cycle_id} 통합 맥락 갱신"
            self.mm.save_integration_note(note[:200], source="neural_nexus")
            return "통합노트+1"
        except Exception:
            return "사고 유지"

    def _phase_infer(self, cycle_id: int, light: bool) -> str:
        if light:
            return "추론 대기"
        try:
            from hwido_reasoning_core import HwidoReasoningCore, _reasoning_enabled

            if not _reasoning_enabled():
                return "추론 OFF"
            rc = HwidoReasoningCore(self.mm)
            r = rc.reason("자율 주기에서 배운 것을 한 문장으로 연결")
            if r and len(r) > 40:
                return r[:60] + "…"
        except Exception:
            pass
        return "추론 펄스"

    def _phase_deduce(self, cycle_id: int, light: bool) -> str:
        try:
            from hwido_novelty_archive import pop_novelty_learning_batch

            batch = pop_novelty_learning_batch(self.mm, max_items=1)
            if batch:
                return (batch[0].get("topic") or "신규")[:40]
        except Exception:
            pass
        return "패턴 스캔"

    def _phase_judge(self, cycle_id: int, light: bool) -> str:
        try:
            if self.kernel.autonomy and self.kernel.autonomy.decision_engine:
                d = self.kernel.autonomy.decision_engine.decide(
                    {"insight_quality": 1.2}, domain="general"
                )
                return (d.get("action_type") or "SILENT")[:20]
        except Exception:
            pass
        return "판단 유지"

    def _phase_act(self, cycle_id: int, light: bool) -> str:
        try:
            from hwido_master_directive import master_away_learning_active

            if master_away_learning_active(self.mm):
                return "부재학습 가속"
        except Exception:
            pass
        return "행동 준비"

    def _phase_self_gen(self, cycle_id: int, light: bool) -> str:
        if self.self is not None:
            try:
                self.self.heartbeat("neural_nexus")
                st = self.self.get_status()
                return f"심박 {st.get('heartbeat', '')}"
            except Exception:
                pass
        return "자아 유지"

    def _phase_change(self, cycle_id: int, light: bool) -> str:
        if not light and cycle_id % 50 == 0:
            try:
                from hwido_persona import decay_unused_traits

                decay_unused_traits(self.mm)
                return "페르소나 감쇠"
            except Exception:
                pass
        return "미세 조정"

    def _phase_evolve(self, cycle_id: int, light: bool) -> str:
        try:
            ego = self.mm.get_latest_ego_state()
            cu = min(100.0, float(ego.get("curiosity", 0)) + 0.05)
            self.mm.save_ego_state(cu, ego.get("resilience", 0), ego.get("optimization", 0))
            return f"φ호기심 {cu:.1f}"
        except Exception:
            return "진화 유지"

    def _phase_apply(self, cycle_id: int, light: bool) -> str:
        if light:
            return "적용 대기"
        try:
            from hwido_learning_cycle import run_periodic_memory_integration

            msg = run_periodic_memory_integration(self.mm, cycle_id)
            return (msg or "통합")[:50]
        except Exception:
            return "적용 유지"

    def _phase_reconstruct(self, cycle_id: int, light: bool) -> str:
        try:
            if self.kernel.autonomy and self.kernel.autonomy.pipeline:
                raw = self.mm.get_system_kv("neural_last_phase_label", "자율") or "자율"
                out = self.kernel.autonomy.pipeline.run_full_pipeline(
                    f"[재구축] {raw} cycle {cycle_id}", source="nexus"
                )
                lev = (out.get("final_output") or {}).get("time_leverage", 0)
                return f"재구축 L={lev}"
        except Exception:
            pass
        return "재구축 OK"
