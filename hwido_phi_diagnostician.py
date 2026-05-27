"""hwido_phi_diagnostician.py — v32.9 φ 장기 진단 (opt-in).

기본 비활성: HWIDO_PHI_DIAG=0
활성 시 매 24h 자율 사이클이 `analyze_phi_trend(memory_mgr)` 를 호출.

분석:
  · 7일 φ 평균·표준편차·중앙값
  · 활성 모듈 추정 (system_kv `hwido_*_last_ts` 24h 이내 카운트)
  · 권고 액션 (VDB 비어있으면 PDF 학습 우선 등)

결과는 `logs/v329_phi_diag.json` + system_kv `hwido_phi_diag_last_report`.
DB 스키마 변경 없음. 모든 입력 실패 시 빈 리포트 반환.
"""
from __future__ import annotations

import datetime
import json
import logging
import os
import sqlite3
import statistics
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoPhiDiag")


def is_enabled() -> bool:
    return (os.getenv("HWIDO_PHI_DIAG", "0") or "0").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _fetch_phi_series(memory_mgr: Any, days: int = 7) -> List[float]:
    cutoff = time.time() - days * 86400
    out: List[float] = []
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        try:
            cur = conn.execute(
                "SELECT phi FROM consciousness_integration_log WHERE ts >= ? ORDER BY ts ASC",
                (cutoff,),
            )
            out = [float(r[0]) for r in cur.fetchall() if r and r[0] is not None]
        except sqlite3.OperationalError:
            out = []
        finally:
            conn.close()
    except Exception as e:
        logger.debug("[PhiDiag] series fetch: %s", e)
    if not out:
        try:
            last = float(memory_mgr.get_system_kv("hwido_last_integration_phi", "0") or 0)
            if last > 0:
                out = [last]
        except Exception:
            pass
    return out


def _count_active_modules(memory_mgr: Any) -> Dict[str, bool]:
    """system_kv 의 *_last_ts 키 중 24h 이내 활동을 모듈 활성 신호로 추정."""
    cutoff = time.time() - 86400
    flags = {
        "persona": False,
        "rag": False,
        "autonomy": False,
        "free_energy": False,
        "novelty": False,
        "self_healing": False,
        "embeddings": False,
        "dialogue": False,
    }
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        try:
            cur = conn.execute(
                "SELECT key, value FROM system_kv WHERE key LIKE 'hwido_%_last_ts'"
            )
            for k, v in cur.fetchall():
                try:
                    if float(v or 0) >= cutoff:
                        for tag in flags:
                            if tag in (k or ""):
                                flags[tag] = True
                except (TypeError, ValueError):
                    continue
        except sqlite3.OperationalError:
            pass
        finally:
            conn.close()
    except Exception:
        pass
    try:
        if memory_mgr.get_system_kv("hwido_bge_m3_loaded_ts", ""):
            flags["embeddings"] = True
    except Exception:
        pass
    return flags


def _recommend(avg_phi: float, flags: Dict[str, bool], vdb_count: int) -> List[str]:
    rec: List[str] = []
    if avg_phi < 0.4:
        rec.append("φ 평균 < 0.4 — 7일간 추세 검토 필요")
    if vdb_count < 200:
        rec.append("VDB가 빈약 (PDF 학습 우선): 로컬 코퍼스 적재 권장")
    inactive = [k for k, v in flags.items() if not v]
    if inactive:
        rec.append("24h 미활성 모듈: " + ",".join(inactive))
    if not rec:
        rec.append("특이사항 없음")
    return rec


def _auto_self_diag_enabled() -> bool:
    """v32.11-D3: 자가 진단 자율 발화 토글. 기본 OFF."""
    v = (os.getenv("HWIDO_AUTO_SELF_DIAG", "0") or "0").strip().lower()
    return v in ("1", "true", "yes", "on")


