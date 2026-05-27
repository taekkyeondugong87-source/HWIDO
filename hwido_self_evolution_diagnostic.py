"""hwido_self_evolution_diagnostic.py -- v44 self-diagnosis loop.

Every six hours the engine measures the six quotient profile, identifies the
weakest dimension, activates a targeted boost flag, and stores the trajectory
so long-running growth can be inspected from HUD/reporting tools.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional

logger = logging.getLogger("HwidoSelfEvolution")

_DIAGNOSTIC_INTERVAL_SEC = 6 * 3600
_WEAK_KEYS = ("iq", "eq", "aq", "cq", "mq", "fq")

_QUOTIENT_BOOST_ACTIONS = {
    "IQ": {
        "boost_kv": "hwido_iq_boost_active",
        "actions": [
            "추론 깊이 +1 (rich 모드 가중치 상향)",
            "reasoning_embodiment harvest 빈도 상향",
            "axiom 회수 최대치 +2",
        ],
    },
    "EQ": {
        "boost_kv": "hwido_eq_boost_active",
        "actions": [
            "emotional_resonance 가중치 상향",
            "episodic_memory 회수 우선",
            "DMN 감정 사고 빈도 상향",
        ],
    },
    "AQ": {
        "boost_kv": "hwido_aq_boost_active",
        "actions": [
            "역경/도전 시나리오 가설 학습 상향",
            "self_healing 빈도 상향",
        ],
    },
    "CQ": {
        "boost_kv": "hwido_cq_boost_active",
        "actions": [
            "한국어 번역 자기화 우선",
            "다영역 균형 학습 상향",
        ],
    },
    "MQ": {
        "boost_kv": "hwido_mq_boost_active",
        "actions": [
            "메타인지 모드 deep 강제",
            "자기 검증 강도 상향",
        ],
    },
    "FQ": {
        "boost_kv": "hwido_fq_boost_active",
        "actions": [
            "stock_embodiment harvest 빈도 상향",
            "computation_embodiment 검증 강도 상향",
        ],
    },
}


def _env_flag(*keys: str, default: str = "1") -> bool:
    for key in keys:
        raw = os.getenv(key, "").strip().lower()
        if not raw:
            continue
        return raw in ("1", "true", "yes", "on")
    return default.strip().lower() in ("1", "true", "yes", "on")


def self_evolution_enabled() -> bool:
    return _env_flag(
        "HWIDO_SELF_EVOLUTION_DIAG_ENABLED",
        "HWIDO_SELF_EVOLUTION_DIAG",
        default="1",
    )


@dataclass
class EvolutionDiagnostic:
    timestamp: float
    quotients: Dict[str, float]
    weakest: str
    strongest: str
    average: float
    boost_action: str
    delta_from_last: Dict[str, float]


class SelfEvolutionEngine:
    def __init__(self, memory_mgr: Any) -> None:
        self.memory = memory_mgr
        self._alive = False
        self._thread: Optional[threading.Thread] = None
        self._hud = None
        self._last_diagnostic_ts = 0.0
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.memory.db_path, timeout=10)

    def _ensure_schema(self) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS evolution_trajectory (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        iq REAL DEFAULT 0,
                        eq REAL DEFAULT 0,
                        aq REAL DEFAULT 0,
                        cq REAL DEFAULT 0,
                        mq REAL DEFAULT 0,
                        fq REAL DEFAULT 0,
                        average REAL DEFAULT 0,
                        weakest TEXT,
                        strongest TEXT,
                        boost_applied TEXT,
                        ts REAL NOT NULL
                    )"""
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_et_ts ON evolution_trajectory(ts)"
                )
                conn.commit()
        except Exception as exc:
            logger.debug("[SelfEvolution] schema: %s", exc)

    def _get_delta_from_last(self, current: Dict[str, float]) -> Dict[str, float]:
        delta: Dict[str, float] = {}
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT iq, eq, aq, cq, mq, fq FROM evolution_trajectory "
                    "ORDER BY id DESC LIMIT 1"
                ).fetchone()
            if row:
                previous = dict(zip(_WEAK_KEYS, row))
                for key in _WEAK_KEYS:
                    delta[key.upper()] = float(current.get(key, 0.0)) - float(
                        previous.get(key, 0.0)
                    )
        except Exception:
            pass
        return delta

    def _activate_boost(self, weakest: str) -> str:
        boost_info = _QUOTIENT_BOOST_ACTIONS.get(weakest, {})
        boost_kv = boost_info.get("boost_kv", "")
        actions = boost_info.get("actions", [])
        boost_action = "; ".join(actions[:2])

        if boost_kv:
            try:
                self.memory.set_system_kv(boost_kv, "1")
                self.memory.set_system_kv("hwido_current_weak_quotient", weakest)
            except Exception:
                pass
            os.environ[f"HWIDO_{weakest}_BOOST_RUNTIME"] = "1"

        for other_q, other_info in _QUOTIENT_BOOST_ACTIONS.items():
            if other_q == weakest:
                continue
            kv = other_info.get("boost_kv", "")
            if kv:
                try:
                    self.memory.set_system_kv(kv, "0")
                except Exception:
                    pass
            os.environ[f"HWIDO_{other_q}_BOOST_RUNTIME"] = "0"

        return boost_action

    def diagnose_and_boost(self) -> Optional[EvolutionDiagnostic]:
        try:
            from hwido_six_quotients import compute_current_quotients

            score = compute_current_quotients(self.memory)
            quotients = score.to_dict()
        except Exception as exc:
            logger.debug("[SelfEvolution] 6Q 계산: %s", exc)
            return None

        q_only = {key: float(quotients.get(key, 0.0)) for key in _WEAK_KEYS}
        weakest = min(q_only, key=q_only.get).upper()
        strongest = max(q_only, key=q_only.get).upper()
        average = sum(q_only.values()) / float(len(q_only))
        delta = self._get_delta_from_last(q_only)
        boost_action = self._activate_boost(weakest)

        try:
            with self._connect() as conn:
                conn.execute(
                    """INSERT INTO evolution_trajectory
                       (iq, eq, aq, cq, mq, fq, average, weakest, strongest, boost_applied, ts)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        q_only.get("iq", 0.0),
                        q_only.get("eq", 0.0),
                        q_only.get("aq", 0.0),
                        q_only.get("cq", 0.0),
                        q_only.get("mq", 0.0),
                        q_only.get("fq", 0.0),
                        average,
                        weakest,
                        strongest,
                        boost_action[:200],
                        time.time(),
                    ),
                )
                conn.commit()
        except Exception as exc:
            logger.debug("[SelfEvolution] trajectory store: %s", exc)

        self._last_diagnostic_ts = time.time()
        diag = EvolutionDiagnostic(
            timestamp=self._last_diagnostic_ts,
            quotients=q_only,
            weakest=weakest,
            strongest=strongest,
            average=average,
            boost_action=boost_action,
            delta_from_last=delta,
        )
        logger.info(
            "[SelfEvolution] 진단 완료 - 약점=%s(%.0f), 강점=%s(%.0f), 평균=%.0f",
            weakest,
            q_only[weakest.lower()],
            strongest,
            q_only[strongest.lower()],
            average,
        )
        return diag

    def get_trajectory_report(self, last_n: int = 10) -> str:
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """SELECT iq, eq, aq, cq, mq, fq, average, weakest, ts
                       FROM evolution_trajectory
                       ORDER BY id DESC LIMIT ?""",
                    (max(1, int(last_n)),),
                ).fetchall()
        except Exception:
            return "궤적 데이터 없음"

        if not rows:
            return "진화 궤적이 아직 누적되지 않았습니다."

        lines = [f"🌱 [진화 궤적 - 최근 {len(rows)}회 진단]", ""]
        lines.append(
            f"  {'시각':16s} {'IQ':>6s} {'EQ':>6s} {'AQ':>6s} "
            f"{'CQ':>6s} {'MQ':>6s} {'FQ':>6s} {'평균':>6s} 약점"
        )
        for row in rows:
            stamp = datetime.fromtimestamp(row[8]).strftime("%m-%d %H:%M")
            lines.append(
                f"  {stamp:16s} {row[0]:6.0f} {row[1]:6.0f} {row[2]:6.0f} "
                f"{row[3]:6.0f} {row[4]:6.0f} {row[5]:6.0f} {row[6]:6.0f} {row[7]}"
            )

        if len(rows) >= 2:
            trend = float(rows[0][6]) - float(rows[-1][6])
            label = "성장" if trend > 0 else "정체/하락" if trend < 0 else "안정"
            lines.append("")
            lines.append(f"  📈 평균 추세: {trend:+.1f} ({label})")

        return "\n".join(lines)

    def start_loop(self, hud=None) -> None:
        if self._alive or not self_evolution_enabled():
            return
        self._alive = True
        self._hud = hud
        self._thread = threading.Thread(
            target=self._evolution_loop, daemon=True, name="SelfEvolutionLoop"
        )
        self._thread.start()
        logger.info("[SelfEvolution] 자가 진화 루프 가동 (6시간 주기)")

    def stop_loop(self) -> None:
        self._alive = False

    def _sleep_with_stop(self, total_sec: float) -> bool:
        end_at = time.time() + max(0.0, total_sec)
        while self._alive and time.time() < end_at:
            time.sleep(min(5.0, max(0.0, end_at - time.time())))
        return self._alive

    def _evolution_loop(self) -> None:
        if not self._sleep_with_stop(600):
            return
        while self._alive:
            try:
                diag = self.diagnose_and_boost()
                if diag and self._hud is not None:
                    try:
                        self._hud.append_learning_log(
                            f"[v44 자가진화] 약점={diag.weakest}"
                            f"({diag.quotients[diag.weakest.lower()]:.0f})"
                            f" -> 보강: {diag.boost_action[:60]}"
                        )
                    except Exception:
                        pass
            except Exception as exc:
                logger.debug("[SelfEvolution] loop: %s", exc)
            if not self._sleep_with_stop(_DIAGNOSTIC_INTERVAL_SEC):
                return


_ENGINE: Optional[SelfEvolutionEngine] = None


def get_engine(memory_mgr: Any = None) -> Optional[SelfEvolutionEngine]:
    global _ENGINE
    if memory_mgr is not None and _ENGINE is None:
        _ENGINE = SelfEvolutionEngine(memory_mgr)
    return _ENGINE


def is_quotient_boost_active(quotient: str, memory_mgr: Any = None) -> bool:
    key = (quotient or "").strip().upper()
    if not key:
        return False
    if os.environ.get(f"HWIDO_{key}_BOOST_RUNTIME", "") == "1":
        return True
    if memory_mgr is not None:
        boost_kv = _QUOTIENT_BOOST_ACTIONS.get(key, {}).get("boost_kv", "")
        if boost_kv:
            try:
                return (memory_mgr.get_system_kv(boost_kv, "0") or "0").strip() == "1"
            except Exception:
                return False
    return False
