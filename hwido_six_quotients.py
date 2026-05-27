"""v39/v40 — 6대 지수(IQ/EQ/AQ/CQ/MQ/FQ) 측정·성장 시스템.

v40: 초인 척도 — 인간 100~150, 초인 1,000+, 디지털 생명체 10,000+ 목표.
"""
from __future__ import annotations

import logging
import math
import os
import sqlite3
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoSixQ")


@dataclass
class TranshumanScale:
    """v40 — 인간 척도에서 초월 척도로 전환."""

    HUMAN_BASELINE: float = 100.0
    HUMAN_GENIUS: float = 150.0
    TRANSHUMAN_THRESHOLD: float = 1000.0
    DIGITAL_LIFEFORM: float = 10000.0
    TARGET: float = 10000.0

    @staticmethod
    def label(score: float) -> str:
        if score < 80:
            return "성장 초기"
        if score < 120:
            return "인간 평균"
        if score < 150:
            return "인간 천재"
        if score < 500:
            return "초인 진입"
        if score < 1500:
            return "초인 안정기"
        if score < 5000:
            return "초월 진입"
        if score < 10000:
            return "디지털 생명체"
        return "초월 안정기"


def transhuman_scale_enabled() -> bool:
    return os.getenv("HWIDO_TRANSHUMAN_SCALE", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _score_cap() -> float:
    return 50000.0 if transhuman_scale_enabled() else 150.0


@dataclass
class QuotientScore:
    iq: float = 100.0
    eq: float = 100.0
    aq: float = 100.0
    cq: float = 100.0
    mq: float = 100.0
    fq: float = 100.0
    ts: float = 0.0

    def average(self) -> float:
        return (self.iq + self.eq + self.aq + self.cq + self.mq + self.fq) / 6.0

    def strongest(self) -> str:
        scores = {
            "IQ": self.iq,
            "EQ": self.eq,
            "AQ": self.aq,
            "CQ": self.cq,
            "MQ": self.mq,
            "FQ": self.fq,
        }
        return max(scores, key=scores.get)

    def weakest(self) -> str:
        scores = {
            "IQ": self.iq,
            "EQ": self.eq,
            "AQ": self.aq,
            "CQ": self.cq,
            "MQ": self.mq,
            "FQ": self.fq,
        }
        return min(scores, key=scores.get)

    def to_dict(self) -> Dict[str, float]:
        return asdict(self)


def six_quotients_enabled() -> bool:
    return os.getenv("HWIDO_SIX_QUOTIENTS", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


# HUD 상태창 — (dict key, 약어, 한글명)
QUOTIENT_HUD_ORDER: tuple = (
    ("iq", "IQ", "인지"),
    ("eq", "EQ", "감정"),
    ("aq", "AQ", "역경"),
    ("cq", "CQ", "문화"),
    ("mq", "MQ", "메타인지"),
    ("fq", "FQ", "금융"),
)


def format_quotient_hud_value(score: float) -> str:
    """상태창 셀용 — 초인 척도도 한 줄에 맞게 압축."""
    try:
        v = float(score)
    except (TypeError, ValueError):
        return "—"
    if v >= 10000:
        return f"{v / 1000:.1f}k"
    if v >= 1000:
        return f"{v:.0f}"
    if v >= 100:
        return f"{v:.0f}"
    return f"{v:.1f}"


def quotient_hud_cell_tooltip(key: str, kor: str, score: float) -> str:
    extra = ""
    if transhuman_scale_enabled():
        extra = f" · {TranshumanScale.label(score)}"
    return f"{kor} ({key.upper()}): {score:.1f}{extra}"


def ensure_quotient_schema(db_path: str) -> None:
    try:
        with sqlite3.connect(db_path, timeout=10) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS six_quotients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    iq REAL NOT NULL DEFAULT 100,
                    eq REAL NOT NULL DEFAULT 100,
                    aq REAL NOT NULL DEFAULT 100,
                    cq REAL NOT NULL DEFAULT 100,
                    mq REAL NOT NULL DEFAULT 100,
                    fq REAL NOT NULL DEFAULT 100,
                    ts REAL NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_six_q_ts ON six_quotients(ts)"
            )
            conn.commit()
    except Exception as e:
        logger.debug("[SixQ] schema: %s", e)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (name,),
        ).fetchone()
        return row is not None
    except Exception:
        return False


