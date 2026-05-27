"""HUD PDF ingest 진행률 system_kv 즉시 갱신."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")


def refresh_hud_ingest_cache(memory_manager=None):
    from hwido_kernel import MemoryManager
    from hwido_local_pdf_corpus import publish_ingest_task_progress

    mm = memory_manager or MemoryManager()
    publish_ingest_task_progress(mm)
    done = mm.get_system_kv("task_queue_ingest_done")
    total = mm.get_system_kv("task_queue_ingest_total")
    pct = mm.get_system_kv("task_queue_ingest_progress_pct")
    return {"done": done, "total": total, "pct": pct}


def main() -> int:
    r = refresh_hud_ingest_cache()
    print(
        f"[OK] HUD ingest cache: {float(r.get('pct') or 0) * 100:.1f}% "
        f"({r.get('done')}/{r.get('total')})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
