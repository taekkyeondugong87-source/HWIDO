"""v37 Local Sovereign Mind 완성도 리포트."""
from __future__ import annotations

import inspect
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    checks = []

    def _check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})
        print(f"[{'OK' if ok else 'FAIL'}] {name} {detail}")

    try:
        from hwido_context_filter import classify_input_layer, is_casual_small_talk

        _check("v37 context_filter", True)
        _check(
            "잡담 분류",
            is_casual_small_talk("오늘 날씨 좋다")
            and not is_casual_small_talk("양자얽힘 설명해줘"),
        )
        _check(
            "3-layer",
            classify_input_layer("오늘 날씨 좋다") == "reflex"
            and classify_input_layer("양자얽힘 설명해줘") == "reasoning",
        )
    except Exception as e:
        _check("v37 context_filter", False, str(e))

    try:
        from hwido_local_llm import strip_leak_for_master

        clean = strip_leak_for_master("tone: x oa+arxiv y")
        _check("메타 누출 필터", "tone:" not in clean and "oa+arxiv" not in clean)
    except Exception as e:
        _check("메타 누출 필터", False, str(e))

    try:
        from hwido_cognitive_processor import HwidoCognitiveProcessor

        src = inspect.getsource(HwidoCognitiveProcessor.think)
        _check("Cognitive 잡담 가드", "is_lightweight_chat" in src)
    except Exception as e:
        _check("Cognitive 잡담 가드", False, str(e))

    try:
        from hwido_unified_worker import UnifiedActionWorker

        _check("UnifiedWorker._reflex_reply", hasattr(UnifiedActionWorker, "_reflex_reply"))
    except Exception as e:
        _check("UnifiedWorker._reflex_reply", False, str(e))

    try:
        from hwido_brain import HWIDO_FACT_SYSTEM

        _check(
            "Brain FACT v37",
            "v37 잡담" in HWIDO_FACT_SYSTEM or "잡담·일상" in HWIDO_FACT_SYSTEM,
        )
    except Exception as e:
        _check("Brain FACT v37", False, str(e))

    try:
        from hwido_mind_controller import MindController, get_mind

        _check("MindController", MindController is not None and callable(get_mind))
    except Exception as e:
        _check("MindController", False, str(e))

    passed = sum(1 for c in checks if c["ok"])
    report = {
        "version": "v37.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }
    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    (log_dir / "v37_completion_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n[v37] {passed}/{len(checks)} PASS")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
