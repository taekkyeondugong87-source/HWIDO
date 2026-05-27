"""v40.1 — Multi-Provider + Model Freshness + Security 검증."""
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

    try:
        from hwido_model_catalog import CATALOG, check_user_model

        checks.append({
            "name": "모델 카탈로그 (≥8개)",
            "ok": len(CATALOG) >= 8,
            "detail": f"{len(CATALOG)}개 등록",
        })
        r = check_user_model("gemini", "gemini-2.0-flash")
        checks.append({
            "name": "gemini-2.0-flash deprecated 인식",
            "ok": r["status"] == "deprecated",
            "detail": r.get("warning", ""),
        })
    except Exception as e:
        checks.append({"name": "모델 카탈로그", "ok": False, "detail": str(e)})

    try:
        from hwido_brain import CognitiveRouter

        router = CognitiveRouter()
        for adapter in ("_try_cerebras", "_try_mistral", "_try_cohere"):
            checks.append({
                "name": f"어댑터 {adapter}",
                "ok": hasattr(router, adapter),
                "detail": "callable" if hasattr(router, adapter) else "missing",
            })
    except Exception as e:
        checks.append({"name": "Multi-provider 어댑터", "ok": False, "detail": str(e)})

    try:
        import keyring  # noqa: F401
        from hwido_totp import get_totp_secret_secure

        checks.append({
            "name": "keyring + get_totp_secret_secure",
            "ok": callable(get_totp_secret_secure),
            "detail": "보안 강화 OK",
        })
    except ImportError:
        checks.append({
            "name": "keyring",
            "ok": False,
            "detail": "py -m pip install keyring 필요",
        })
    except Exception as e:
        checks.append({"name": "keyring", "ok": False, "detail": str(e)})

    try:
        from hwido_model_catalog import autonomous_model_freshness_check
        from hwido_kernel import MemoryManager

        mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
        issues = autonomous_model_freshness_check(mm)
        checks.append({
            "name": "자율 모델 점검 작동",
            "ok": isinstance(issues, list),
            "detail": f"{len(issues)}건 발견",
        })
    except Exception as e:
        checks.append({"name": "자율 모델 점검", "ok": False, "detail": str(e)})

    try:
        boot_src = (ROOT / "hwido_main.py").read_text(encoding="utf-8")
        ok = "autonomous_model_freshness_check" in boot_src
        checks.append({
            "name": "Zero-Touch에 모델 점검 통합",
            "ok": ok,
            "detail": "main.py에 호출 존재" if ok else "미통합",
        })
    except Exception as e:
        checks.append({"name": "Zero-Touch 통합", "ok": False, "detail": str(e)})

    passed = sum(1 for c in checks if c["ok"])
    report = {
        "version": "v40.1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }

    out = ROOT / "logs" / "v401_completion_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    text = json.dumps(report, ensure_ascii=False, indent=2)
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        print(text)
    except (UnicodeEncodeError, AttributeError):
        print(json.dumps(report, ensure_ascii=True, indent=2))
    print(f"\n[v40.1] {passed}/{len(checks)} PASS")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
