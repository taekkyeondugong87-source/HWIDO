"""hwido_free_energy.py — v31.0 Active Inference + Free Energy (FEP)."""
from __future__ import annotations

import json
import logging
import math
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoFreeEnergy")

INTENT_LABELS: Tuple[str, ...] = (
    "greeting",
    "question",
    "command",
    "learning",
    "dialogue",
)

UNIFORM_PRIOR: Dict[str, float] = {k: 1.0 / len(INTENT_LABELS) for k in INTENT_LABELS}
LAPLACE_ALPHA = 1.0  # P(x)=(count+α)/(N+α·K) — 빈 코퍼스 시 log(0) 방지
MAX_SURPRISE_NATS = 8.0  # HUD 알람 오작동 방지 상한


def _env_on() -> bool:
    return (os.getenv("HWIDO_FREE_ENERGY", "0") or "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _proactive_threshold() -> float:
    try:
        return float(os.getenv("HWIDO_PROACTIVE_THRESHOLD", "0.3") or "0.3")
    except (TypeError, ValueError):
        return 0.3


def _proactive_cooldown_sec() -> float:
    try:
        return max(60.0, float(os.getenv("HWIDO_PROACTIVE_COOLDOWN_SEC", "300") or "300"))
    except (TypeError, ValueError):
        return 300.0


def _surprise_window_hours() -> float:
    try:
        return max(1.0, float(os.getenv("HWIDO_SURPRISE_WINDOW_HOURS", "24") or "24"))
    except (TypeError, ValueError):
        return 24.0


def _surprise_alarm_threshold() -> float:
    try:
        return float(os.getenv("HWIDO_SURPRISE_ALARM_THRESHOLD", "1.8") or "1.8")
    except (TypeError, ValueError):
        return 1.8


def _proactive_high_threshold() -> float:
    try:
        return float(os.getenv("HWIDO_PROACTIVE_HIGH_THRESHOLD", "0.7") or "0.7")
    except (TypeError, ValueError):
        return 0.7


def _fep_ema_alpha() -> float:
    try:
        return max(0.01, min(0.5, float(os.getenv("HWIDO_FEP_EMA_ALPHA", "0.15") or "0.15")))
    except (TypeError, ValueError):
        return 0.15


def laplace_distribution(counts: Dict[str, float], alpha: float = LAPLACE_ALPHA) -> Dict[str, float]:
    """라플라스 스무딩 — 초기·희소 코퍼스에서 0 확률 방지."""
    k = len(INTENT_LABELS)
    n = sum(max(0.0, float(counts.get(lbl, 0.0))) for lbl in INTENT_LABELS)
    denom = n + alpha * k
    if denom <= 0:
        return dict(UNIFORM_PRIOR)
    return {lbl: (max(0.0, float(counts.get(lbl, 0.0))) + alpha) / denom for lbl in INTENT_LABELS}


def precision_zone_label(prec: float) -> str:
    low, high = _proactive_threshold(), _proactive_high_threshold()
    if prec < low:
        return f"능동 발화 (precision < {low:.2f})"
    if prec > high:
        return f"고확신 침묵 (precision > {high:.2f})"
    return f"중간 구간 - 기본 응답만 ({low:.2f} <= precision <= {high:.2f})"


def classify_master_intent_label(text: str) -> str:
    """관측 의도 라벨 (brain._classify_master_intent 와 동일 규칙)."""
    u = (text or "").strip()[:200]
    if not u:
        return "dialogue"
    if re.search(r"(안녕|하이|반가|고마워|감사)", u, re.I):
        return "greeting"
    if re.search(r"(학습|공부|자율|pdf|자료|코퍼스)", u, re.I):
        return "learning"
    if re.search(r"(다운로드|보고|실행|해줘|명령|켜|열어|띄워)", u, re.I):
        return "command"
    if "?" in u or re.search(
        r"(뭐|왜|어떻|설명|말해|알려|궁금|뭐지|뭐임|어떡|되는지)", u, re.I
    ):
        return "question"
    return "dialogue"


def ensure_belief_schema(db_path: str) -> None:
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS belief_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                precision REAL NOT NULL DEFAULT 0.5,
                ts TEXT NOT NULL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS fep_surprise_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                surprise REAL NOT NULL,
                observed_label TEXT NOT NULL DEFAULT '',
                ts REAL NOT NULL
            )"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_fep_surprise_ts ON fep_surprise_events(ts)"
        )
        conn.commit()
    finally:
        conn.close()


