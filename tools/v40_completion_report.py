"""v40 — 초인 척도·자율 진화·무손 운영·보안 통합 검증."""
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
    load_dotenv(ROOT / "logs" / "hwido_runtime_overrides.env")

    checks = []

    try:
        from hwido_six_quotients import TranshumanScale, compute_current_quotients
        from hwido_kernel import MemoryManager

        scale = TranshumanScale()
        mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
        q = compute_current_quotients(mm)
        checks.append(
            {
                "item": "transhuman scale (unbounded)",
                "ok": q.iq >= 0,
                "detail": f"IQ={q.iq:.1f} label={scale.label(q.iq)}",
            }
        )
    except Exception as e:
        checks.append({"item": "transhuman scale", "ok": False, "detail": str(e)})

    try:
        from hwido_evolution_engine import EvolutionEngine, get_evolution_engine

        _ = EvolutionEngine
        _ = get_evolution_engine
        checks.append({"item": "EvolutionEngine module", "ok": True})
    except Exception as e:
        checks.append({"item": "EvolutionEngine", "ok": False, "detail": str(e)})

    try:
        from hwido_main import HwidoOSController

        ok = hasattr(HwidoOSController, "_v40_zero_touch_boot_sequence")
        checks.append({"item": "Zero-Touch Boot", "ok": ok})
    except Exception as e:
        checks.append({"item": "Zero-Touch Boot", "ok": False, "detail": str(e)})

    try:
        from hwido_brain import CognitiveRouter

        ok = "_v40_pre_response_check" in dir(CognitiveRouter)
        checks.append({"item": "Pre-Response Self-Check", "ok": ok})
    except Exception as e:
        checks.append({"item": "Pre-Response", "ok": False, "detail": str(e)})

    try:
        from tools.v40_security_audit import run_audit

        sec = run_audit(silent=True)
        ok = sec.get("overall") in ("PASS", "WARN")
        checks.append(
            {
                "item": "security audit",
                "ok": ok,
                "detail": f"{sec.get('overall')} (HIGH={sec.get('high_count')})",
            }
        )
    except Exception as e:
        checks.append({"item": "security audit", "ok": False, "detail": str(e)})

    try:
        from hwido_output_sanitizer import v38_sanitize_for_master

        clean = v38_sanitize_for_master(
            "test sk-abcdefghijklmnopqrstuvwxyz1234", ""
        )
        ok = "sk-abc" not in clean
        checks.append(
            {
                "item": "API key response block",
                "ok": ok,
                "detail": "redacted" if ok else "leak",
            }
        )
    except Exception as e:
        checks.append({"item": "API key block", "ok": False, "detail": str(e)})

    passed = sum(1 for c in checks if c["ok"])
    report = {
        "version": "v40.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }

    out = ROOT / "logs" / "v40_completion_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\n[v40] {passed}/{len(checks)} PASS")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
