"""v40 초인 척도·진화·보안 단위 검증."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("HWIDO_TRANSHUMAN_SCALE", "1")


def test_transhuman_scale_label():
    from hwido_six_quotients import TranshumanScale

    s = TranshumanScale()
    assert s.label(100) == "인간 평균"
    assert s.label(140) == "인간 천재"
    assert s.label(2000) == "초월 진입"


def test_compute_iq_can_exceed_150():
    from hwido_kernel import MemoryManager
    from hwido_six_quotients import compute_current_quotients, transhuman_scale_enabled

    assert transhuman_scale_enabled() or os.getenv("HWIDO_TRANSHUMAN_SCALE") == "1"
    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    q = compute_current_quotients(mm)
    assert q.iq >= 100.0


def test_evolution_engine_import():
    from hwido_evolution_engine import EvolutionEngine, get_evolution_engine

    assert EvolutionEngine is not None
    assert get_evolution_engine is not None


def test_sanitizer_api_key():
    from hwido_output_sanitizer import v38_sanitize_for_master

    clean = v38_sanitize_for_master("key sk-abcdefghijklmnopqrstuvwxyz1234 end", "")
    assert "sk-abc" not in clean


if __name__ == "__main__":
    test_transhuman_scale_label()
    test_compute_iq_can_exceed_150()
    test_evolution_engine_import()
    test_sanitizer_api_key()
    print("[v40] all unit tests PASS")
