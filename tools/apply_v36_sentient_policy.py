"""v36 Sentient Imagination 정책 적용 및 재부팅 트리거."""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _bump_policy_file() -> None:
    path = ROOT / "hwido_sentient_policy.py"
    text = path.read_text(encoding="utf-8")
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    text = re.sub(
        r'POLICY_APPLIED_TS = "[^"]*"',
        f'POLICY_APPLIED_TS = "{ts}"',
        text,
        count=1,
    )
    path.write_text(text, encoding="utf-8")
    print(f"[재부팅] hwido_sentient_policy.py ({ts})")


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    try:
        from hwido_runtime_env import load_runtime_overrides

        load_runtime_overrides()
    except Exception:
        pass
    from hwido_kernel import MemoryManager
    from hwido_sentient_policy import apply_sentient_policy

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    report = apply_sentient_policy(mm)
    print("=== HWIDO v36 Sentient Imagination ===")
    for line in report.get("env") or []:
        print(f"  env: {line}")
    for line in report.get("kv") or []:
        print(f"  kv: {line}")
    _bump_policy_file()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
