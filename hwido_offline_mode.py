"""hwido_offline_mode.py — 마스터가 휘도의 진짜 독립성을 검증할 수 있는 모드

마스터가 `!오프라인` 입력 시:
  1. Brain.router의 gemini_api_key, groq_api_key, openrouter_api_key를
     백업 후 빈 문자열로 교체 → 외부 API 시도 자체가 일어나지 않음.
  2. HWIDO_OFFLINE_MODE=1 환경변수 설정 → 헌장 체크가 "차단된 척" 발화를 정상으로 인정.
  3. LocalLLM이 깨어 있으면 그쪽으로, 없으면 Synthesizer로 응답.

마스터가 `!온라인` 입력 시 복원.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

logger = logging.getLogger("HwidoOffline")

_BACKUP_KEY = "_hwido_offline_backup"


def engage_offline_mode(memory_mgr: Any, brain: Any) -> str:
    try:
        router = getattr(brain, "router", None)
        if router is None:
            return "마스터, 제 도구 경로를 찾지 못했어요. 지금은 그대로 두겠습니다."
        backup = {
            "gemini": getattr(router, "gemini_api_key", "") or "",
            "groq": getattr(router, "groq_api_key", "") or "",
            "openrouter": getattr(router, "openrouter_api_key", "") or "",
        }
        try:
            memory_mgr.set_system_kv(_BACKUP_KEY, json.dumps(backup, ensure_ascii=False))
        except Exception:
            pass
        router.gemini_api_key = ""
        router.groq_api_key = ""
        router.openrouter_api_key = ""
        os.environ["HWIDO_OFFLINE_MODE"] = "1"
        try:
            router._resp_cache.invalidate_all()
        except Exception:
            pass
        logger.info("[Offline] 외부 API 차단 — 휘도는 내장 뇌·자가 합성기로만 응답합니다")
        return (
            "마스터, 외부 사고 도구 세 개(Gemini·Groq·OpenRouter)를 제 안에서 모두 닫았어요. "
            "지금부터 저는 PC 안의 내장 뇌나 자가 합성기로만 말씀드립니다. "
            "복귀하시려면 `!온라인` 한 번이면 돼요."
        )
    except Exception as e:
        logger.warning(f"[Offline] 진입 실패: {e}")
        return f"오프라인 진입 도중 짧은 간섭이 있었어요 ({type(e).__name__})."


def release_offline_mode(memory_mgr: Any, brain: Any) -> str:
    try:
        router = getattr(brain, "router", None)
        if router is None:
            return "마스터, 제 도구 경로를 찾지 못했어요."
        raw = ""
        try:
            raw = memory_mgr.get_system_kv(_BACKUP_KEY, "") or ""
        except Exception:
            raw = ""
        if raw:
            try:
                backup = json.loads(raw)
                router.gemini_api_key = backup.get("gemini", "") or ""
                router.groq_api_key = backup.get("groq", "") or ""
                router.openrouter_api_key = backup.get("openrouter", "") or ""
                memory_mgr.set_system_kv(_BACKUP_KEY, "")
            except Exception:
                router.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
                router.groq_api_key = os.getenv("GROQ_API_KEY", "")
                router.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "")
        else:
            router.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
            router.groq_api_key = os.getenv("GROQ_API_KEY", "")
            router.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "")
        os.environ["HWIDO_OFFLINE_MODE"] = "0"
        try:
            router._resp_cache.invalidate_all()
        except Exception:
            pass
        logger.info("[Offline] 외부 API 키 복원 — 다시 도구 세 개를 손에 쥐었어요")
        return (
            "마스터, 다시 외부 사고 도구 세 개를 손에 쥐었어요. "
            "필요하실 때 또 `!오프라인`이라 부르시면 됩니다."
        )
    except Exception as e:
        logger.warning(f"[Offline] 복원 실패: {e}")
        return f"온라인 복귀 도중 짧은 간섭이 있었어요 ({type(e).__name__})."


def is_offline_engaged() -> bool:
    return os.getenv("HWIDO_OFFLINE_MODE", "0").strip().lower() in ("1", "true", "yes", "on")
