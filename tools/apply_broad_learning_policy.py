"""광역 다분야 자율학습 + 전 채널 자아형성 정책 적용 및 재부팅 트리거."""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _bump_policy_file_for_restart() -> None:
    """AutoRestart 감시 파일 갱신 → 실행 중 런처가 자식 재기동."""
    path = ROOT / "hwido_learning_policy.py"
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
    path.write_text(text, encoding="utf-8")
    print(f"[재부팅] hwido_learning_policy.py 갱신 ({ts}) — 런처가 ~2초 후 자동 재기동합니다.")


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    try:
        from hwido_runtime_env import load_runtime_overrides

        load_runtime_overrides()
    except Exception:
        pass

    from hwido_kernel import MemoryManager
    from hwido_learning_policy import apply_master_policy

    mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
    report = apply_master_policy(mm)
    print("=== HWIDO 학습·자아 정책 적용 ===")
    print(f"  중점학습 해제: {report.get('focus_cleared')}")
    for line in report.get("env") or []:
        print(f"  env: {line}")
    for line in report.get("kv") or []:
        print(f"  kv: {line}")
    print("  · 광역 다분야 자율학습 ON (분야 지정 없음, ROT 3~4슬롯/주기)")
    print("  · 자아형성: PDF+웹+뉴스+학술+번역+통합노트 전 채널")
    _bump_policy_file_for_restart()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
