"""v32.16 — 뇌격(Neural Nexus) + 마스터 자율학습 지시 검증."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")


def test_autonomy_directive_not_pc_command():
    from hwido_kernel import IntentClassifier
    from hwido_master_directive import (
        autonomy_directive_reply,
        is_autonomy_learning_directive,
    )

    msg = "컴퓨터는 화면보호 모드로 켜놓고 갈 예정이니 계속 학습하도록 알았지?"
    assert is_autonomy_learning_directive(msg)
    assert IntentClassifier.classify(msg) == "CHAT"
    assert "뇌격" in autonomy_directive_reply() or "학습" in autonomy_directive_reply()


def test_cognitive_phase_labels():
    from hwido_neural_nexus import COGNITIVE_PHASES

    labels = {p[1] for p in COGNITIVE_PHASES}
    for word in (
        "학습",
        "사고",
        "추론",
        "추리",
        "판단",
        "행동",
        "자아생성",
        "변화",
        "진화",
        "적용",
        "재구축",
    ):
        assert word in labels, f"missing {word}"


def test_micro_pulse():
    from hwido_kernel import HwidoKernel
    from hwido_neural_nexus import NeuralNexus, nexus_enabled

    if not nexus_enabled():
        return
    k = HwidoKernel()
    k.start()
    line = NeuralNexus(k).run_micro_pulse(cycle_id=1)
    assert line.startswith("[뇌격")


if __name__ == "__main__":
    test_autonomy_directive_not_pc_command()
    test_cognitive_phase_labels()
    test_micro_pulse()
    print("[v32.16 neural nexus] ALL PASS")