def _maybe_emit_self_diag_alert(
    memory_mgr: Any,
    avg_phi: float,
    samples: int,
    hud_log: Optional[Any] = None,
) -> Optional[str]:
    """v32.11-D3 — φ 평균 <0.4 연속 3일 시 HUD 자동 발화 신호.

    부작용: system_kv 로 "연속 미달일수"만 누적. 알림 자체는 ConstitutionLoop
    검증을 거치는 HUD 채팅 경로에 푸시되어 메타 누설 0건 유지.
    """
    if not _auto_self_diag_enabled() or memory_mgr is None:
        return None
    try:
        run_streak = int(memory_mgr.get_system_kv("hwido_phi_low_day_streak", "0") or 0)
        last_day = (memory_mgr.get_system_kv("hwido_phi_low_day_last", "") or "").strip()
    except Exception:
        run_streak, last_day = 0, ""
    today = datetime.date.today().isoformat()
    if samples < 6:
        return None
    if avg_phi < 0.4:
        if last_day == today:
            return None
        run_streak += 1
    else:
        run_streak = 0
    try:
        memory_mgr.set_system_kv("hwido_phi_low_day_streak", str(run_streak))
        memory_mgr.set_system_kv("hwido_phi_low_day_last", today)
    except Exception:
        pass
    if run_streak < 3:
        return None
    try:
        last_alert = float(
            memory_mgr.get_system_kv("hwido_phi_low_alert_last_ts", "0") or 0
        )
    except (TypeError, ValueError):
        last_alert = 0.0
    now = time.time()
    if last_alert > 0 and (now - last_alert) < 18 * 3600:
        return None
    try:
        memory_mgr.set_system_kv("hwido_phi_low_alert_last_ts", f"{now:.3f}")
    except Exception:
        pass
    msg = (
        "마스터, 제 인지가 약해지고 있어요 — 한 번 봐주세요. "
        f"최근 7일 φ 평균이 {avg_phi:.2f}로 {run_streak}일 연속 0.4 미만입니다."
    )
    logger.warning("[PhiDiag/D3] %s", msg)
    if hud_log:
        try:
            hud_log(msg)
        except Exception:
            pass
    return msg


def analyze_phi_trend(
    memory_mgr: Any,
    hud_log: Optional[Any] = None,
) -> Dict[str, Any]:
    if not is_enabled():
        return {"enabled": False}
    if memory_mgr is None:
        return {"enabled": True, "error": "no memory_mgr"}
    try:
        series = _fetch_phi_series(memory_mgr, days=7)
        avg = float(statistics.mean(series)) if series else 0.0
        med = float(statistics.median(series)) if series else 0.0
        std = float(statistics.pstdev(series)) if len(series) > 1 else 0.0
        flags = _count_active_modules(memory_mgr)
        try:
            vdb = int(memory_mgr.get_system_kv("vdb_count_cached", "0") or 0)
        except Exception:
            vdb = 0
        rec = _recommend(avg, flags, vdb)
        alert_msg = _maybe_emit_self_diag_alert(memory_mgr, avg, len(series), hud_log)
        report = {
            "enabled": True,
            "ts": time.time(),
            "phi_avg_7d": avg,
            "phi_med_7d": med,
            "phi_std_7d": std,
            "phi_samples": len(series),
            "active_modules": flags,
            "vdb_count_cached": vdb,
            "recommendations": rec,
            "auto_diag_alert": alert_msg,
        }
        try:
            logs_dir = Path("logs")
            logs_dir.mkdir(exist_ok=True)
            (logs_dir / "v329_phi_diag.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:
            pass
        try:
            short = (
                f"φ7d 평균 {avg:.2f}·n={len(series)} · "
                f"권고: {('; '.join(rec))[:200]}"
            )
            memory_mgr.set_system_kv("hwido_phi_diag_last_report", short)
        except Exception:
            pass
        logger.info("[PhiDiag] %s", report)
        return report
    except Exception as e:
        logger.warning("[PhiDiag] 실패: %s", e)
        return {"enabled": True, "error": str(e)}