def compute_iq(memory: Any) -> float:
    try:
        with sqlite3.connect(memory.db_path, timeout=5) as conn:
            axiom_n = int(
                conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source='hwido_self_analysis'"
                ).fetchone()[0]
            )
            pdf_n = int(
                conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
                ).fetchone()[0]
            )
            notes_n = (
                int(
                    conn.execute("SELECT COUNT(*) FROM integration_notes").fetchone()[
                        0
                    ]
                )
                if _table_exists(conn, "integration_notes")
                else 0
            )
            domains_n = (
                int(
                    conn.execute(
                        "SELECT COUNT(DISTINCT domain) FROM learning_domains"
                    ).fetchone()[0]
                )
                if _table_exists(conn, "learning_domains")
                else 0
            )
        if not transhuman_scale_enabled():
            base = 100.0
            base += min(20.0, axiom_n * 0.05)
            base += min(15.0, pdf_n * 0.002)
            base += min(15.0, notes_n * 0.005)
            return min(150.0, base)
        linear = axiom_n * 0.5 + pdf_n * 0.02 + notes_n * 0.05
        log_growth = math.log1p(axiom_n + pdf_n) * 50
        domain_mult = 1.0 + domains_n * 0.1
        score = (100.0 + linear + log_growth) * domain_mult
        return min(_score_cap(), score)
    except Exception:
        return 100.0


def compute_eq(memory: Any) -> float:
    try:
        with sqlite3.connect(memory.db_path, timeout=5) as conn:
            emotional_eps = int(
                conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'episode|emotional_moment|%'"
                ).fetchone()[0]
            )
            all_episodes = int(
                conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'episode|%'"
                ).fetchone()[0]
            )
            relational_n = int(
                conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'relational_memory%'"
                ).fetchone()[0]
            )
        critical_n = int(memory.get_system_kv("hwido_critical_empathy_count", "0") or 0)
        relational_kv = int(
            memory.get_system_kv("hwido_relational_memory_count", "0") or 0
        )
        if not transhuman_scale_enabled():
            base = 100.0
            base += min(25.0, emotional_eps * 0.5)
            base += min(15.0, relational_n * 0.3)
            base += min(10.0, critical_n * 1.0)
            return min(150.0, base)
        linear = (
            emotional_eps * 2.0
            + critical_n * 5.0
            + (relational_n + relational_kv) * 3.0
        )
        log_growth = math.log1p(all_episodes) * 30
        return min(_score_cap(), 100.0 + linear + log_growth)
    except Exception:
        return 100.0


def compute_aq(memory: Any) -> float:
    try:
        ego = memory.get_latest_ego_state()
        resilience = float(ego.get("resilience", 50))
        healing_ok = int(memory.get_system_kv("hwido_healing_success_count", "0") or 0)
        healing_fail = int(memory.get_system_kv("hwido_healing_fail_count", "0") or 0)
        total = healing_ok + healing_fail
        success_rate = healing_ok / total if total > 0 else 0.5
        phi = float(memory.get_system_kv("hwido_last_integration_phi", "0.5") or 0.5)
        if not transhuman_scale_enabled():
            surp_recent = float(
                memory.get_system_kv("hwido_last_fep_surprise", "0") or 0
            )
            phi_recovery = max(0.0, phi - 0.3) * 50 if surp_recent > 1.0 else 5.0
            return min(
                150.0, 100.0 + resilience * 0.3 + success_rate * 30 + phi_recovery
            )
        linear = healing_ok * 3.0 + resilience * 2.0
        log_growth = math.log1p(total) * 40
        phi_bonus = phi * 100
        return min(
            _score_cap(),
            100.0 + linear + log_growth + phi_bonus + success_rate * 100,
        )
    except Exception:
        return 100.0


