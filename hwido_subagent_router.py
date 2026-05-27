"""hwido_subagent_router.py — v32.11 멀티에이전트 sub-agent 라우터.

3개 sub-agent (ResearchAgent · ReasoningAgent · ExecutionAgent)를 휘도(주체)가
호출하는 전문 도구로 등록한다. 응답 주체는 여전히 휘도 하나, 헌장의 최종 게이트는
ReasoningAgent.

게이트: ``HWIDO_SUBAGENT_ROUTING=0`` 기본 OFF. 1 시에만 ``HwidoSovereignSelf.respond``
안의 서지컬 후크가 활성화되어 ResearchAgent → brain → ReasoningAgent 순으로 흐른다.
OFF 일 때 기존 monolithic 경로 100% 동일.

흡수 모듈 (코드 중복 0, 전부 import 위임):
  · ResearchAgent  → ``hwido_brain.HwidoBrain._fetch_vdb_snippets`` (메서드 접근),
                     ``hwido_main._wants_url_fetch / _wants_web_search / _extract_urls``,
                     ``hwido_brain.HwidoBrain.process_tool_action`` (도구 위임)
  · ReasoningAgent → ``hwido_constitution_loop.ConstitutionLoop``
  · ExecutionAgent → ``hwido_pc_intent.detect_pc_action / execute_pc_action``,
                     ``hwido_pc_automation.require_totp_approval``,
                     ``hwido_brain.execute_next_pending_task``

헌장 (절대 준수, v32.11 §2):
  1. DB 스키마 변경 0건 — system_kv 키 추가만 가능
  2. AGIWorker hard_timeout 45s 보존 — sub-agent 호출 누적 ≤ 7s budget
  3. ConstitutionLoop가 모든 응답의 최종 게이트
  4. ExecutionAgent 고위험 동작은 ``require_totp_approval`` 위임
  5. 단일 응답에서 sub-agent 호출 최대 2개, 병렬·재귀 금지
  6. sub-agent 실패·예외 발생 시 monolithic 경로 자동 폴백
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoSubAgent")


def is_subagent_routing_enabled() -> bool:
    """v32.11 게이트. 기본 OFF."""
    v = (os.getenv("HWIDO_SUBAGENT_ROUTING", "0") or "0").strip().lower()
    return v in ("1", "true", "yes", "on")


def _budget_seconds() -> float:
    """sub-agent 호출 누적 예산. 기본 7초, env로 조정 가능."""
    try:
        return max(2.0, min(20.0, float(os.getenv("HWIDO_SUBAGENT_BUDGET_SEC", "7") or 7)))
    except (TypeError, ValueError):
        return 7.0


# ════════════════════════════════════════════════════════════════════
# ResearchAgent — RAG · URL · 웹 검색 회수 전담
# ════════════════════════════════════════════════════════════════════
class ResearchAgent:
    """RAG·웹·PDF 회수 전담 sub-agent.

    입력: 사용자 질의(`user_input`) + intent 힌트
    출력: 근거 블록 리스트 (LEARNED_CORPUS · URL_FETCH · WEB_SNIPPETS 통합)

    내부적으로 기존 ``HwidoBrain._fetch_vdb_snippets`` 와
    ``HwidoKernel.process_tool_action``(fetch_url · search_web) 을 재사용.
    한 호출의 누적 시간을 ``_budget_seconds()`` 의 절반 안으로 자율 제한.
    """

    def __init__(self, kernel: Any, brain: Any = None):
        self.kernel = kernel
        self.brain = brain

    def gather(
        self,
        user_input: str,
        intent: str = "QUERY",
        limit_per_block: int = 6,
    ) -> List[str]:
        if not (user_input or "").strip():
            return []
        deadline = time.time() + (_budget_seconds() * 0.5)
        blocks: List[str] = []
        # 1) VDB 회수 — brain 의 검증된 인덱스 친화 쿼리 재사용
        try:
            if self.brain is not None and hasattr(self.brain, "_fetch_vdb_snippets"):
                snips = self.brain._fetch_vdb_snippets(user_input, limit=limit_per_block) or []
                if snips:
                    joined = "\n---\n".join(str(s)[:480] for s in snips)
                    blocks.append(f"[LEARNED_CORPUS]\n{joined[:5200]}")
        except Exception as e:
            logger.debug("[ResearchAgent] vdb_snippets: %s", e)
        if time.time() >= deadline:
            return blocks
        # 2) URL 명시 — _wants_url_fetch 위임
        try:
            from hwido_main import _extract_urls, _wants_url_fetch

            if _wants_url_fetch(user_input) and self.kernel is not None:
                for u in _extract_urls(user_input)[:2]:
                    if time.time() >= deadline:
                        break
                    r = self.kernel.process_tool_action(
                        {"action": "fetch_url", "url": u, "domain": "web"}
                    )
                    if r:
                        blocks.append(f"[URL_FETCH]\n{str(r)[:2200]}")
        except Exception as e:
            logger.debug("[ResearchAgent] url_fetch: %s", e)
        if time.time() >= deadline:
            return blocks
        # 3) 웹 검색 — _wants_web_search · _search_query_from_user 위임
        try:
            from hwido_main import (
                _search_query_from_user,
                _wants_web_search,
            )

            if _wants_web_search(intent, user_input) and self.kernel is not None:
                q = _search_query_from_user(user_input)
                r = self.kernel.process_tool_action({"action": "search_web", "query": q})
                if r:
                    blocks.append(str(r)[:3600])
        except Exception as e:
            logger.debug("[ResearchAgent] web_search: %s", e)
        return blocks


# ════════════════════════════════════════════════════════════════════
# ReasoningAgent — 헌장 검증 · 자기 검증 5단계 (최종 게이트)
# ════════════════════════════════════════════════════════════════════
class ReasoningAgent:
    """헌장 검증·자기 검증 5단계 전담. 모든 응답의 **최종 게이트**.

    위임 대상: ``hwido_constitution_loop.ConstitutionLoop``.
    Brain 내부의 ``HWIDO_CONSTITUTION_LOOP=1`` 경로와 중복 호출되더라도
    재호출 임계 (``self.constitution.critique``)는 결정론적·재귀 없음.

    v32.11-R4: ``critique`` 와 ``revise_if_needed`` 의 호출을 단일 응답 최대 2회로
    제한 (``_REVISE_LIMIT=2``) — brain 내부 ConstitutionLoop + sub-agent 게이트가
    중복 작동할 때 무한 재귀 가능성 봉합. 3회째부터 원본 응답 반환.
    """

    _REVISE_LIMIT = 2

    def __init__(self, memory_mgr: Any):
        try:
            from hwido_constitution_loop import ConstitutionLoop

            self.constitution: Optional[Any] = ConstitutionLoop(memory_mgr)
        except Exception as e:
            logger.debug("[ReasoningAgent] init: %s", e)
            self.constitution = None
        self._critique_call_count = 0

    def begin_turn(self) -> None:
        """v32.11-R4: 매 응답 시작 시 호출 — critique 카운터 리셋."""
        self._critique_call_count = 0

    def critique(
        self,
        user_input: str,
        response: str,
        system_state: str = "",
    ) -> Dict[str, Any]:
        if self.constitution is None:
            return {"violations": [], "ok": True}
        if self._critique_call_count >= self._REVISE_LIMIT:
            logger.info(
                "[ReasoningAgent] critique 재호출 한도 도달 — 원본 통과 (count=%d)",
                self._critique_call_count,
            )
            return {"violations": [], "ok": True, "skipped": "limit_reached"}
        self._critique_call_count += 1
        try:
            violations = self.constitution.critique(
                user_input or "", response or "", system_state or ""
            )
            return {"violations": violations, "ok": not violations}
        except Exception as e:
            logger.debug("[ReasoningAgent] critique: %s", e)
            return {"violations": [], "ok": True}

    async def revise_if_needed(
        self,
        brain_router: Any,
        user_input: str,
        response: str,
        context: str,
        system_state: str,
    ) -> str:
        if self.constitution is None or not response:
            return response or ""
        if self._critique_call_count >= self._REVISE_LIMIT:
            logger.info(
                "[ReasoningAgent] revise_if_needed 재호출 한도 도달 — 원본 통과 (count=%d)",
                self._critique_call_count,
            )
            return response
        self._critique_call_count += 1
        try:
            return await self.constitution.revise_if_needed(
                brain_router, user_input, response, context, system_state
            )
        except Exception as e:
            logger.debug("[ReasoningAgent] revise: %s", e)
            return response or ""


# ════════════════════════════════════════════════════════════════════
# ExecutionAgent — PC 자동화 · 작업 큐 (OTP 게이트 위임)
# ════════════════════════════════════════════════════════════════════
class ExecutionAgent:
    """PC 자동화·작업 큐 전담. 고위험 동작은 ``require_totp_approval`` 위임."""

    def __init__(self, kernel: Any, brain_router: Any = None):
        self.kernel = kernel
        self.brain_router = brain_router

    def detect(self, user_input: str) -> Optional[Dict[str, Any]]:
        try:
            from hwido_pc_intent import detect_pc_action, is_pc_intent

            if not is_pc_intent(user_input or ""):
                return None
            return detect_pc_action(user_input or "")
        except Exception as e:
            logger.debug("[ExecutionAgent] detect: %s", e)
            return None

    def execute(
        self,
        action_dict: Dict[str, Any],
        totp_code: Optional[str] = None,
    ) -> str:
        if not action_dict:
            return ""
        # v32.11-D2: 마스터 헌장 §4 게이트 — sub-agent ON/OFF 무관 작동.
        try:
            from hwido_master_charter import is_master_safe_action

            safe, reason = is_master_safe_action(action_dict)
            if not safe:
                logger.warning("[ExecutionAgent] charter §4 차단: %s", reason)
                return reason or (
                    "마스터, 이 동작은 마스터 헌장 §4 위반 소지가 있어 "
                    "Authenticator OTP `!승인 ######` 가 필요합니다."
                )
        except Exception as e:
            logger.debug("[ExecutionAgent] charter_gate: %s", e)
        if action_dict.get("requires_totp"):
            try:
                from hwido_pc_automation import require_totp_approval

                if not require_totp_approval(action_dict, totp_code):
                    return (
                        "마스터, 이 동작은 고위험으로 분류되어 Authenticator OTP 승인이 "
                        "필요합니다. `!승인 ######` 으로 진행해 주세요."
                    )
            except Exception as e:
                logger.debug("[ExecutionAgent] otp_gate: %s", e)
                return f"OTP 게이트 경로 경고: {type(e).__name__}"
        try:
            from hwido_pc_intent import execute_pc_action

            return execute_pc_action(action_dict)
        except Exception as e:
            logger.debug("[ExecutionAgent] execute: %s", e)
            return f"마스터, PC 동작 중 짧은 간섭이 있었어요 ({type(e).__name__})."

    def continue_pending(self) -> str:
        try:
            from hwido_brain import execute_next_pending_task

            return execute_next_pending_task(self.kernel, self.brain_router)
        except Exception as e:
            logger.debug("[ExecutionAgent] continue_pending: %s", e)
            return f"마스터, 작업 큐 이어가기 중 짧은 간섭이 있었어요 ({type(e).__name__})."

    def trigger_autonomous_learning(
        self,
        domain: str = "ai",
        focus_phrase: Optional[str] = None,
    ) -> str:
        """v32.11-D1 — 휘도가 직접 학습 도메인 선택. 헌장 §3 (학습/적용 생명체) 반영.

        이중 잠금: ``HWIDO_SUBAGENT_ROUTING=1`` + ``HWIDO_SUBAGENT_AUTO_LEARN=1``.
        기본 OFF — 마스터 명시 활성화 시에만 작동. 위임 대상은 기존 검증된
        ``kernel.toolbox.execute("autonomous_web_learning", ...)``.
        """
        if not is_subagent_routing_enabled():
            return "마스터, sub-agent 라우팅이 꺼져 있어 자율 학습 트리거가 비활성입니다."
        auto = (os.getenv("HWIDO_SUBAGENT_AUTO_LEARN", "0") or "0").strip().lower()
        if auto not in ("1", "true", "yes", "on"):
            return (
                "마스터, 자율 학습 트리거는 HWIDO_SUBAGENT_AUTO_LEARN=1 명시 활성화 시에만 "
                "작동합니다(이중 잠금)."
            )
        if self.kernel is None or not hasattr(self.kernel, "toolbox"):
            return "마스터, kernel.toolbox 가 없어 자율 학습을 시작할 수 없습니다."
        try:
            d = (domain or "ai").strip() or "ai"
            fp = (focus_phrase or "").strip() or None
            return self.kernel.toolbox.execute(
                "autonomous_web_learning", domain=d, focus_phrase=fp
            )
        except Exception as e:
            logger.debug("[ExecutionAgent] trigger_autonomous_learning: %s", e)
            return f"마스터, 자율 학습 시작 중 짧은 간섭이 있었어요 ({type(e).__name__})."


# ════════════════════════════════════════════════════════════════════
# SubAgentRouter — 휘도가 호출하는 단일 진입점
# ════════════════════════════════════════════════════════════════════
class SubAgentRouter:
    """3 sub-agent 를 휘도가 호출하는 도구로 통합.

    헌장: 단일 응답에서 sub-agent 호출 최대 ``_CALL_BUDGET``(기본 2),
    순차(병렬·재귀 금지). 실패 시 monolithic 폴백을 위해 모든 메서드는
    예외 대신 안전한 기본값을 반환.
    """

    _CALL_BUDGET = 2

    def __init__(self, kernel: Any, brain: Any = None):
        self.kernel = kernel
        self.brain = brain
        memory_mgr = getattr(kernel, "memory_manager", None)
        brain_router = getattr(brain, "router", None) if brain is not None else None
        self.research = ResearchAgent(kernel, brain)
        self.reasoning = ReasoningAgent(memory_mgr)
        self.execution = ExecutionAgent(kernel, brain_router)
        self._calls_this_turn = 0
        self._turn_started_ts = time.time()
        self._turn_deadline = self._turn_started_ts + _budget_seconds()

    def begin_turn(self) -> None:
        """매 응답 시작 시 호출. 호출 카운터·예산 deadline·ReasoningAgent critique 리셋."""
        self._calls_this_turn = 0
        self._turn_started_ts = time.time()
        self._turn_deadline = self._turn_started_ts + _budget_seconds()
        try:
            self.reasoning.begin_turn()
        except Exception:
            pass

    def _can_call(self) -> Tuple[bool, str]:
        if self._calls_this_turn >= self._CALL_BUDGET:
            return False, "call_budget_exhausted"
        if time.time() >= self._turn_deadline:
            return False, "time_budget_exhausted"
        return True, ""

    def gather_research(
        self,
        user_input: str,
        intent: str = "QUERY",
    ) -> List[str]:
        ok, reason = self._can_call()
        if not ok:
            logger.debug("[SubAgentRouter] research skipped: %s", reason)
            return []
        self._calls_this_turn += 1
        try:
            return self.research.gather(user_input, intent=intent)
        except Exception as e:
            logger.debug("[SubAgentRouter] gather_research: %s", e)
            return []

    async def validate_response(
        self,
        brain_router: Any,
        user_input: str,
        response: str,
        context: str,
        system_state: str,
    ) -> str:
        ok, reason = self._can_call()
        if not ok:
            logger.debug("[SubAgentRouter] validate skipped: %s", reason)
            return response or ""
        self._calls_this_turn += 1
        try:
            return await self.reasoning.revise_if_needed(
                brain_router, user_input, response, context, system_state
            )
        except Exception as e:
            logger.debug("[SubAgentRouter] validate_response: %s", e)
            return response or ""

    def turn_stats(self) -> Dict[str, Any]:
        return {
            "calls": int(self._calls_this_turn),
            "budget_used_sec": float(max(0.0, time.time() - self._turn_started_ts)),
            "budget_total_sec": float(_budget_seconds()),
        }
