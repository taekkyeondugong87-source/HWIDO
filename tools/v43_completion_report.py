"""v43 Domain Embodiment 완성도 검증."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")

    checks = []

    for mod in (
        "hwido_reasoning_embodiment",
        "hwido_computation_embodiment",
        "hwido_stock_embodiment",
        "hwido_advanced_resource_guide",
    ):
        try:
            __import__(mod)
            checks.append({"name": f"module {mod}", "ok": True})
        except ImportError as e:
            checks.append({"name": f"module {mod}", "ok": False, "detail": str(e)})

    db_path = str(ROOT / "hwido_agi_memory.db")
    try:
        import sqlite3

        from hwido_computation_embodiment import ensure_computation_schema
        from hwido_reasoning_embodiment import ensure_reasoning_schema
        from hwido_stock_embodiment import ensure_stock_schema

        _db = db_path

        class _MM:
            db_path = _db

        from hwido_computation_embodiment import ComputationEmbodimentEngine
        from hwido_reasoning_embodiment import ReasoningEmbodimentEngine
        from hwido_stock_embodiment import StockEmbodimentEngine

        ReasoningEmbodimentEngine(_MM())
        ComputationEmbodimentEngine(_MM())
        StockEmbodimentEngine(_MM())

        conn = sqlite3.connect(db_path, timeout=8)
        for table in (
            "reasoning_patterns",
            "cot_traces",
            "computation_skills",
            "calculation_history",
            "stock_knowledge",
            "market_observations",
        ):
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            checks.append({"name": f"DB table {table}", "ok": row is not None})
        conn.close()
    except Exception as e:
        checks.append({"name": "DB schema", "ok": False, "detail": str(e)})

    try:
        from hwido_reasoning_embodiment import ReasoningEmbodimentEngine

        _db = db_path

        class _MM:
            db_path = _db

        engine = ReasoningEmbodimentEngine(_MM())
        sample = (
            "왜냐하면 시장은 변동성이 크기 때문에, 따라서 분산투자가 필요하다."
        )
        patterns = engine.extract_reasoning_patterns(sample, "test")
        checks.append(
            {
                "name": "추론 패턴 추출",
                "ok": len(patterns) >= 1,
                "detail": f"{len(patterns)}개",
            }
        )
    except Exception as e:
        checks.append({"name": "추론 패턴 추출", "ok": False, "detail": str(e)})

    try:
        from hwido_computation_embodiment import SafeCalculator

        result = SafeCalculator.evaluate("100 + 50 * 2")
        checks.append(
            {
                "name": "SafeCalculator",
                "ok": result == 200.0,
                "detail": f"100+50*2={result}",
            }
        )
    except Exception as e:
        checks.append({"name": "SafeCalculator", "ok": False, "detail": str(e)})

    try:
        from hwido_stock_embodiment import StockEmbodimentEngine

        _db = db_path

        class _MM:
            db_path = _db

        engine = StockEmbodimentEngine(_MM())
        stats = engine.get_corpus_stats()
        total = sum(stats.values())
        checks.append(
            {
                "name": "주식 용어 시드",
                "ok": total >= 30,
                "detail": f"총 {total}개 용어",
            }
        )
    except Exception as e:
        checks.append({"name": "주식 용어 시드", "ok": False, "detail": str(e)})

    try:
        src = (ROOT / "hwido_main.py").read_text(encoding="utf-8")
        for cmd in (
            "!추론자료",
            "!연산자료",
            "!주식자료",
            "!추론학습",
            "!연산학습",
            "!주식학습",
        ):
            checks.append({"name": f"HUD {cmd}", "ok": cmd in src})
        cog = (ROOT / "hwido_cognitive_processor.py").read_text(encoding="utf-8")
        checks.append(
            {
                "name": "Cognitive v43 통합",
                "ok": "_domain_embodiment_context" in cog,
            }
        )
    except Exception as e:
        checks.append({"name": "HUD 명령", "ok": False, "detail": str(e)})

    passed = sum(1 for c in checks if c.get("ok"))
    report = {
        "version": "v43.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }

    out = ROOT / "logs" / "v43_completion_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\n[v43] {passed}/{len(checks)} PASS")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