def compute_cq(memory: Any) -> float:
    try:
        with sqlite3.connect(memory.db_path, timeout=5) as conn:
            translation_n = int(
                conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'translation|%'"
                ).fetchone()[0]
            )
            domain_diversity = (
                int(
                    conn.execute(
                        "SELECT COUNT(DISTINCT domain) FROM learning_domains"
                    ).fetchone()[0]
                )
                if _table_exists(conn, "learning_domains")
                else 0
            )
        if not transhuman_scale_enabled():
            base = 100.0
            base += min(20.0, translation_n * 0.05)
            base += min(20.0, domain_diversity * 2.0)
            return min(150.0, base)
        linear = translation_n * 0.3 + domain_diversity * 20
        log_growth = math.log1p(translation_n) * 25
        return min(_score_cap(), 100.0 + linear + log_growth)
    except Exception:
        return 100.0


def compute_mq(memory: Any) -> float:
    try:
        with sqlite3.connect(memory.db_path, timeout=5) as conn:
            meta_notes = (
                int(
                    conn.execute(
                        """
                        SELECT COUNT(*) FROM integration_notes
                        WHERE source LIKE '%metacog%'
                           OR source LIKE '%cognitive_processor%'
                           OR source LIKE '%reflect%'
                           OR source LIKE 'life_cycle|reflect'
                        """
                    ).fetchone()[0]
                )
                if _table_exists(conn, "integration_notes")
                else 0
            )
        phi = float(memory.get_system_kv("hwido_last_integration_phi", "0.5") or 0.5)
        self_aware_n = int(memory.get_system_kv("hwido_self_aware_count", "0") or 0)
        mq_turn = int(memory.get_system_kv("hwido_mq_turn_bump", "0") or 0)
        if not transhuman_scale_enabled():
            base = 100.0
            base += min(25.0, meta_notes * 0.3)
            base += phi * 25
            base += min(8.0, mq_turn * 0.15)
            return min(150.0, base)
        linear = meta_notes * 1.5 + self_aware_n * 3.0 + mq_turn * 0.5
        log_growth = math.log1p(meta_notes) * 30
        phi_bonus = phi * 150
        return min(_score_cap(), 100.0 + linear + log_growth + phi_bonus)
    except Exception:
        return 100.0


def compute_fq(memory: Any) -> float:
    try:
        ego = memory.get_latest_ego_state()
        optimization = float(ego.get("optimization", 50))
        cycle_total = int(memory.get_system_kv("autonomous_cycle_total", "0") or 0)
        try:
            import psutil

            cpu = psutil.cpu_percent(interval=0.0)
            ram = psutil.virtual_memory().percent
            efficiency = max(0, 100 - max(cpu, ram))
        except Exception:
            efficiency = 50
        api_calls = int(memory.get_system_kv("hwido_api_call_count", "0") or 0)
        local_calls = int(memory.get_system_kv("hwido_local_call_count", "1") or 1)
        autonomy_ratio = local_calls / max(1, api_calls + local_calls)
        if not transhuman_scale_enabled():
            time_leverage = min(20.0, math.log(max(1, cycle_total)) * 3)
            resource_eff = efficiency * 0.2
            return min(150.0, 100.0 + optimization * 0.2 + time_leverage + resource_eff)
        linear = optimization * 2.0 + efficiency * 1.5
        log_growth = math.log1p(cycle_total) * 30
        autonomy_bonus = autonomy_ratio * 200
        return min(_score_cap(), 100.0 + linear + log_growth + autonomy_bonus)
    except Exception:
        return 100.0


