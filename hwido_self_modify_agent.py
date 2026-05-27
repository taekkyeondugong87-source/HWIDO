"""휘도 자기 수정 — 자연어 → safe/medium/high 분류."""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("HwidoSelfModify")

ROOT = Path(__file__).resolve().parent

SAFE_ENV_KEYS = frozenset(
    {
        "HWIDO_AUTONOMOUS_INTERVAL_SEC",
        "HWIDO_LLM_HARD_TIMEOUT_SEC",
        "HWIDO_VERBOSE_AUTONOMOUS_HUD",
        "HWIDO_DIALOGUE_RECALL_TURNS",
        "HWIDO_POST_INPUT_COOLDOWN_SEC",
        "HWIDO_CASCADE_CLOUD_BUDGET_SEC",
        "HWIDO_LOCAL_LLM_FALLBACK_TIMEOUT_SEC",
    }
)


class SelfModifyAgent:
    def __init__(self, memory_mgr: Any, brain_router: Any = None) -> None:
        self.memory = memory_mgr
        self.brain_router = brain_router

    def handle_natural_request(self, user_input: str) -> str:
        intent = self._analyze_modification_intent(user_input)
        if not intent:
            return (
                "마스터, 어떤 부분을 어떻게 바꿀지 조금만 더 구체적으로 말씀해주세요. "
                "예: 「응답을 더 빠르게 해줘」, 「자율 학습 주기 60초로 줄여줘」."
            )
        risk = self._classify_risk(intent)
        if risk == "safe":
            return self._apply_safe_modification(intent)
        if risk == "medium":
            return self._stage_medium_modification(intent)
        return self._stage_high_modification(intent)

    def _analyze_modification_intent(self, text: str) -> Optional[Dict[str, Any]]:
        t = text.lower()
        m = re.search(r"(주기|간격).*?(\d+)\s*(분|초|min|sec)", t)
        if m:
            n = int(m.group(2))
            if m.group(3) in ("분", "min"):
                n *= 60
            return {
                "type": "env_change",
                "key": "HWIDO_AUTONOMOUS_INTERVAL_SEC",
                "value": str(n),
                "reason": f"자율 학습 주기 {n}초",
            }
        if re.search(r"(응답|답변|빠르|느려|타임아웃)", t):
            val = "25" if re.search(r"(빠르|줄여|짧)", t) else "45"
            return {
                "type": "env_change",
                "key": "HWIDO_LLM_HARD_TIMEOUT_SEC",
                "value": val,
                "reason": f"응답 타임아웃 {val}초",
            }
        if re.search(r"(로그).*(자세|상세)", t):
            return {
                "type": "env_change",
                "key": "HWIDO_VERBOSE_AUTONOMOUS_HUD",
                "value": "1",
                "reason": "자율 HUD 상세 로그 ON",
            }
        if re.search(r"(로그).*(간단|줄여)", t):
            return {
                "type": "env_change",
                "key": "HWIDO_VERBOSE_AUTONOMOUS_HUD",
                "value": "0",
                "reason": "자율 HUD 상세 로그 OFF",
            }
        if re.search(r"(자기|자체|자가|코드|진화|개선)", t):
            return {"type": "self_coding", "reason": "자가 코딩/진화 요청"}
        if re.search(r"(중점|주력).*?(학습|공부)", t):
            return {"type": "focus_update", "raw": text, "reason": "중점 학습 변경"}
        return None

    def _classify_risk(self, intent: Dict[str, Any]) -> str:
        t = intent.get("type")
        if t == "env_change":
            key = intent.get("key", "")
            if key in SAFE_ENV_KEYS:
                return "safe"
            if any(x in key for x in ("KEY", "SECRET", "TOKEN", "PASSWORD")):
                return "high"
            return "medium"
        if t == "self_coding":
            return "high"
        if t == "focus_update":
            return "safe"
        return "medium"

    def _apply_safe_modification(self, intent: Dict[str, Any]) -> str:
        t = intent.get("type")
        if t == "env_change":
            return self._update_env_var(
                intent["key"], intent["value"], intent.get("reason", "")
            )
        if t == "focus_update":
            try:
                from hwido_learning_focus import parse_natural_focus_topics

                topics = parse_natural_focus_topics(intent.get("raw", ""))
                if topics:
                    self.memory.set_learning_focus_topics(topics)
                    return (
                        f"마스터, 중점 학습을 「{', '.join(topics[:5])}」으로 반영했어요."
                    )
            except Exception as e:
                return f"중점 학습 변경 실패 ({type(e).__name__})."
        return "수정을 적용했어요."

    def _update_env_var(self, key: str, value: str, reason: str) -> str:
        if key not in SAFE_ENV_KEYS:
            return f"마스터, `{key}`는 자동 변경 대상이 아니에요. TOTP 승인이 필요합니다."
        try:
            from hwido_runtime_env import OVERRIDES_PATH, set_runtime_override

            set_runtime_override(key, value)
            try:
                self.memory.log_autonomous_action(
                    "self_modify", "ENV_UPDATE", "INFO", f"{key}={value} : {reason}"
                )
            except Exception:
                pass
            return (
                f"✅ 자기 수정 완료\n  · {reason}\n  · `{key}={value}`\n"
                f"  · 저장 `{OVERRIDES_PATH.name}` · 즉시 반영 (재시작 없음)"
            )
        except Exception as e:
            os.environ[key] = value
            return (
                f"✅ `{key}={value}` 세션 반영 ({type(e).__name__} — 파일 저장 실패)"
            )

    def _stage_medium_modification(self, intent: Dict[str, Any]) -> str:
        return (
            f"마스터, 적용할까요?\n  · {intent.get('reason', '')}\n"
            "「응, 적용해」 또는 「OK」로 확인해주세요."
        )

    def _stage_high_modification(self, intent: Dict[str, Any]) -> str:
        if intent.get("type") == "self_coding":
            try:
                from hwido_self_coding import propose_self_improvement
                from hwido_master_safety import start_dual_approval

                prop = propose_self_improvement(self.memory, self.brain_router)
                if not prop:
                    return "지금은 손볼 곳이 보이지 않아요."
                return start_dual_approval(
                    self.memory,
                    f"자가 코딩: {prop.get('target_path', '?')}",
                )
            except Exception as e:
                return f"자가 코딩 실패 ({type(e).__name__})."
        try:
            from hwido_master_safety import start_dual_approval

            return start_dual_approval(
                self.memory, f"고위험 수정: {intent.get('reason', '?')}"
            )
        except Exception as e:
            return f"승인 절차 실패 ({type(e).__name__})."
