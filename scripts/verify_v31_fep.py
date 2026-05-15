#!/usr/bin/env python3
"""v31.0 P1~P6 정합성 검증 (HUD 없이)."""
from __future__ import annotations

import math
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ["HWIDO_FREE_ENERGY"] = "1"
os.environ["HWIDO_PROACTIVE_THRESHOLD"] = "0.3"
os.environ["HWIDO_PROACTIVE_HIGH_THRESHOLD"] = "0.7"
os.environ["HWIDO_FEP_EMA_ALPHA"] = "0.15"


class MockMemory:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._kv: dict = {}

    def get_system_kv(self, key: str, default: str = "") -> str:
        return self._kv.get(key, default)

    def set_system_kv(self, key: str, value: str) -> None:
        self._kv[key] = value

    def get_recent_dialogue_turns(self, limit: int = 12) -> list:
        return []


def main() -> int:
    print("=== 1단계: import ===")
    import hwido_free_energy
    import hwido_brain
    import hwido_main
    import hwido_global_workspace

    print("v31.0 ok")

    print("\n=== P1 라플라스 / surprise 상한 ===")
    from hwido_free_energy import (
        FreeEnergyMinimizer,
        PredictiveModel,
        laplace_distribution,
        MAX_SURPRISE_NATS,
    )

    mini = FreeEnergyMinimizer()
    empty_pred = laplace_distribution({k: 0.0 for k in hwido_free_energy.INTENT_LABELS})
    s0 = mini.compute_surprise(empty_pred, "question")
    assert math.isfinite(s0) and s0 < MAX_SURPRISE_NATS, f"empty surprise={s0}"
    print(f"  empty corpus surprise={s0:.3f} (finite, < {MAX_SURPRISE_NATS})")

    print("\n=== 3단계: 10x question 패턴 ===")
    td = tempfile.mkdtemp()
    db = os.path.join(td, "test.db")
    open(db, "wb").close()
    mm = MockMemory(db)
    from hwido_free_energy import ensure_belief_schema, record_prediction_error

    ensure_belief_schema(db)
    model = PredictiveModel(mm)
    dist_before = model.predict_next_master_intent([])
    q_before = dist_before.get("question", 0.0)

    for i in range(10):
        text = "오늘 일정 알려줘"
        mm.set_system_kv(
            "hwido_fep_pending_prediction",
            __import__("json").dumps(
                {"distribution": dist_before, "precision": 0.2, "ts": "t"},
                ensure_ascii=False,
            ),
        )
        model.append_observed_intent(text)
        dist_before = model.predict_next_master_intent(model._intent_history())

    dist_after = model.predict_next_master_intent(model._intent_history())
    q_after = dist_after.get("question", 0.0)
    print(f"  question 비중: {q_before:.3f} -> {q_after:.3f}")
    ok10 = q_after >= 0.55
    print(f"  10회 후 question>=0.55: {ok10}")

    print("\n=== 4단계: novel 패턴 surprise ===")
    mm2 = MockMemory(db)
    mm2._kv = dict(mm._kv)
    ensure_belief_schema(db)
    pred = model.predict_next_master_intent(["question"] * 10)
    for _ in range(5):
        mm2.set_system_kv(
            "hwido_fep_pending_prediction",
            __import__("json").dumps(
                {"distribution": pred, "precision": 0.6, "ts": "t"}, ensure_ascii=False
            ),
        )
        record_prediction_error(mm2, "오늘 일정 알려줘")
    mm2.set_system_kv(
        "hwido_fep_pending_prediction",
        __import__("json").dumps(
            {"distribution": pred, "precision": 0.6, "ts": "t"}, ensure_ascii=False
        ),
    )
    from hwido_free_energy import surprise_recent_average

    baseline5 = surprise_recent_average(mm2, 5)
    novel = "내 잠재의식의 가장 깊은 두려움을 분석해줘"
    surp = record_prediction_error(mm2, novel)
    avg5 = surprise_recent_average(mm2, 5)
    spike = (surp or 0) - baseline5
    print(f"  baseline5={baseline5:.3f} novel surprise={surp:.3f} spike={spike:.3f}")
    ok_spike = surp is not None and spike >= 1.0

    print("\n=== P2 구간 ===")
    from hwido_free_energy import select_proactive_utterance, precision_zone_label

    for p in (0.2, 0.5, 0.85):
        z = precision_zone_label(p)
        pro = select_proactive_utterance(mm, p, dist_after, mini)
        print(f"  prec={p:.2f} zone={z} proactive_len={len(pro)}")

    print("\n=== P3 인덱스 ===")
    conn = sqlite3.connect(db)
    idx = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='fep_surprise_events'"
    ).fetchall()
    conn.close()
    print(f"  indexes: {[r[0] for r in idx]}")
    has_idx = any("idx_fep_surprise_ts" in r[0] for r in idx)

    print("\n=== P5 자연어 ===")
    from hwido_natural_intent import detect_natural_intent

    for t in ("다음에 뭐할 것 같아?", "내 다음 행동 예측해줘"):
        print(f"  {t!r} -> {detect_natural_intent(t)}")

    print("\n=== P4 phi (active_inference 모듈) ===")
    from hwido_global_workspace import count_active_modules_from_payload, GlobalWorkspaceBus

    p = {
        "engine_used": "Groq",
        "persona_mode": "full",
        "pdf_axes_count": 2,
        "vdb_hits": 4,
        "fep_turn": True,
        "active_inference_active": True,
    }
    amap, n = count_active_modules_from_payload(p)
    print(f"  active_modules={n} active_inference={amap.get('active_inference')}")
    bus = GlobalWorkspaceBus()
    bus.merge_payload({**p, "user_input": "test", "response": "x" * 400, "quality_pass": True})
    r = bus.broadcast_cycle(p)
    print(f"  phi={r['phi']:.3f} (0.78 needs many modules+stages)")

    all_ok = ok10 and has_idx and ok_spike
    print(
        f"\n{'PASS' if all_ok else 'PARTIAL'} | "
        f"question={q_after:.3f}, surprise={surp:.3f}, phi={r['phi']:.3f}"
    )
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
