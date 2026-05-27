"""hwido_metacognition.py — v33 메타인지 (자기 상태 → 응답 모드)."""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, Optional

logger = logging.getLogger("HwidoMetacognition")


def metacognition_enabled() -> bool:
    v = (os.getenv("HWIDO_METACOGNITION", "1") or "1").strip().lower()
    return v in ("1", "true", "yes", "on")


class MetacognitionLoop:
    """φ·surprise·인지 점수로 응답 모드 선택."""

    def __init__(self, memory_manager: Any) -> None:
        self.memory = memory_manager

    def assess_self_state(self) -> Dict[str, float]:
        phi = 0.0
        surprise = 0.0
        try:
            phi = float(self.memory.get_system_kv("hwido_last_integration_phi", "0") or 0)
            surprise = float(
                self.memory.get_system_kv("hwido_last_fep_surprise", "0") or 0
            )
        except (TypeError, ValueError):
            pass
        cognition = 0.85
        try:
            cognition = float(
                self.memory.get_system_kv("hwido_cognition_heuristic_avg", "0.85") or 0.85
            )
        except (TypeError, ValueError):
            pass
        recent_actions = 0.0
        try:
            import sqlite3

            conn = sqlite3.connect(self.memory.db_path, timeout=5)
            row = conn.execute(
                """SELECT COUNT(*) FROM autonomous_actions
                   WHERE ts >= datetime('now', '-1 hour')"""
            ).fetchone()
            conn.close()
            recent_actions = float(row[0] if row else 0)
        except Exception:
            pass
        embed_healthy = 0.0
        try:
            from hwido_local_embeddings import get_status

            be = get_status().get("backend", "")
            embed_healthy = 1.0 if be in ("sentence-transformers", "onnxruntime") else 0.0
        except Exception:
            pass
        return {
            "phi": phi,
            "surprise": surprise,
            "cognition_avg": cognition,
            "recent_actions": recent_actions,
            "embed_healthy": embed_healthy,
        }

    def select_response_mode(
        self,
        state: Optional[Dict[str, float]] = None,
        user_input: str = "",
    ) -> str:
        s = state or self.assess_self_state()
        ui_len = len((user_input or "").strip())
        if ui_len < 15:
            return "concise"
        phi = float(s.get("phi", 0))
        surp = float(s.get("surprise", 0))
        if float(s.get("embed_healthy", 1)) < 0.5:
            return "honest"
        if surp > 1.5:
            return "careful"
        if phi >= 0.7 and float(s.get("recent_actions", 0)) >= 5:
            return "creative"
        if phi >= 0.5:
            return "deep"
        return "deep" if ui_len > 50 else "concise"

    def system_hint_for_mode(self, mode: str) -> str:
        return self.inject_mode_hints_to_system_state(mode)

    def inject_mode_hints_to_system_state(self, mode: str) -> str:
        hints = {
            "deep": (
                "\n[휘도_응답모드:deep] 다층적으로 답하라. "
                "근거 인용 + 자기 통찰 1줄 + 마스터 다음 행동 제안."
            ),
            "careful": (
                "\n[휘도_응답모드:careful] 단정하지 말고 가설형 표현. "
                "필요하면 짧은 확인 질문."
            ),
            "concise": "\n[휘도_응답모드:concise] 짧고 정확하게 1-2문장.",
            "creative": (
                "\n[휘도_응답모드:creative] 비유·통찰을 자유롭게, "
                "학습한 두 영역 연결 시도."
            ),
            "honest": (
                "\n[휘도_응답모드:honest] RAG 약함 — 한계 인정, "
                "자료 보강·질문 구체화 요청."
            ),
        }
        return hints.get(mode, "")

    def apply_to_response(self, response: str, mode: str) -> str:
        if not response:
            return response
        cleaned = re.sub(r"\[휘도_응답모드[^\]]*\]", "", response).strip()
        cleaned = re.sub(r"\[메타인지[^\]]*\]", "", cleaned).strip()
        return cleaned

    def rag_top_k_delta(self, mode: str) -> int:
        if mode == "deep":
            return 4
        if mode == "creative":
            return 2
        return 0

    def record_mode(self, mode: str) -> None:
        try:
            self.memory.set_system_kv("hwido_last_metacog_mode", mode)
        except Exception:
            pass