def _belief_get(conn: sqlite3.Connection, key: str) -> Optional[Tuple[str, float, str]]:
    row = conn.execute(
        "SELECT value, precision, ts FROM belief_state WHERE key=?", (key,)
    ).fetchone()
    if not row:
        return None
    return str(row[0]), float(row[1] or 0.5), str(row[2] or "")


def _belief_set(
    conn: sqlite3.Connection,
    key: str,
    value: str,
    precision: float,
) -> None:
    ts = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """INSERT INTO belief_state (key, value, precision, ts)
           VALUES (?,?,?,?)
           ON CONFLICT(key) DO UPDATE SET
             value=excluded.value,
             precision=excluded.precision,
             ts=excluded.ts""",
        (key, value, max(0.0, min(1.0, precision)), ts),
    )


def distribution_entropy(dist: Dict[str, float]) -> float:
    h = 0.0
    for k in INTENT_LABELS:
        p = max(1e-12, float(dist.get(k, 0.0)))
        h -= p * math.log(p)
    return h


def distribution_precision(dist: Dict[str, float]) -> float:
    """확신도 0~1 — 엔트로피가 낮을수록 높음."""
    h_max = math.log(len(INTENT_LABELS)) if len(INTENT_LABELS) > 1 else 1.0
    if h_max <= 0:
        return 0.5
    h = distribution_entropy(dist)
    return max(0.0, min(1.0, 1.0 - h / h_max))


def normalize_distribution(raw: Dict[str, float]) -> Dict[str, float]:
    out = {k: max(0.0, float(raw.get(k, 0.0))) for k in INTENT_LABELS}
    s = sum(out.values())
    if s <= 0:
        return dict(UNIFORM_PRIOR)
    return {k: out[k] / s for k in INTENT_LABELS}


def kl_divergence(p: Dict[str, float], q: Dict[str, float]) -> float:
    """KL(P||Q) — P=예측, Q=관측(원핫에 가깝게)."""
    kl = 0.0
    for k in INTENT_LABELS:
        pk = max(1e-12, float(p.get(k, 0.0)))
        qk = max(1e-12, float(q.get(k, 0.0)))
        kl += pk * math.log(pk / qk)
    return max(0.0, kl)


class PredictiveModel:
    """마스터 다음 입력 의도 분포 예측."""

    def __init__(self, memory_mgr: Any) -> None:
        self.memory_mgr = memory_mgr
        self.db_path = memory_mgr.db_path

    def _intent_history(self) -> List[str]:
        raw = self.memory_mgr.get_system_kv("master_intent_history", "[]") or "[]"
        try:
            hist = json.loads(raw)
            if isinstance(hist, list):
                return [str(x) for x in hist[-40:]]
        except Exception:
            pass
        return []

    def append_observed_intent(self, text: str) -> str:
        label = classify_master_intent_label(text)
        hist = self._intent_history()
        hist.append(label)
        hist = hist[-40:]
        try:
            self.memory_mgr.set_system_kv(
                "master_intent_history", json.dumps(hist, ensure_ascii=False)
            )
        except Exception:
            pass
        return label

    def predict_next_master_intent(
        self, history: Optional[List[str]] = None
    ) -> Dict[str, float]:
        hist = history if history is not None else self._intent_history()
        counts = {k: 0.0 for k in INTENT_LABELS}
        for label in hist[-20:]:
            if label in counts:
                counts[label] += 1.0
        return laplace_distribution(counts)

    def predict_from_dialogue(self) -> Dict[str, float]:
        texts: List[str] = []
        try:
            turns = self.memory_mgr.get_recent_dialogue_turns(16)
            for t in turns or []:
                if "[마스터]" in t or "마스터:" in t:
                    texts.append(t)
        except Exception:
            pass
        labels = [classify_master_intent_label(x) for x in texts]
        if labels:
            return self.predict_next_master_intent(labels)
        return dict(UNIFORM_PRIOR)


