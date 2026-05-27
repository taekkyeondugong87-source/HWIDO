"""v36 Sentient Imagination 완성도 리포트."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    checks = []
    for mod in (
        "hwido_default_mode_network",
        "hwido_imagination_engine",
        "hwido_episodic_memory",
        "hwido_emotional_resonance",
        "hwido_sentient_policy",
    ):
        try:
            __import__(mod)
            checks.append({"item": f"module {mod}", "ok": True})
        except Exception as e:
            checks.append({"item": f"module {mod}", "ok": False, "detail": str(e)})

    try:
        from hwido_default_mode_network import DefaultModeNetwork

        checks.append({"item": "DMN MODES", "ok": len(DefaultModeNetwork.MODES) == 5})
    except Exception as e:
        checks.append({"item": "DMN MODES", "ok": False, "detail": str(e)})

    try:
        from hwido_imagination_engine import ImaginationEngine

        checks.append(
            {"item": "Imagination MODES", "ok": len(ImaginationEngine.MODES) == 5}
        )
    except Exception as e:
        checks.append({"item": "Imagination MODES", "ok": False, "detail": str(e)})

    try:
        from hwido_intent_dispatcher import IntentDispatcher

        p = IntentDispatcher.PATTERNS
        ok = all(
            k in p
            for k in (
                "dmn_query",
                "imagine_request",
                "episodic_recall",
                "emotion_trend",
            )
        )
        checks.append({"item": "IntentDispatcher v36 patterns", "ok": ok})
    except Exception as e:
        checks.append({"item": "Intent patterns", "ok": False, "detail": str(e)})

    try:
        from hwido_unified_worker import UnifiedActionWorker

        ok = all(
            hasattr(UnifiedActionWorker, m)
            for m in (
                "_handle_dmn_query",
                "_handle_imagine_request",
                "_handle_episodic_recall",
                "_post_chat_memory",
            )
        )
        checks.append({"item": "UnifiedWorker v36 handlers", "ok": ok})
    except Exception as e:
        checks.append({"item": "Worker handlers", "ok": False, "detail": str(e)})

    try:
        from hwido_brain import CognitiveRouter

        checks.append(
            {
                "item": "Brain emotional hook",
                "ok": "build_emotion_system_block" in open(
                    ROOT / "hwido_brain.py", encoding="utf-8"
                ).read(),
            }
        )
    except Exception as e:
        checks.append({"item": "Brain hook", "ok": False, "detail": str(e)})

    env_ok = os.getenv("HWIDO_DMN", "1") == "1"
    checks.append({"item": "HWIDO_DMN default", "ok": env_ok})

    passed = sum(1 for c in checks if c.get("ok"))
    report = {
        "version": "v36.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }
    path = ROOT / "logs" / "v36_completion_report.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "logs" / "v36_progress.json").write_text(
        json.dumps({"v36_completion": report}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
