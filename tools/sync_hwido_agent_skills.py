"""Cursor SKILL.md → hwido_skills/cursor 미러 + 인덱스 갱신."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hwido_agent_skills import build_agent_skills_block, sync_cursor_skills_to_project


def main() -> int:
    n, dest = sync_cursor_skills_to_project()
    block = build_agent_skills_block(force_refresh=True)
    print(f"synced={n} dest={dest}")
    print(f"index_chars={len(block)} skills_cached")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
