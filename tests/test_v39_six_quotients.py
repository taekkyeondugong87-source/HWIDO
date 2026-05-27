"""v39 6대 지수 검증."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_quotient_score_dataclass():
    from hwido_six_quotients import QuotientScore

    q = QuotientScore(iq=120, eq=110, aq=100, cq=95, mq=130, fq=105)
    assert q.average() > 100
    assert q.strongest() == "MQ"
    assert q.weakest() == "CQ"


def test_compute_current_quotients_runs():
    from hwido_kernel import MemoryManager
    from hwido_six_quotients import compute_current_quotients

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    q = compute_current_quotients(mm)
    # v40+ transhuman scale allows the live runtime to grow far beyond the
    # legacy 150-200 human ceiling, so this regression only verifies sane,
    # positive values instead of an outdated upper bound.
    assert 50 <= q.iq <= 50000
    assert 50 <= q.eq <= 50000


def test_intent_dispatcher_quotient_query():
    from hwido_intent_dispatcher import get_dispatcher

    d = get_dispatcher()
    r = d.classify_with_sub_intent("내 지수 보여줘")
    assert r.intent == "quotient_query"


def test_life_cycle_13_phases():
    from hwido_life_cycle import LIFE_PHASES

    assert len(LIFE_PHASES) >= 13
    phase_keys = [p[0] for p in LIFE_PHASES]
    assert "empathize" in phase_keys
    assert "reflect" in phase_keys


if __name__ == "__main__":
    test_quotient_score_dataclass()
    test_compute_current_quotients_runs()
    test_intent_dispatcher_quotient_query()
    test_life_cycle_13_phases()
    print("[v39] 모든 단위 테스트 PASS")
