"""v34 — 독립 생명체 핵심 경로 단위 테스트."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def test_local_brain_manager_import():
    from hwido_local_brain_manager import LocalBrainManager, get_local_brain_manager

    mgr = get_local_brain_manager()
    assert isinstance(mgr, LocalBrainManager)


def test_neural_synapse_rules():
    from hwido_brain_architecture import get_brain_architecture

    arch = get_brain_architecture()
    assert len(arch.synapse.SYNAPSE_RULES) >= 4


def test_metacognition_short_input():
    from hwido_metacognition import MetacognitionLoop

    class _MM:
        db_path = str(ROOT / "hwido_agi_memory.db")

        def get_system_kv(self, k, d=""):
            return d

    mc = MetacognitionLoop(_MM())
    assert mc.select_response_mode(user_input="HWIDO.") == "concise"


def test_reasoning_persona_fallback():
    from hwido_reasoning_core import HwidoReasoningCore, _reasoning_enabled

    if not _reasoning_enabled():
        return
    from hwido_kernel import MemoryManager

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    core = HwidoReasoningCore(mm)
    text = core._synthesize_from_persona("테스트 질문입니다")
    assert text and len(text) >= 60
    assert "마스터" in text


def test_dialogue_ping():
    from hwido_dialogue_router import try_dialogue_fast_path

    r = try_dialogue_fast_path("HWIDO.", None)
    assert r and "마스터" in r
