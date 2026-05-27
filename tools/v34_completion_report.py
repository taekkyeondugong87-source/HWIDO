"""v34 Independent Lifeform — 검증 리포트 JSON."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"item": name, "ok": ok, "detail": detail}


def main() -> int:
    checks: list[dict] = []

    for mod in (
        "hwido_local_brain_manager",
        "hwido_brain_visualization",
        "hwido_local_embeddings",
        "hwido_reasoning_core",
        "hwido_metacognition",
        "hwido_curiosity_engine",
        "hwido_brain_architecture",
    ):
        p = ROOT / f"{mod}.py"
        checks.append(_check(f"module {mod}", p.is_file(), str(p)))

    try:
        from hwido_local_embeddings import get_status, _ensure_bge_m3_first_boot

        _ensure_bge_m3_first_boot()
        st = get_status()
        be = st.get("backend", "")
        checks.append(
            _check(
                "E-2 임베딩",
                be in ("sentence-transformers", "onnxruntime"),
                f"backend={be}",
            )
        )
    except Exception as e:
        checks.append(_check("E-2 임베딩", False, str(e)))

    try:
        from hwido_local_brain_manager import LocalBrainManager

        mgr = LocalBrainManager()
        checks.append(
            _check(
                "E-1 Ollama 바이너리",
                mgr.find_ollama_binary() is not None,
                f"serve_running={mgr.is_serve_running()}",
            )
        )
    except Exception as e:
        checks.append(_check("E-1 Ollama", False, str(e)))

    try:
        from hwido_reasoning_core import HwidoReasoningCore, _reasoning_enabled
        from hwido_kernel import MemoryManager

        if _reasoning_enabled():
            mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
            r = HwidoReasoningCore(mm).reason(
                "사람과 의사소통에서 가장 중요한게 뭐야?", depth="deep"
            )
            ok = bool(r and len(r) >= 60 and "단편을 모아" not in r)
            checks.append(
                _check("E-1 ReasoningCore deep", ok, f"len={len(r or '')}")
            )
        else:
            checks.append(_check("E-1 ReasoningCore", False, "disabled"))
    except Exception as e:
        checks.append(_check("E-1 ReasoningCore", False, str(e)))

    try:
        from hwido_brain_architecture import get_brain_architecture

        arch = get_brain_architecture()
        checks.append(
            _check(
                "B-1 시냅스",
                hasattr(arch, "synapse"),
                arch.synapse.get_report()[:80],
            )
        )
    except Exception as e:
        checks.append(_check("B-1 시냅스", False, str(e)))

    try:
        from hwido_metacognition import MetacognitionLoop
        from hwido_kernel import MemoryManager

        mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
        mc = MetacognitionLoop(mm)
        mode = mc.select_response_mode(mc.assess_self_state(), "안녕")
        checks.append(_check("B-2 메타인지 concise", mode == "concise", mode))
    except Exception as e:
        checks.append(_check("B-2 메타인지", False, str(e)))

    progress_path = ROOT / "logs" / "v34_progress.json"
    if progress_path.is_file():
        checks.append(_check("v34_progress.json", True, str(progress_path)))

    passed = sum(1 for c in checks if c["ok"])
    report = {
        "version": "v34.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }
    out = ROOT / "logs" / "v34_completion_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if passed >= len(checks) - 2 else 1


if __name__ == "__main__":
    raise SystemExit(main())
