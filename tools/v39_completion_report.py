"""v39 Six-Quotient Sovereign Mind — 완성도 보고."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")

    from hwido_kernel import MemoryManager
    from hwido_six_quotients import (
        build_quotient_report,
        compute_current_quotients,
        ensure_quotient_schema,
    )

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    ensure_quotient_schema(mm.db_path)
    checks = []

    t0 = time.perf_counter()
    q = compute_current_quotients(mm)
    elapsed_ms = (time.perf_counter() - t0) * 1000
    checks.append(
        {
            "name": "compute_current_quotients",
            "ok": elapsed_ms < 500 and q.average() > 50,
            "detail": f"{elapsed_ms:.1f}ms, avg={q.average():.1f}",
        }
    )

    try:
        from hwido_local_embeddings import get_status, probe_local_embed

        probe_local_embed(mm)
        be = get_status().get("backend", "")
        checks.append(
            {
                "name": "임베딩 BGE-M3",
                "ok": be in ("sentence-transformers", "onnxruntime"),
                "detail": f"backend={be}",
            }
        )
    except Exception as e:
        checks.append({"name": "임베딩", "ok": False, "detail": str(e)})

    try:
        from hwido_intent_dispatcher import get_dispatcher

        d = get_dispatcher(mm)
        t0 = time.perf_counter()
        for _ in range(100):
            d.classify_with_sub_intent("내 지수 보여줘")
        elapsed_ms = (time.perf_counter() - t0) * 10
        checks.append(
            {
                "name": "의도 분류 ≤5ms",
                "ok": elapsed_ms < 5,
                "detail": f"{elapsed_ms:.2f}ms 평균",
            }
        )
    except Exception as e:
        checks.append({"name": "의도 분류", "ok": False, "detail": str(e)})

    try:
        from hwido_life_cycle import LIFE_PHASES

        checks.append(
            {
                "name": "LifeCycle 13요소",
                "ok": len(LIFE_PHASES) >= 13,
                "detail": f"phases={len(LIFE_PHASES)}",
            }
        )
    except Exception as e:
        checks.append({"name": "LifeCycle", "ok": False, "detail": str(e)})

    import sqlite3

    try:
        with sqlite3.connect(mm.db_path, timeout=5) as conn:
            rows = conn.execute("SELECT COUNT(*) FROM six_quotients").fetchone()
        checks.append(
            {
                "name": "six_quotients 테이블",
                "ok": rows is not None,
                "detail": f"rows={rows[0] if rows else 0}",
            }
        )
    except Exception as e:
        checks.append({"name": "DB schema", "ok": False, "detail": str(e)})

    passed = sum(1 for c in checks if c["ok"])
    report = {
        "version": "v39.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
        "quotients": q.to_dict(),
        "report_text": build_quotient_report(mm),
    }
    out = ROOT / "logs" / "v39_completion_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[v39] {passed}/{len(checks)} PASS -> {out}")
    for c in checks:
        mark = "OK" if c["ok"] else "FAIL"
        print(f"  [{mark}] {c['name']}: {c['detail']}")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