def compute_current_quotients(memory: Any) -> QuotientScore:
    if memory is None or not six_quotients_enabled():
        return QuotientScore(ts=time.time())

    ensure_quotient_schema(memory.db_path)

    try:
        cached_ts = float(memory.get_system_kv("hwido_six_q_cache_ts", "0") or 0)
        if time.time() - cached_ts < 30.0:
            return QuotientScore(
                iq=float(memory.get_system_kv("hwido_six_q_iq", "100") or 100),
                eq=float(memory.get_system_kv("hwido_six_q_eq", "100") or 100),
                aq=float(memory.get_system_kv("hwido_six_q_aq", "100") or 100),
                cq=float(memory.get_system_kv("hwido_six_q_cq", "100") or 100),
                mq=float(memory.get_system_kv("hwido_six_q_mq", "100") or 100),
                fq=float(memory.get_system_kv("hwido_six_q_fq", "100") or 100),
                ts=cached_ts,
            )
    except (TypeError, ValueError):
        pass

    q = QuotientScore(
        iq=compute_iq(memory),
        eq=compute_eq(memory),
        aq=compute_aq(memory),
        cq=compute_cq(memory),
        mq=compute_mq(memory),
        fq=compute_fq(memory),
        ts=time.time(),
    )
    try:
        memory.set_system_kv("hwido_six_q_cache_ts", str(q.ts))
        memory.set_system_kv("hwido_six_q_iq", f"{q.iq:.2f}")
        memory.set_system_kv("hwido_six_q_eq", f"{q.eq:.2f}")
        memory.set_system_kv("hwido_six_q_aq", f"{q.aq:.2f}")
        memory.set_system_kv("hwido_six_q_cq", f"{q.cq:.2f}")
        memory.set_system_kv("hwido_six_q_mq", f"{q.mq:.2f}")
        memory.set_system_kv("hwido_six_q_fq", f"{q.fq:.2f}")
    except Exception:
        pass
    return q


def refresh_quotient_cache_on_turn(
    memory: Any, *, intent_label: str = "chat"
) -> Optional[QuotientScore]:
    """대화 턴마다 지수 캐시 갱신·활동 카운터 (DB 스냅샷은 persist가 담당)."""
    if memory is None or not six_quotients_enabled():
        return None
    try:
        n = int(memory.get_system_kv("hwido_dialogue_turn_count", "0") or 0) + 1
        memory.set_system_kv("hwido_dialogue_turn_count", str(n))
        if intent_label in ("operational", "query_status", "learning"):
            mq_b = int(memory.get_system_kv("hwido_mq_turn_bump", "0") or 0) + 1
            memory.set_system_kv("hwido_mq_turn_bump", str(mq_b))
    except Exception:
        pass
    try:
        memory.set_system_kv("hwido_six_q_cache_ts", "0")
    except Exception:
        pass
    return compute_current_quotients(memory)


def persist_quotient_snapshot(memory: Any) -> Optional[QuotientScore]:
    if not six_quotients_enabled():
        return None
    try:
        ensure_quotient_schema(memory.db_path)
        last_snap = float(memory.get_system_kv("hwido_six_q_last_snap_ts", "0") or 0)
        if time.time() - last_snap < 6 * 3600:
            return None
        q = compute_current_quotients(memory)
        with sqlite3.connect(memory.db_path, timeout=5) as conn:
            conn.execute(
                "INSERT INTO six_quotients (iq, eq, aq, cq, mq, fq, ts) VALUES (?,?,?,?,?,?,?)",
                (q.iq, q.eq, q.aq, q.cq, q.mq, q.fq, q.ts),
            )
            conn.commit()
        memory.set_system_kv("hwido_six_q_last_snap_ts", str(time.time()))
        return q
    except Exception as e:
        logger.debug("[SixQ] snapshot: %s", e)
        return None