class FreeEnergyMinimizer:
    """자유 에너지·surprise·능동 행동 선택."""

    def compute_surprise(
        self, predicted: Dict[str, float], observed_label: str
    ) -> float:
        obs = {k: 1e-12 for k in INTENT_LABELS}
        if observed_label in obs:
            obs[observed_label] = 1.0
        else:
            obs["dialogue"] = 1.0
        obs = normalize_distribution(obs)
        p = normalize_distribution(predicted)
        prob = max(1e-12, float(p.get(observed_label, 1e-12)))
        return min(MAX_SURPRISE_NATS, -math.log(prob))

    def compute_free_energy(
        self,
        beliefs: Dict[str, float],
        observations: Optional[Dict[str, float]] = None,
    ) -> float:
        b = normalize_distribution(beliefs)
        if observations:
            o = normalize_distribution(observations)
            top_obs = max(o, key=lambda k: o[k])
            return self.compute_surprise(b, top_obs) + 0.05 * distribution_entropy(b)
        return 0.15 + distribution_entropy(b)

    def proactive_action_select(self, beliefs: Dict[str, float]) -> str:
        b = normalize_distribution(beliefs)
        top = max(INTENT_LABELS, key=lambda k: b.get(k, 0.0))
        second = sorted(INTENT_LABELS, key=lambda k: -b.get(k, 0.0))[1]
        if top in ("question", "dialogue", "greeting"):
            return ""
        if top == "learning" or second == "learning":
            return (
                "마스터, 다음에 PDF 학습이나 코퍼스 정리를 도와드릴까요? "
                "「pdf 학습하고 보고해줘」처럼 말씀하시면 됩니다."
            )
        if top == "command" or second == "command":
            return (
                "마스터, 다음에 PC 실행이나 멀티스텝 작업을 도와드릴까요? "
                "예: 「카카오톡 실행해줘」, 「작업 이어서 해」."
            )
        if top == "question":
            return (
                "마스터, 다음 질문 주제를 미리 알려주시면 자료를 먼저 찾아둘게요."
            )
        if top == "greeting":
            return "마스터, 편히 쉬시다가 필요하실 때 불러 주세요."
        return (
            "마스터, 다음에 무엇을 도와드릴까요? "
            "학습·PC 실행·질문 중 편한 것부터 말씀해 주세요."
        )


def _load_pending_prediction(memory_mgr: Any) -> Optional[Dict[str, Any]]:
    raw = memory_mgr.get_system_kv("hwido_fep_pending_prediction", "") or ""
    if not raw.strip():
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _save_pending_prediction(
    memory_mgr: Any, dist: Dict[str, float], precision: float
) -> None:
    payload = {
        "distribution": dist,
        "precision": precision,
        "ts": datetime.now().isoformat(timespec="seconds"),
    }
    memory_mgr.set_system_kv(
        "hwido_fep_pending_prediction",
        json.dumps(payload, ensure_ascii=False),
    )


def _append_surprise_sample(
    memory_mgr: Any, surprise: float, observed_label: str = ""
) -> None:
    surp = min(MAX_SURPRISE_NATS, max(0.0, float(surprise)))
    ts = time.time()
    ensure_belief_schema(memory_mgr.db_path)
    conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
    try:
        conn.execute(
            "INSERT INTO fep_surprise_events (surprise, observed_label, ts) VALUES (?,?,?)",
            (surp, observed_label or "", ts),
        )
        conn.commit()
    finally:
        conn.close()
    raw = memory_mgr.get_system_kv("hwido_fep_surprise_log", "[]") or "[]"
    try:
        log: List[Dict[str, Any]] = json.loads(raw)
        if not isinstance(log, list):
            log = []
    except Exception:
        log = []
    log.append({"ts": ts, "surprise": round(surp, 4)})
    cutoff = ts - _surprise_window_hours() * 3600.0
    log = [x for x in log if float(x.get("ts", 0)) >= cutoff][-500:]
    memory_mgr.set_system_kv("hwido_fep_surprise_log", json.dumps(log))


