"""v44 자가 진화 단위 테스트."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _new_memory_manager():
    from hwido_kernel import MemoryManager

    tempdir = Path(tempfile.mkdtemp(prefix="hwido_v44_test_"))
    db_path = tempdir / "hwido_v44_test.db"
    mm = MemoryManager(str(db_path))
    setattr(mm, "_tempdir_guard", str(tempdir))
    return mm


def test_version_registry():
    from hwido_version_registry import VERSION_MANIFEST, current_runtime_version

    version = current_runtime_version()
    assert "v44.0" in version
    assert len(VERSION_MANIFEST) >= 20
    print(f"[PASS] 버전: {version}")


def test_embedding_health():
    from hwido_embedding_health import EmbeddingHealthMonitor

    mm = _new_memory_manager()
    monitor = EmbeddingHealthMonitor(mm)
    status = monitor.check_now(track_failure=False)
    assert status.backend != ""
    print(f"[PASS] 임베딩 상태: {status.backend}")


def test_self_evolution():
    from hwido_self_evolution_diagnostic import SelfEvolutionEngine

    mm = _new_memory_manager()
    engine = SelfEvolutionEngine(mm)
    diag = engine.diagnose_and_boost()
    assert diag is not None
    assert diag.weakest in ("IQ", "EQ", "AQ", "CQ", "MQ", "FQ")
    print(f"[PASS] 자가 진단: 약점={diag.weakest}, 평균={diag.average:.1f}")


def test_knowledge_graph():
    from hwido_knowledge_graph import KnowledgeGraph

    mm = _new_memory_manager()
    kg = KnowledgeGraph(mm)
    text = "주식 시장에서 PER과 PBR은 중요한 평가 지표입니다."
    concepts = kg.extract_concepts(text)
    assert len(concepts) >= 3
    edges = kg.ingest_text(text, "test")
    assert edges >= 1
    print(f"[PASS] KG: {len(concepts)}개념, {edges}엣지")


def test_metrics_collector():
    from hwido_observability import MetricsCollector

    mm = _new_memory_manager()
    collector = MetricsCollector(mm)
    for idx in range(20):
        collector.record_response_latency(0.5 + (idx * 0.1), "test_engine")
        collector.record_engine_call("test_engine", idx % 3 != 0)
    pct = collector.get_latency_percentiles()
    flushed = collector.flush_to_db()
    assert pct.get("p50") is not None
    assert flushed >= 4
    print(f"[PASS] 메트릭: p50={pct['p50']:.2f}s, flushed={flushed}")


def test_db_governor():
    from hwido_db_governance import DBGovernor

    mm = _new_memory_manager()
    governor = DBGovernor(mm)
    stats = governor.get_db_stats()
    assert "DB 상태" in stats
    print("[PASS] DB 거버너")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    test_version_registry()
    test_embedding_health()
    test_self_evolution()
    test_knowledge_graph()
    test_metrics_collector()
    test_db_governor()
    print("\n[v44] 모든 단위 테스트 PASS")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)
