"""v44 통합 회귀 테스트 -- 모든 버전 검증 1-shot 실행."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

VERIFICATION_SCRIPTS = [
    ("v34b", "tools/verify_v34b_fixes.py"),
    ("v39", "tools/v39_completion_report.py"),
    ("v40.1", "tools/v401_completion_report.py"),
    ("v42", "tools/v42_completion_report.py"),
    ("v43", "tools/v43_completion_report.py"),
    ("v44", "tools/v44_completion_report.py"),
]

UNIT_TESTS = [
    "tests/test_v34_independence.py",
    "tests/test_natural_work_orders.py",
    "tests/test_v39_six_quotients.py",
    "tests/test_v42_embodiment.py",
    "tests/test_v43_domain_embodiment.py",
    "tests/test_v44_evolution.py",
]


def run_script(path: str) -> dict:
    full_path = ROOT / path
    if not full_path.is_file():
        return {"path": path, "status": "missing", "ok": False}
    try:
        start = time.time()
        result = subprocess.run(
            [sys.executable, str(full_path)],
            capture_output=True,
            text=True,
            timeout=180,
            encoding="utf-8",
            errors="replace",
            cwd=str(ROOT),
        )
        elapsed = time.time() - start
        return {
            "path": path,
            "status": "executed",
            "ok": result.returncode == 0,
            "return_code": result.returncode,
            "elapsed_sec": round(elapsed, 2),
            "stdout_tail": (result.stdout or "")[-800:],
            "stderr_tail": (result.stderr or "")[-400:],
        }
    except subprocess.TimeoutExpired:
        return {"path": path, "status": "timeout", "ok": False}
    except Exception as exc:
        return {"path": path, "status": "error", "ok": False, "error": str(exc)}


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    print("\n=== HWIDO v44 통합 회귀 테스트 ===\n")
    report = {
        "version": "v44.0",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "verification_scripts": [],
        "unit_tests": [],
    }

    print("[1/2] 버전별 검증 스크립트")
    for version, path in VERIFICATION_SCRIPTS:
        print(f"  실행: {version} ({path})")
        result = run_script(path)
        result["version"] = version
        report["verification_scripts"].append(result)
        status = "✅" if result["ok"] else ("❌" if result["status"] == "executed" else "⚠️")
        print(f"    {status} {result['status']} ({result.get('elapsed_sec', 0):.1f}s)")

    print("\n[2/2] 단위 테스트")
    for path in UNIT_TESTS:
        print(f"  실행: {path}")
        result = run_script(path)
        report["unit_tests"].append(result)
        status = "✅" if result["ok"] else "❌"
        print(f"    {status} {result['status']}")

    all_results = report["verification_scripts"] + report["unit_tests"]
    passed = sum(1 for result in all_results if result.get("ok"))
    total = len(all_results)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    report["passed"] = passed
    report["total"] = total
    report["pass_rate"] = round(100.0 * passed / max(1, total), 1)

    out = ROOT / "logs" / "v44_full_regression.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n=== 결과: {passed}/{total} PASS ({report['pass_rate']}%) ===")
    print(f"보고: {out}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