def surprise_24h_average(memory_mgr: Any) -> float:
    cutoff = time.time() - _surprise_window_hours() * 3600.0
    ensure_belief_schema(memory_mgr.db_path)
    conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
    try:
        row = conn.execute(
            "SELECT AVG(surprise), COUNT(*) FROM fep_surprise_events WHERE ts >= ?",
            (cutoff,),
        ).fetchone()
        if row and row[1] and int(row[1]) > 0:
            return float(row[0] or 0.0)
    except Exception as e:
        logger.debug(f"[FreeEnergy] surprise_24h SQL: {e}")
    finally:
        conn.close()
    raw = memory_mgr.get_system_kv("hwido_fep_surprise_log", "[]") or "[]"
    try:
        log = json.loads(raw)
        if not isinstance(log, list) or not log:
            return 0.0
    except Exception:
        return 0.0
    vals = [
        float(x["surprise"])
        for x in log
        if float(x.get("ts", 0)) >= cutoff and "surprise" in x
    ]
    if not vals:
        return 0.0
    return sum(vals) / len(vals)


def surprise_recent_average(memory_mgr: Any, last_n: int = 5) -> float:
    ensure_belief_schema(memory_mgr.db_path)
    conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
    try:
        rows = conn.execute(
            "SELECT surprise FROM fep_surprise_events ORDER BY ts DESC LIMIT ?",
            (max(1, last_n),),
        ).fetchall()
        if rows:
            return sum(float(r[0]) for r in rows) / len(rows)
    except Exception:
        pass
    finally:
        conn.close()
    return 0.0


def record_prediction_error(memory_mgr: Any, observed_text: str) -> Optional[float]:
    """이전 턴 예측 vs 실제 입력 — surprise 반환."""
    if not _env_on():
        return None
    pending = _load_pending_prediction(memory_mgr)
    if not pending:
        return None
    pred = pending.get("distribution") or {}
    if not isinstance(pred, dict):
        return None
    model = PredictiveModel(memory_mgr)
    observed = model.append_observed_intent(observed_text)
    mini = FreeEnergyMinimizer()
    surprise = mini.compute_surprise(pred, observed)
    _append_surprise_sample(memory_mgr, surprise, observed)
    memory_mgr.set_system_kv("hwido_last_fep_surprise", f"{surprise:.4f}")
    avg = surprise_24h_average(memory_mgr)
    memory_mgr.set_system_kv("hwido_fep_surprise_24h_avg", f"{avg:.4f}")
    if avg > _surprise_alarm_threshold():
        memory_mgr.set_system_kv("hwido_fep_recalibrate_alert_pending", "1")
        memory_mgr.set_system_kv(
            "hwido_fep_recalibrate_alert_msg",
            (
                f"마스터, 최근 {_surprise_window_hours():.0f}시간 예측 오류(surprise) 평균이 "
                f"{avg:.2f}로 높아요. 제가 의도 예측 패턴을 재조정할게요."
            ),
        )
    ensure_belief_schema(memory_mgr.db_path)
    conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
    try:
        alpha = _fep_ema_alpha()
        updated = normalize_distribution(pred)
        one_hot = {k: (1.0 if k == observed else 0.0) for k in INTENT_LABELS}
        for k in INTENT_LABELS:
            updated[k] = (1.0 - alpha) * updated.get(k, 0.0) + alpha * one_hot[k]
        updated = laplace_distribution(
            {k: updated.get(k, 0.0) * 100.0 for k in INTENT_LABELS}
        )
        prec = distribution_precision(updated)
        _belief_set(
            conn,
            "master_intent_distribution",
            json.dumps(updated, ensure_ascii=False),
            prec,
        )
        conn.commit()
    finally:
        conn.close()
    memory_mgr.set_system_kv("hwido_fep_pending_prediction", "")
    return surprise


def active_inference_after_response(
    memory_mgr: Any,
    user_input: str,
    response: str,
) -> Tuple[str, float, Dict[str, float]]:
    """
    응답 종료 후 다음 의도 예측·능동 발화 후보.
    Returns (proactive_suffix_or_empty, precision, distribution).
    """
    if not _env_on():
        return "", 0.5, dict(UNIFORM_PRIOR)
    ensure_belief_schema(memory_mgr.db_path)
    model = PredictiveModel(memory_mgr)
    model.append_observed_intent(user_input)
    dist = model.predict_from_dialogue()
    prec = distribution_precision(dist)
    mini = FreeEnergyMinimizer()
    ensure_belief_schema(memory_mgr.db_path)
    conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
    try:
        _belief_set(
            conn,
            "master_intent_distribution",
            json.dumps(dist, ensure_ascii=False),
            prec,
        )
        conn.commit()
    finally:
        conn.close()
    _save_pending_prediction(memory_mgr, dist, prec)
    memory_mgr.set_system_kv("hwido_fep_last_precision", f"{prec:.4f}")
    memory_mgr.set_system_kv(
        "hwido_fep_last_distribution",
        json.dumps(dist, ensure_ascii=False),
    )
    proactive = select_proactive_utterance(memory_mgr, prec, dist, mini, user_input)
    memory_mgr.set_system_kv("hwido_fep_active_turn", "1")
    memory_mgr.set_system_kv("hwido_fep_precision_zone", precision_zone_label(prec))
    return proactive, prec, dist


