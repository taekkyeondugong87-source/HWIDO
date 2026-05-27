"""v40.1 — Cerebras/Mistral/Cohere 키·라우터·케스케이드 연결 검증."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _mask(val: str) -> str:
    v = (val or "").strip()
    if len(v) < 8:
        return "(empty)"
    return f"{v[:4]}...{v[-4:]}"


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    try:
        from hwido_runtime_env import load_runtime_overrides

        load_runtime_overrides()
    except Exception:
        pass

    import os

    providers = {
        "gemini": os.getenv("GEMINI_API_KEY", ""),
        "groq": os.getenv("GROQ_API_KEY", ""),
        "openrouter": os.getenv("OPENROUTER_API_KEY", ""),
        "cerebras": os.getenv("CEREBRAS_API_KEY", ""),
        "mistral": os.getenv("MISTRAL_API_KEY", ""),
        "cohere": os.getenv("COHERE_API_KEY", ""),
    }
    checks = []
    for name, key in providers.items():
        checks.append({
            "provider": name,
            "key_set": bool(key.strip()),
        })

    try:
        from hwido_brain import CognitiveRouter

        r = CognitiveRouter()
        for p in ("cerebras", "mistral", "cohere"):
            attr = f"{p}_api_key"
            checks.append({
                "provider": f"router_{p}",
                "key_set": bool(getattr(r, attr, "")),
                "adapter": hasattr(r, f"_try_{p}"),
            })
    except Exception as e:
        checks.append({"provider": "router", "ok": False, "detail": str(e)})

    parallel = os.getenv("HWIDO_EMBED_PARALLEL_WITH_LEARNING", "")
    checks.append({
        "provider": "embed_parallel_learning",
        "key_set": parallel in ("1", "true", "yes", "on"),
        "detail": parallel or "(unset)",
    })

    cloud_count = sum(1 for c in checks if c.get("provider") in providers and c.get("key_set"))
    report = {
        "version": "v40.1-multiprovider",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cloud_keys_active": cloud_count,
        "target_backends": 7,
        "checks": checks,
    }
    out = ROOT / "logs" / "multiprovider_connect_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    need = sum(
        1
        for c in checks
        if c.get("provider") in ("cerebras", "mistral", "cohere") and c.get("key_set")
    )
    print(f"\n[v40.1] new providers keys: {need}/3")
    return 0 if need == 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
