"""Python 3.14 + hashing 환경 — 부팅 지연·로그 폭주·RAG None 방지 정책."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from hwido_runtime_env import (
        OVERRIDES_PATH,
        _PROFILE_PY314_STABLE,
        apply_runtime_profile_defaults,
        set_runtime_override,
    )

    for key, val in _PROFILE_PY314_STABLE.items():
        set_runtime_override(key, val)
        print(f"  set: {key}={val}")

    prof = apply_runtime_profile_defaults()

    report = {
        "profile": prof,
        "applied_at": datetime.now(timezone.utc).isoformat(),
        "overrides_path": str(OVERRIDES_PATH),
        "keys": list(_PROFILE_PY314_STABLE.keys()),
    }
    out = ROOT / "logs" / "py314_stable_policy.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("[py314] stable policy applied - restart hwido_launcher.py")
    print(f"  리포트: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