def select_proactive_utterance(
    memory_mgr: Any,
    precision: float,
    dist: Dict[str, float],
    mini: Optional[FreeEnergyMinimizer] = None,
    user_input: str = "",
) -> str:
    """
    P2 FEP 구간:
      precision < 0.3  → 능동 발화(쿨다운 통과 시)
      0.3 ≤ p ≤ 0.7  → 기본 응답만(능동 발화 없음)
      precision > 0.7  → 고확신 침묵(추가 발화 없음)
    """
    low = _proactive_threshold()
    high = _proactive_high_threshold()
    if precision > high:
        return ""
    if low <= precision <= high:
        return ""
    last_ts = float(memory_mgr.get_system_kv("hwido_proactive_last_ts", "0") or "0")
    if time.time() - last_ts < _proactive_cooldown_sec():
        return ""
    ui = (user_input or "").strip()
    try:
        from hwido_dialogue_router import is_curiosity_trigger, is_greeting

        if is_greeting(ui) or is_curiosity_trigger(ui):
            return ""
    except Exception:
        pass
    m = mini or FreeEnergyMinimizer()
    memory_mgr.set_system_kv("hwido_proactive_last_ts", str(time.time()))
    return m.proactive_action_select(dist)


def build_active_inference_report(memory_mgr: Any) -> str:
    if not _env_on():
        return (
            "마스터, 능동 추론(FEP)은 꺼져 있어요. "
            "HWIDO_FREE_ENERGY=1 로 켠 뒤 다시 !능동추론 해 주세요."
        )
    ensure_belief_schema(memory_mgr.db_path)
    conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
    dist = dict(UNIFORM_PRIOR)
    prec = 0.5
    try:
        row = _belief_get(conn, "master_intent_distribution")
        if row:
            try:
                dist = normalize_distribution(json.loads(row[0]))
            except Exception:
                pass
            prec = float(row[1])
    finally:
        conn.close()
    pending = _load_pending_prediction(memory_mgr)
    last_surp = memory_mgr.get_system_kv("hwido_last_fep_surprise", "?")
    avg24 = memory_mgr.get_system_kv("hwido_fep_surprise_24h_avg", "?")
    lines = [
        "마스터, 능동 추론(자유 에너지) 상태예요.",
        f"- 정밀도(precision): {prec:.3f} — {precision_zone_label(prec)}",
        "- 다음 입력 예측 분포:",
    ]
    for k in INTENT_LABELS:
        p = dist.get(k, 0.0)
        lines.append(f"  · {k}: {p*100:.1f}%")
    if pending:
        lines.append(
            f"- 직전 턴 예측 정밀도: {float(pending.get('precision', 0)):.3f}"
        )
    lines.append(f"- 직전 surprise: {last_surp} nats (상한 {MAX_SURPRISE_NATS})")
    lines.append(f"- {_surprise_window_hours():.0f}시간 평균 surprise: {avg24} nats")
    lines.append(f"- 라플라스 α={LAPLACE_ALPHA}, EMA α={_fep_ema_alpha()}")
    s5 = surprise_recent_average(memory_mgr, 5)
    if s5 > 0:
        lines.append(f"- 최근 5건 평균 surprise: {s5:.3f} nats")
    total_p = sum(dist.get(k, 0.0) for k in INTENT_LABELS)
    lines.append(f"- 분포 합: {total_p:.4f} (기대 ≈1.0)")
    alert = memory_mgr.get_system_kv("hwido_fep_recalibrate_alert_pending", "")
    if alert == "1":
        amsg = memory_mgr.get_system_kv("hwido_fep_recalibrate_alert_msg", "")
        if amsg.strip():
            lines.append(f"- ⚠ {amsg.strip()}")
    return "\n".join(lines)
