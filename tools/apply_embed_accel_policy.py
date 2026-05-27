"""실시간 임베딩 + 습득 병행 + 코퍼스 120% 활용 정책 적용."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_POLICY: dict[str, str] = {
    "HWIDO_EMBED_REALTIME_ON_INGEST": "1",
    "HWIDO_EMBED_PULSE_WITH_LEARNING": "1",
    "HWIDO_EMBED_PARALLEL_WITH_LEARNING": "1",
    "HWIDO_EMBED_INGEST_WORKERS": "4",
    "HWIDO_EMBED_PULSE_BATCH": "120",
    "HWIDO_EMBED_PULSE_INTERVAL_SEC": "60",
    "HWIDO_EMBED_TICK_SEC": "120",
    "HWIDO_EMBED_WARM_INTERVAL_SEC": "900",
    "HWIDO_EMBED_WARM_BATCH_SIZE": "300",
    "HWIDO_EMBED_AUTO_MAINTAIN": "1",
    "HWIDO_CORPUS_LEVERAGE": "1.2",
    "HWIDO_VDB_BASE_LIMIT": "8",
    "HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN": "240",
    "HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE": "10",
}


def _apply_env() -> list[str]:
    lines: list[str] = []
    for k, v in _POLICY.items():
        prev = os.environ.get(k)
        os.environ[k] = v
        lines.append(f"{k}={v}" + (f" (was {prev})" if prev and prev != v else ""))
    return lines


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    try:
        from hwido_runtime_env import load_runtime_overrides

        load_runtime_overrides()
    except Exception:
        pass

    from hwido_kernel import MemoryManager

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    applied = _apply_env()
    try:
        mm.set_system_kv("hwido_rag_boost_topk", "10")
        mm.set_system_kv("hwido_embed_policy_applied", "embed_accel_v1")
    except Exception:
        pass

    print("=== HWIDO 실시간 임베딩·120% 코퍼스 활용 정책 ===")
    for line in applied:
        print(f"  · {line}")
    print("  · kv: hwido_rag_boost_topk=10")
    print("  · 런처 재시작: py hwido_launcher.py")
    print("  · .env에 영구 반영하려면 env_template.txt의 v40.2 블록을 복사하세요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
