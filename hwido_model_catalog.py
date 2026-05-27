"""휘도가 사용하는 외부/로컬 모델의 폐기·무료 상태를 추적."""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

logger = logging.getLogger("HwidoModelCatalog")


@dataclass
class ModelInfo:
    provider: str
    model_id: str
    status: str  # "active" / "deprecated" / "eol"
    eol_date: str = ""  # ISO date
    replacement: str = ""
    is_free: bool = True
    free_limit_note: str = ""
    last_verified: float = 0.0


# 2026-05-22 기준 — 무료 가용 모델 카탈로그
CATALOG: Dict[str, ModelInfo] = {
    # ─── Gemini ───
    "gemini-2.5-flash": ModelInfo(
        provider="gemini",
        model_id="gemini-2.5-flash",
        status="active",
        is_free=True,
        free_limit_note="RPM/TPM 한도 있음, 입출력 무료",
    ),
    "gemini-2.5-flash-lite": ModelInfo(
        provider="gemini",
        model_id="gemini-2.5-flash-lite",
        status="active",
        is_free=True,
        free_limit_note="더 빠름, 약간 약함",
    ),
    "gemini-2.0-flash": ModelInfo(
        provider="gemini",
        model_id="gemini-2.0-flash",
        status="deprecated",
        eol_date="2026-02-01",
        replacement="gemini-2.5-flash",
        is_free=True,
        free_limit_note="⚠ 2026.2 EOL — 즉시 마이그레이션",
    ),
    # ─── Groq ───
    "llama-3.3-70b-versatile": ModelInfo(
        provider="groq",
        model_id="llama-3.3-70b-versatile",
        status="active",
        is_free=True,
        free_limit_note="RPM·일일 토큰 한도",
    ),
    "llama3-70b-8192": ModelInfo(
        provider="groq",
        model_id="llama3-70b-8192",
        status="eol",
        eol_date="2025-05-31",
        replacement="llama-3.3-70b-versatile",
        is_free=False,
        free_limit_note="❌ 2025.5.31 EOL 완료",
    ),
    # ─── OpenRouter ───
    "meta-llama/llama-3.3-70b-instruct:free": ModelInfo(
        provider="openrouter",
        model_id="meta-llama/llama-3.3-70b-instruct:free",
        status="active",
        is_free=True,
        free_limit_note="50회/일 (크레딧 <$10), 20 RPM",
    ),
    # ─── Cerebras (신규) ───
    "cerebras/llama-3.3-70b": ModelInfo(
        provider="cerebras",
        model_id="llama-3.3-70b",
        status="active",
        is_free=True,
        free_limit_note="초고속 추론, 무료 RPM 제한",
    ),
    # ─── Mistral (신규) ───
    "mistral/mistral-small-latest": ModelInfo(
        provider="mistral",
        model_id="mistral-small-latest",
        status="active",
        is_free=True,
        free_limit_note="1 req/sec 글로벌, 평가용",
    ),
    # ─── Cohere (신규) ───
    "cohere/command-r-08-2024": ModelInfo(
        provider="cohere",
        model_id="command-r-08-2024",
        status="active",
        is_free=True,
        free_limit_note="월 1,000 호출, 20 RPM",
    ),
}


def get_recommended_model(provider: str) -> Optional[ModelInfo]:
    """provider에서 가장 안정적인 무료 모델 반환."""
    candidates = [
        m for m in CATALOG.values()
        if m.provider == provider and m.status == "active" and m.is_free
    ]
    return candidates[0] if candidates else None


def check_user_model(provider: str, model_id: str) -> Dict[str, Any]:
    """마스터가 .env에 지정한 모델이 폐기됐는지 확인."""
    _ = provider  # 향후 provider별 카탈로그 확장용
    info = CATALOG.get(model_id)
    if info is None:
        return {
            "status": "unknown",
            "warning": f"카탈로그에 없는 모델: {model_id}",
            "recommendation": None,
        }
    if info.status == "eol":
        rec = CATALOG.get(info.replacement) if info.replacement else None
        return {
            "status": "eol",
            "warning": f"❌ {model_id} 종료 ({info.eol_date}). 권장: {info.replacement}",
            "recommendation": rec.model_id if rec else None,
        }
    if info.status == "deprecated":
        rec = CATALOG.get(info.replacement) if info.replacement else None
        return {
            "status": "deprecated",
            "warning": f"⚠ {model_id} 종료 예정 ({info.eol_date}). 권장: {info.replacement}",
            "recommendation": rec.model_id if rec else None,
        }
    return {"status": "active", "warning": "", "recommendation": None}


def autonomous_model_freshness_check(memory: Any, hud: Any = None) -> List[str]:
    """주 1회: 현재 사용 중인 모델이 유효한지 점검·HUD 보고."""
    issues: List[str] = []
    for env_key, default in (
        ("GEMINI_MODEL", "gemini-2.5-flash"),
        ("GROQ_MODEL", "llama-3.3-70b-versatile"),
        ("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"),
    ):
        current = (os.getenv(env_key, "") or default).strip()
        provider = env_key.split("_")[0].lower()
        result = check_user_model(provider, current)
        if result["status"] in ("eol", "deprecated"):
            issues.append(f"{env_key}={current}: {result['warning']}")
            if result.get("recommendation"):
                try:
                    from hwido_runtime_env import set_runtime_override

                    set_runtime_override(env_key, result["recommendation"])
                    msg = (
                        f"[v40.1 모델신선] {env_key} → {result['recommendation']} 자율 전환"
                    )
                    if hud:
                        hud.append_learning_log(msg)
                    logger.info(msg)
                except Exception as e:
                    logger.debug(f"[ModelCatalog] override 실패: {e}")

    try:
        memory.set_system_kv("hwido_model_freshness_last_check_ts", str(time.time()))
    except Exception:
        pass
    return issues


def get_status_report() -> str:
    """마스터용 모델 상태 보고서."""
    lines = ["🔌 [휘도 외부 모델 카탈로그]", ""]
    grouped: Dict[str, List[ModelInfo]] = {}
    for m in CATALOG.values():
        grouped.setdefault(m.provider, []).append(m)
    for provider, models in grouped.items():
        lines.append(f"  📡 {provider.upper()}")
        for m in models:
            icon = "✅" if m.status == "active" else ("⚠" if m.status == "deprecated" else "❌")
            lines.append(f"    {icon} {m.model_id} — {m.free_limit_note}")
            if m.eol_date:
                lines.append(f"        EOL: {m.eol_date} → {m.replacement}")
        lines.append("")
    return "\n".join(lines)