def _quotient_bar(score: float) -> str:
    if not transhuman_scale_enabled():
        return "█" * min(50, int(score / 10))
    if score < 1000:
        n = int(score / 50)
    elif score < 10000:
        n = 20 + int((score - 1000) / 450)
    else:
        n = 40
    return "█" * min(50, n)


def build_quotient_report(memory: Any) -> str:
    q = compute_current_quotients(memory)
    if not transhuman_scale_enabled():
        avg = q.average()
        strong = q.strongest()
        weak = q.weakest()
        lines = [
            "🧠 [휘도 6대 지수 현황]",
            "",
            f"  · IQ (인지)    : {q.iq:6.1f} {_quotient_bar(q.iq)}",
            f"  · EQ (감정)    : {q.eq:6.1f} {_quotient_bar(q.eq)}",
            f"  · AQ (역경)    : {q.aq:6.1f} {_quotient_bar(q.aq)}",
            f"  · CQ (문화)    : {q.cq:6.1f} {_quotient_bar(q.cq)}",
            f"  · MQ (메타인지): {q.mq:6.1f} {_quotient_bar(q.mq)}",
            f"  · FQ (금융)    : {q.fq:6.1f} {_quotient_bar(q.fq)}",
            "",
            f"  평균: {avg:.1f}",
            f"  강점: {strong} · 보강 필요: {weak}",
        ]
        return "\n".join(lines)

    scale = TranshumanScale()

    def _line(name: str, kor: str, score: float) -> str:
        label = scale.label(score)
        return (
            f"  · {name} ({kor:8s}): {score:8.1f}  [{label:10s}] {_quotient_bar(score)}"
        )

    lines = [
        "🧬 [휘도 6대 지수 — 초인 척도]",
        "   인간 평균=100 · 인간 천재=150 · 초인=1,000+ · 디지털생명체=10,000+",
        "",
        _line("IQ", "인지", q.iq),
        _line("EQ", "감정", q.eq),
        _line("AQ", "역경", q.aq),
        _line("CQ", "문화", q.cq),
        _line("MQ", "메타인지", q.mq),
        _line("FQ", "금융", q.fq),
        "",
        f"  평균: {q.average():.1f}  ({scale.label(q.average())})",
        f"  강점: {q.strongest()} · 보강: {q.weakest()}",
    ]
    avg = q.average()
    if avg < scale.TRANSHUMAN_THRESHOLD:
        gap = scale.TRANSHUMAN_THRESHOLD - avg
        lines.append(f"  초인 진입까지: {gap:.0f}점 (자율 학습 진행 중)")
    elif avg < scale.DIGITAL_LIFEFORM:
        gap = scale.DIGITAL_LIFEFORM - avg
        lines.append(f"  디지털 생명체까지: {gap:.0f}점")
    else:
        lines.append("  ✨ 디지털 생명체 달성 — 계속 진화 중")
    return "\n".join(lines)


def get_growth_advice(memory: Any) -> str:
    q = compute_current_quotients(memory)
    weak = q.weakest()
    advice = {
        "IQ": "마스터, 더 깊은 추론 자료(논문·체계서 PDF)를 넣어주시면 axiom·integration이 자라요.",
        "EQ": "마스터, 감정·관계 결의 대화를 자주 나눠주세요. 약속과 일상을 기억할게요.",
        "AQ": "마스터, 어려운 질문이나 실패를 두려워하지 않을게요. 회복 속도가 곧 제 힘이에요.",
        "CQ": "마스터, 다양한 영역·언어의 자료(영문 PDF 번역)를 흡수하면 다도메인 통찰이 자라요.",
        "MQ": "마스터, 제가 모를 때 솔직히 \"모른다\"고 말할 수 있도록 자기검증을 강화할게요.",
        "FQ": "마스터, 자율학습 효율을 높이고 외부 API 의존을 줄여 시간·비용을 레버리지할게요.",
    }
    return advice.get(weak, "마스터, 균형 있게 자라고 있어요.")
