"""v44 Self-Evolving Sovereign Intelligence 완성도 검증."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _new_memory_manager():
    from hwido_kernel import MemoryManager

    tempdir = Path(tempfile.mkdtemp(prefix="hwido_v44_report_"))
    db_path = tempdir / "hwido_v44_report.db"
    mm = MemoryManager(str(db_path))
    setattr(mm, "_tempdir_guard", str(tempdir))
    return mm


def main() -> int:
    from dotenv import load_dotenv

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    load_dotenv(ROOT / ".env")
    checks = []

    for mod in (
        "hwido_version_registry",
        "hwido_embedding_health",
        "hwido_self_evolution_diagnostic",
        "hwido_observability",
        "hwido_knowledge_graph",
        "hwido_db_governance",
    ):
        try:
            __import__(mod)
            checks.append({"name": f"module {mod}", "ok": True})
        except ImportError as exc:
            checks.append({"name": f"module {mod}", "ok": False, "detail": str(exc)})

    try:
        from hwido_version_registry import (
            VERSION_MANIFEST,
            current_runtime_version,
            feature_status,
        )

        runtime = current_runtime_version()
        features = feature_status()
        checks.append(
            {
                "name": "버전 레지스트리",
                "ok": "v44.0" in runtime and len(VERSION_MANIFEST) >= 20,
                "detail": f"{len(features)}개 기능 매핑",
            }
        )
    except Exception as exc:
        checks.append({"name": "버전 레지스트리", "ok": False, "detail": str(exc)})

    try:
        import sqlite3

        from hwido_db_governance import DBGovernor
        from hwido_embedding_health import EmbeddingHealthMonitor
        from hwido_knowledge_graph import KnowledgeGraph
        from hwido_observability import MetricsCollector
        from hwido_self_evolution_diagnostic import SelfEvolutionEngine

        mm = _new_memory_manager()
        EmbeddingHealthMonitor(mm)
        SelfEvolutionEngine(mm)
        MetricsCollector(mm)
        KnowledgeGraph(mm)
        DBGovernor(mm)

        with sqlite3.connect(mm.db_path) as conn:
            for table in (
                "embedding_health_log",
                "evolution_trajectory",
                "metrics_timeseries",
                "kg_nodes",
                "kg_edges",
                "integration_notes_archive",
            ):
                row = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                    (table,),
                ).fetchone()
                checks.append({"name": f"DB table {table}", "ok": row is not None})
    except Exception as exc:
        checks.append({"name": "DB schema v44", "ok": False, "detail": str(exc)})

    try:
        from hwido_embedding_health import EmbeddingHealthMonitor

        mm = _new_memory_manager()
        monitor = EmbeddingHealthMonitor(mm)
        status = monitor.check_now(track_failure=False)
        checks.append(
            {
                "name": "임베딩 건강 진단",
                "ok": status.backend != "",
                "detail": f"backend={status.backend}, degraded={status.is_degraded}",
            }
        )
    except Exception as exc:
        checks.append({"name": "임베딩 건강 진단", "ok": False, "detail": str(exc)})

    try:
        from hwido_self_evolution_diagnostic import SelfEvolutionEngine

        mm = _new_memory_manager()
        engine = SelfEvolutionEngine(mm)
        diag = engine.diagnose_and_boost()
        checks.append(
            {
                "name": "자가 진화 진단",
                "ok": diag is not None and diag.weakest in ("IQ", "EQ", "AQ", "CQ", "MQ", "FQ"),
                "detail": f"약점={diag.weakest if diag else 'N/A'}",
            }
        )
    except Exception as exc:
        checks.append({"name": "자가 진화 진단", "ok": False, "detail": str(exc)})

    try:
        from hwido_knowledge_graph import KnowledgeGraph

        mm = _new_memory_manager()
        kg = KnowledgeGraph(mm)
        sample = "양자얽힘은 두 입자 사이의 비국소적 상관관계를 나타내는 현상이다."
        concepts = kg.extract_concepts(sample)
        edges = kg.ingest_text(sample, "test")
        checks.append(
            {
                "name": "지식 그래프 추출",
                "ok": len(concepts) >= 3 and edges >= 1,
                "detail": f"{len(concepts)}개 개념, {edges}개 엣지",
            }
        )
    except Exception as exc:
        checks.append({"name": "지식 그래프 추출", "ok": False, "detail": str(exc)})

    try:
        from hwido_observability import MetricsCollector

        mm = _new_memory_manager()
        collector = MetricsCollector(mm)
        for idx in range(12):
            collector.record_response_latency(0.4 + (idx * 0.05), "test")
            collector.record_engine_call("test_engine", success=(idx % 4 != 0))
        pct = collector.get_latency_percentiles()
        flushed = collector.flush_to_db()
        checks.append(
            {
                "name": "메트릭 수집/플러시",
                "ok": pct.get("p95") is not None and flushed >= 4,
                "detail": f"samples={int(pct.get('samples', 0))}, flushed={flushed}",
            }
        )
    except Exception as exc:
        checks.append({"name": "메트릭 수집/플러시", "ok": False, "detail": str(exc)})

    try:
        from hwido_db_governance import DBGovernor

        mm = _new_memory_manager()
        governor = DBGovernor(mm)
        stats = governor.get_db_stats()
        checks.append(
            {"name": "DB 거버넌스 보고", "ok": "DB 상태" in stats, "detail": stats.splitlines()[0]}
        )
    except Exception as exc:
        checks.append({"name": "DB 거버넌스 보고", "ok": False, "detail": str(exc)})

    try:
        main_src = (ROOT / "hwido_main.py").read_text(encoding="utf-8")
        for cmd in (
            "!버전",
            "!임베딩상태",
            "!진화궤적",
            "!즉시진화",
            "!메트릭",
            "!그래프",
            "!지식그래프",
            "!DB상태",
            "!DB정리",
        ):
            checks.append({"name": f"HUD {cmd}", "ok": cmd in main_src})
    except Exception as exc:
        checks.append({"name": "HUD 명령", "ok": False, "detail": str(exc)})

    try:
        hud_src = (ROOT / "hwido_ui_hud.py").read_text(encoding="utf-8")
        checks.append(
            {
                "name": "HUD 버전 타이틀 통합",
                "ok": "short_runtime_version" in hud_src,
            }
        )
    except Exception as exc:
        checks.append({"name": "HUD 버전 타이틀 통합", "ok": False, "detail": str(exc)})

    passed = sum(1 for item in checks if item.get("ok"))
    report = {
        "version": "v44.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }

    out = ROOT / "logs" / "v44_completion_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\n[v44] {passed}/{len(checks)} PASS")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
