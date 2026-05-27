"""v42 Linguistic Embodiment 완성도 검증."""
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

    for mod in ("hwido_linguistic_embodiment", "hwido_language_resource_guide"):
        try:
            __import__(mod)
            checks.append({"name": f"module {mod}", "ok": True})
        except ImportError as e:
            checks.append({"name": f"module {mod}", "ok": False, "detail": str(e)})

    try:
        import sqlite3

        from hwido_linguistic_embodiment import ensure_embodiment_schema

        db_path = str(ROOT / "hwido_agi_memory.db")
        schema_ok = ensure_embodiment_schema(db_path)
        conn = sqlite3.connect(db_path, timeout=8)
        for table in ("linguistic_patterns", "sentence_templates"):
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            checks.append(
                {
                    "name": f"DB table {table}",
                    "ok": row is not None,
                    "detail": "locked" if not row and not schema_ok else "",
                }
            )
        conn.close()
    except Exception as e:
        checks.append({"name": "DB schema", "ok": False, "detail": str(e)})

    try:
        from hwido_linguistic_embodiment import LinguisticEmbodimentEngine

        class _MM:
            db_path = str(ROOT / "hwido_agi_memory.db")

        engine = LinguisticEmbodimentEngine(_MM())
        sample = (
            "마스터, 정말 좋은 날이네요. 이런 날엔 산책하고 싶어져요. "
            "어떻게 생각하세요?"
        )
        patterns = engine.extract_patterns_from_text(sample, "test")
        checks.append(
            {
                "name": "패턴 추출",
                "ok": len(patterns) >= 1,
                "detail": f"{len(patterns)}개 추출",
            }
        )
    except Exception as e:
        checks.append({"name": "패턴 추출", "ok": False, "detail": str(e)})

    try:
        src = (ROOT / "hwido_cognitive_processor.py").read_text(encoding="utf-8")
        checks.append(
            {
                "name": "Cognitive 통합",
                "ok": "linguistic_embodiment" in src
                or "LinguisticEmbodimentEngine" in src
                or "build_opening_line" in src,
            }
        )
    except Exception as e:
        checks.append({"name": "Cognitive 통합", "ok": False, "detail": str(e)})

    try:
        src = (ROOT / "hwido_main.py").read_text(encoding="utf-8")
        checks.append({"name": "HUD !언어자료 명령", "ok": "!언어자료" in src})
        checks.append({"name": "HUD !언어학습 명령", "ok": "!언어학습" in src})
    except Exception as e:
        checks.append({"name": "HUD 명령", "ok": False, "detail": str(e)})

    passed = sum(1 for c in checks if c.get("ok"))
    report = {
        "version": "v42.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }

    out = ROOT / "logs" / "v42_completion_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\n[v42] {passed}/{len(checks)} PASS")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
