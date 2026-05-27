"""자가치유(v32.10) 동작·py314 hashing 인지 검증."""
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
    try:
        from hwido_runtime_env import load_runtime_overrides

        load_runtime_overrides()
    except Exception:
        pass

    checks = []
    try:
        from hwido_self_healing import (
            _enabled,
            auto_recovery_enabled,
            check_cognition_health,
            judge_and_recover,
        )

        checks.append({
            "name": "HWIDO_SELF_HEALING 활성",
            "ok": _enabled(),
        })
        checks.append({
            "name": "HWIDO_AUTO_RECOVERY 활성",
            "ok": auto_recovery_enabled(),
        })
        from hwido_kernel import MemoryManager

        mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
        r = check_cognition_health(mm)
        checks.append({
            "name": "check_cognition_health 실행",
            "ok": isinstance(r, dict),
            "stage": r.get("stage", 0),
            "phi": r.get("phi"),
            "surprise": r.get("surprise"),
            "backend": r.get("backend"),
            "actions": r.get("actions", []),
        })
        jr = judge_and_recover(mm, controller=None)
        checks.append({
            "name": "judge_and_recover 실행",
            "ok": isinstance(jr, dict) and jr.get("auto_recovery"),
            "signals": len(jr.get("signals") or []),
        })
        try:
            from hwido_runtime_env import is_py314_stable_profile

            if is_py314_stable_profile() and r.get("backend") == "hashing":
                checks.append({
                    "name": "py314 hashing 자가치유 인지",
                    "ok": "py314_hashing_stable" in (r.get("actions") or []),
                    "detail": "hashing을 오류가 아닌 안정 모드로 처리",
                })
        except Exception:
            pass
    except Exception as e:
        checks.append({"name": "자가치유", "ok": False, "detail": str(e)})

    try:
        src = (ROOT / "hwido_main.py").read_text(encoding="utf-8")
        checks.append({
            "name": "SelfHealing QTimer 통합",
            "ok": "_tick_self_healing" in src and "self_healing_timer" in src,
        })
        checks.append({
            "name": "judge_and_recover 메인 연동",
            "ok": "judge_and_recover" in src,
        })
    except Exception as e:
        checks.append({"name": "main 타이머", "ok": False, "detail": str(e)})

    passed = sum(1 for c in checks if c.get("ok"))
    report = {
        "version": "self-healing-verify",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }
    out = ROOT / "logs" / "self_healing_verify.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\n[자가치유] {passed}/{len(checks)} PASS")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
