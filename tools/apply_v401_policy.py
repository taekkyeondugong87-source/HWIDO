"""v40.1 — runtime overrides 적용."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from hwido_runtime_env import set_runtime_override

    overrides = {
        "HWIDO_MODEL_FRESHNESS_CHECK": "1",
        "HWIDO_MULTI_PROVIDER": "1",
        "HWIDO_EMBED_PARALLEL_WITH_LEARNING": "1",
        "GEMINI_MODEL": "gemini-2.5-flash",
        "GROQ_MODEL": "llama-3.3-70b-versatile",
        "OPENROUTER_MODEL": "meta-llama/llama-3.3-70b-instruct:free",
        "CEREBRAS_MODEL": "llama-3.3-70b",
        "MISTRAL_MODEL": "mistral-small-latest",
        "COHERE_MODEL": "command-r-08-2024",
    }
    for k, v in overrides.items():
        set_runtime_override(k, v)
        print(f"  set: {k}={v}")

    print("[v40.1] 정책 적용 완료")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
