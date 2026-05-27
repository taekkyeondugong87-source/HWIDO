"""v34 독립성 시뮬 — 외부 API 0개 환경에서 Brain·ReasoningCore 검증."""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

FORBIDDEN = (
    "단편을 모아",
    "단편을 모아 말씀",
)
CANONICAL_Q = "사람과 의사소통에서 가장 중요한게 뭐야?"
MIN_CHARS_DEEP = 200
MIN_CHARS_ANY = 60

_CLOUD_KEYS = (
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
)


def _strip_cloud_keys() -> dict[str, str]:
    saved = {}
    for k in _CLOUD_KEYS:
        if k in os.environ:
            saved[k] = os.environ[k]
        os.environ.pop(k, None)
    os.environ["HWIDO_REASONING_CORE"] = "1"
    os.environ["HWIDO_METACOGNITION"] = "1"
    os.environ["HWIDO_CASCADE_CLOUD_BUDGET_SEC"] = "4"
    os.environ["HWIDO_GEMINI_TIMEOUT_SEC"] = "2"
    os.environ["HWIDO_GROQ_TIMEOUT_SEC"] = "2"
    os.environ["HWIDO_OPENROUTER_TIMEOUT_SEC"] = "2"
    os.environ["HWIDO_LOCAL_LLM_FALLBACK_TIMEOUT_SEC"] = "12"
    return saved


def _restore_cloud_keys(saved: dict[str, str]) -> None:
    for k in _CLOUD_KEYS:
        os.environ.pop(k, None)
    for k, v in saved.items():
        os.environ[k] = v


def _korean_ratio(text: str) -> float:
    if not text:
        return 0.0
    hangul = len(re.findall(r"[가-힣]", text))
    return hangul / max(1, len(text))


def _check_response(label: str, text: str, min_chars: int) -> dict:
    t = (text or "").strip()
    forbidden_hit = [f for f in FORBIDDEN if f in t]
    ok = (
        len(t) >= min_chars
        and not forbidden_hit
        and "마스터" in t
        and _korean_ratio(t) >= 0.25
    )
    return {
        "label": label,
        "ok": ok,
        "chars": len(t),
        "korean_ratio": round(_korean_ratio(t), 3),
        "forbidden": forbidden_hit,
        "preview": t[:280] + ("…" if len(t) > 280 else ""),
    }


async def _run_brain_cascade(mm) -> dict:
    from hwido_brain import HwidoBrain

    brain = HwidoBrain()
    brain.attach_memory(mm)
    router = brain.router
    router.gemini_api_key = ""
    router.groq_api_key = ""
    router.openrouter_api_key = ""

    t0 = time.time()
    try:
        out = await router.generate_synthesis(
            CANONICAL_Q,
            context_axioms="",
            system_state="",
        )
    except Exception as e:
        return {
            "ok": False,
            "error": f"{type(e).__name__}: {e}",
            "engine": getattr(router, "active_engine", "?"),
            "elapsed_sec": round(time.time() - t0, 2),
        }
    engine = getattr(router, "active_engine", "") or ""
    independent = any(
        x in engine.lower()
        for x in (
            "local",
            "reasoning",
            "synth",
            "자체",
            "ollama",
            "qwen",
            "hwidocore",
            "본체",
        )
    )
    chk = _check_response("brain_cascade", out, MIN_CHARS_DEEP)
    chk["engine"] = engine
    chk["elapsed_sec"] = round(time.time() - t0, 2)
    chk["independent_engine"] = independent
    chk["ok"] = chk["ok"] and independent
    return chk


def _run_reasoning_deep(mm) -> dict:
    from hwido_reasoning_core import HwidoReasoningCore

    t0 = time.time()
    out = HwidoReasoningCore(mm).reason(CANONICAL_Q, depth="deep")
    chk = _check_response("reasoning_core_deep", out or "", MIN_CHARS_ANY)
    chk["elapsed_sec"] = round(time.time() - t0, 2)
    return chk


def _ollama_status() -> dict:
    try:
        from hwido_local_brain_manager import LocalBrainManager

        mgr = LocalBrainManager()
        return {
            "binary": bool(mgr.find_ollama_binary()),
            "serve_running": mgr.is_serve_running(),
            "models": mgr.list_installed_models()[:6],
        }
    except Exception as e:
        return {"error": str(e)}


def _embed_status() -> dict:
    try:
        from hwido_local_embeddings import get_status, is_quality_backend

        st = get_status()
        return {
            "backend": st.get("backend"),
            "model": st.get("model"),
            "quality": is_quality_backend(),
        }
    except Exception as e:
        return {"error": str(e)}


def main() -> int:
    saved = _strip_cloud_keys()
    print("[v34 독립성 시뮬] 외부 API 키 제거 — GEMINI/GROQ/OpenRouter=0")
    results: dict = {
        "version": "v34.0",
        "simulated_at": datetime.now(timezone.utc).isoformat(),
        "cloud_keys_stripped": True,
        "query": CANONICAL_Q,
        "ollama": _ollama_status(),
        "embedding": _embed_status(),
        "checks": [],
    }
    try:
        from hwido_kernel import MemoryManager

        mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))

        rc = _run_reasoning_deep(mm)
        results["checks"].append(rc)
        print(f"\n[ReasoningCore] ok={rc['ok']} len={rc['chars']} ({rc['elapsed_sec']}s)")
        print(rc.get("preview", ""))

        try:
            bc = asyncio.run(_run_brain_cascade(mm))
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            bc = loop.run_until_complete(_run_brain_cascade(mm))
            loop.close()
        results["checks"].append(bc)
        print(
            f"\n[Brain 케스케이드] ok={bc['ok']} engine={bc.get('engine')} "
            f"len={bc.get('chars')} ({bc.get('elapsed_sec')}s)"
        )
        print(bc.get("preview", ""))

        passed = sum(1 for c in results["checks"] if c.get("ok"))
        total = len(results["checks"])
        results["passed"] = passed
        results["total"] = total
        results["sim_pass"] = passed >= 1 and any(
            c.get("ok") for c in results["checks"] if c["label"] == "brain_cascade"
        ) or (
            passed >= 2
        )
        # E-1 spec: brain OR reasoning ≥200 for canonical
        deep_ok = any(
            c.get("ok") and c.get("chars", 0) >= MIN_CHARS_DEEP
            for c in results["checks"]
        )
        results["e1_deep_response"] = deep_ok

    finally:
        _restore_cloud_keys(saved)

    out_path = ROOT / "logs" / "v34_independence_sim.json"
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n=== 결과: {results.get('passed', 0)}/{results.get('total', 0)} "
          f"sim_pass={results.get('sim_pass')} deep≥200={results.get('e1_deep_response')} ===")
    print(f"저장: {out_path}")
    return 0 if results.get("sim_pass") else 1


if __name__ == "__main__":
    raise SystemExit(main())
