"""v35 인지 주권 시뮬 — API 0 + CognitiveProcessor."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
    os.environ.pop(k, None)

QUERY = "사람과 의사소통에서 가장 중요한게 뭐야?"
FORBIDDEN = ("단편을 모아 말씀드릴게요",)


async def main() -> int:
    from hwido_kernel import MemoryManager
    from hwido_cognitive_processor import HwidoCognitiveProcessor

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    proc = HwidoCognitiveProcessor(mm)
    t0 = time.perf_counter()
    text = await proc.think(QUERY)
    elapsed = time.perf_counter() - t0
    ok = bool(text and len(text) >= 200)
    forbidden = [f for f in FORBIDDEN if f in (text or "")]
    report = {
        "version": "v35.0",
        "simulated_at": datetime.now(timezone.utc).isoformat(),
        "cloud_keys_stripped": True,
        "query": QUERY,
        "chars": len(text or ""),
        "ok": ok,
        "forbidden": forbidden,
        "elapsed_sec": round(elapsed, 2),
        "preview": (text or "")[:400],
        "engine": "HwidoCore (본체)",
    }
    out = ROOT / "logs" / "v35_cognitive_sim.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[v35] ok={ok} len={len(text or '')} forbidden={forbidden}")
    print(f"저장: {out}")
    return 0 if ok and not forbidden else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
