"""실시간 임베딩·코퍼스 120% 배선 검증."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from hwido_corpus_leverage import (
        build_corpus_leverage_block,
        effective_rag_limits,
        leverage_ratio,
    )
    from hwido_embed_accelerator import (
        pulse_with_learning_enabled,
        realtime_embed_enabled,
        schedule_chunk_embedding,
    )
    from hwido_kernel import MemoryManager

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    ok = True

    def check(name: str, cond: bool) -> None:
        nonlocal ok
        print(f"  {'PASS' if cond else 'FAIL'} {name}")
        ok = ok and cond

    print("=== embed + corpus leverage wiring ===")
    check("realtime_embed_enabled", realtime_embed_enabled())
    check("pulse_with_learning", pulse_with_learning_enabled())
    check("leverage_ratio>=1.2", leverage_ratio() >= 1.2)
    vdb, graph, ax = effective_rag_limits(mm, "임베딩 PDF 학습")
    check("vdb_limit_boosted", vdb >= 9)
    check("graph_limit_boosted", graph >= 10)
    check("schedule_chunk_embedding_callable", callable(schedule_chunk_embedding))

    block = build_corpus_leverage_block(mm, "PDF 임베딩 진행률")
    check("leverage_block_or_empty", isinstance(block, str))

    import inspect

    src_k = (ROOT / "hwido_kernel.py").read_text(encoding="utf-8")
    check("kernel_schedule_hook", "schedule_chunk_embedding" in src_k)
    src_w = (ROOT / "hwido_unified_worker.py").read_text(encoding="utf-8")
    check("worker_leverage_block", "build_corpus_leverage_block" in src_w)
    src_b = (ROOT / "hwido_brain.py").read_text(encoding="utf-8")
    check("brain_effective_rag_limits", "effective_rag_limits" in src_b)
    src_m = (ROOT / "hwido_main.py").read_text(encoding="utf-8")
    check("main_embed_pulse", "run_learning_embed_pulse" in src_m)

    print(f"\nlimits vdb={vdb} graph={graph} axioms={ax} block_len={len(block)}")
    print("RESULT:", "ALL PASS" if ok else "SOME FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
