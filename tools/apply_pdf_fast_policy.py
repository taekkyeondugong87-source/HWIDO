"""로컬 PDF 고속 학습 + 완료 후 원본 삭제 정책 적용 및 재부팅 트리거."""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _bump_policy_file_for_restart() -> None:
    path = ROOT / "hwido_pdf_ingest_policy.py"
    text = path.read_text(encoding="utf-8")
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if "POLICY_APPLIED_TS =" in text:
        text = re.sub(
            r'POLICY_APPLIED_TS = "[^"]*"',
            f'POLICY_APPLIED_TS = "{ts}"',
            text,
            count=1,
        )
    else:
        text += f'\nPOLICY_APPLIED_TS = "{ts}"\n'
    path.write_text(encoding="utf-8", data=text)
    print(
        f"[재부팅] hwido_pdf_ingest_policy.py 갱신 ({ts}) — 런처가 ~2초 후 자동 재기동합니다."
    )


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    try:
        from hwido_runtime_env import load_runtime_overrides

        load_runtime_overrides()
    except Exception:
        pass

    from hwido_kernel import MemoryManager
    from hwido_pdf_ingest_policy import (
        apply_pdf_fast_policy,
        default_max_chunks,
        default_max_files,
        delete_after_ingest_default_on,
    )

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    report = apply_pdf_fast_policy(mm)
    print("=== HWIDO 로컬 PDF 고속·삭제 정책 적용 ===")
    for line in report.get("env") or []:
        print(f"  env: {line}")
    for line in report.get("kv") or []:
        print(f"  kv: {line}")
    print(f"  · 고속 인제스트: 파일/주기≤{default_max_files()}, 청크/주기≤{default_max_chunks()}")
    print(f"  · 완료·추출불가 시 원본 삭제: {'ON' if delete_after_ingest_default_on() else 'OFF'}")
    _bump_policy_file_for_restart()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
