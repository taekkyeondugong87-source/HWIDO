"""v35 완성도 리포트."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    checks = []
    for mod in (
        "hwido_cognitive_processor",
        "hwido_brain_v35",
        "hwido_auxiliary_tools",
    ):
        try:
            __import__(mod)
            checks.append({"item": f"module {mod}", "ok": True})
        except Exception as e:
            checks.append({"item": f"module {mod}", "ok": False, "detail": str(e)})

    try:
        from hwido_cognitive_processor import cognitive_processor_enabled

        checks.append(
            {
                "item": "v35 enabled default",
                "ok": cognitive_processor_enabled(),
            }
        )
    except Exception as e:
        checks.append({"item": "v35 enabled", "ok": False, "detail": str(e)})

    try:
        from hwido_brain_architecture import NeuralDataFlow, get_brain_architecture

        arch = get_brain_architecture()
        ok = hasattr(arch, "data_flow") and NeuralDataFlow is not None
        checks.append({"item": "NeuralDataFlow", "ok": ok})
    except Exception as e:
        checks.append({"item": "NeuralDataFlow", "ok": False, "detail": str(e)})

    try:
        from hwido_local_llm import OllamaLocalBrain

        ok = hasattr(OllamaLocalBrain, "polish_korean")
        checks.append({"item": "Ollama polish_korean", "ok": ok})
    except Exception as e:
        checks.append({"item": "Ollama polish", "ok": False, "detail": str(e)})

    try:
        from hwido_brain import CognitiveRouter

        ok = hasattr(CognitiveRouter, "_auxiliary_polish_v35")
        checks.append({"item": "Brain v35 cascade hooks", "ok": ok})
    except Exception as e:
        checks.append({"item": "Brain hooks", "ok": False, "detail": str(e)})

    passed = sum(1 for c in checks if c.get("ok"))
    report = {
        "version": "v35.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }
    path = ROOT / "logs" / "v35_completion_report.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
