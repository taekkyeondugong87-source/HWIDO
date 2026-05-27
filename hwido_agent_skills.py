"""
hwido_agent_skills.py — Cursor Agent Skills → 휘도 system_state 주입.

마스터 PC의 Cursor 스킬(SKILL.md)을 읽어, LLM이 '언제·어떤 절차로' 도구를
쓸지 참고할 수 있게 압축 인덱스를 만든다. (전문 전체가 아닌 요약·트리거)
"""
from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoAgentSkills")

_PROJECT_ROOT = Path(__file__).resolve().parent
_CACHE: Dict[str, object] = {"ts": 0.0, "block": "", "count": 0}


def _skill_search_roots() -> List[Path]:
    raw = (os.getenv("HWIDO_AGENT_SKILL_PATHS") or "").strip()
    roots: List[Path] = []
    if raw:
        for part in raw.split(";"):
            p = part.strip()
            if p:
                roots.append(Path(os.path.expandvars(os.path.expanduser(p))))
    else:
        home = Path.home()
        roots.extend(
            [
                home / ".cursor" / "skills-cursor",
                _PROJECT_ROOT / ".cursor" / "skills",
                _PROJECT_ROOT / "hwido_skills" / "cursor",
            ]
        )
        plugins = home / ".cursor" / "plugins" / "cache"
        if plugins.is_dir():
            for skill_md in plugins.glob("*/skills/*/SKILL.md"):
                roots.append(skill_md.parent)
    out: List[Path] = []
    seen: set[str] = set()
    for r in roots:
        try:
            key = str(r.resolve())
        except OSError:
            key = str(r)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def _parse_skill_md(path: Path) -> Tuple[str, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        logger.debug("[AgentSkills] read %s: %s", path, e)
        return path.parent.name, ""
    name = path.parent.name
    m = re.search(r"^#\s+(.+)$", text, re.M)
    if m:
        name = m.group(1).strip()[:80]
    body = re.sub(r"^---\s*\n.*?\n---\s*\n", "", text, count=1, flags=re.S)
    body = re.sub(r"\s+", " ", body).strip()
    return name, body[:520]


def discover_agent_skills(max_files: int = 48) -> List[Tuple[str, str, str]]:
    """Returns [(skill_id, title, summary), ...]"""
    found: List[Tuple[str, str, str]] = []
    seen_ids: set[str] = set()

    plugins = Path.home() / ".cursor" / "plugins" / "cache"
    if plugins.is_dir():
        for md in sorted(plugins.glob("**/skills/**/SKILL.md")):
            if len(found) >= max_files:
                break
            sid = md.parent.name.lower().replace(" ", "-")
            if sid in seen_ids:
                continue
            seen_ids.add(sid)
            title, summary = _parse_skill_md(md)
            if len(summary) >= 20:
                found.append((sid, title, summary))

    for root in _skill_search_roots():
        if not root.exists():
            continue
        if root.name == "SKILL.md" or (root / "SKILL.md").is_file():
            candidates = [root / "SKILL.md"] if (root / "SKILL.md").is_file() else []
        elif root.is_dir():
            candidates = sorted(root.rglob("SKILL.md"))
        else:
            continue
        for md in candidates:
            if len(found) >= max_files:
                break
            sid = md.parent.name.lower().replace(" ", "-")
            if sid in seen_ids:
                continue
            seen_ids.add(sid)
            title, summary = _parse_skill_md(md)
            if len(summary) < 20:
                continue
            found.append((sid, title, summary))
    return found


def build_agent_skills_block(force_refresh: bool = False) -> str:
    if os.getenv("HWIDO_AGENT_SKILLS", "1").strip().lower() in (
        "0",
        "false",
        "no",
        "off",
    ):
        return ""
    ttl = max(60, int(os.getenv("HWIDO_AGENT_SKILLS_CACHE_SEC", "3600") or 3600))
    now = time.time()
    if (
        not force_refresh
        and _CACHE.get("block")
        and (now - float(_CACHE.get("ts") or 0)) < ttl
    ):
        return str(_CACHE["block"])

    max_skills = max(8, min(64, int(os.getenv("HWIDO_AGENT_SKILLS_MAX", "32") or 32)))
    max_chars = max(2000, min(12000, int(os.getenv("HWIDO_AGENT_SKILLS_MAX_CHARS", "7000") or 7000)))
    skills = discover_agent_skills(max_files=max_skills)
    if not skills:
        _CACHE.update({"ts": now, "block": "", "count": 0})
        return ""

    lines = [
        "[HWIDO_AGENT_SKILLS — Cursor 에이전트 스킬 인덱스. 제목·블록명 출력 금지. "
        "마스터 요청이 스킬과 맞으면 해당 절차·도구를 우선 적용]",
    ]
    used = len(lines[0])
    for sid, title, summary in skills:
        line = f"· {title} ({sid}): {summary[:400]}"
        if used + len(line) > max_chars:
            lines.append(f"· …외 {len(skills) - len(lines) + 1}개 스킬")
            break
        lines.append(line)
        used += len(line)

    block = "\n".join(lines)
    _CACHE.update({"ts": now, "block": block, "count": len(skills)})
    logger.info("[AgentSkills] 인덱스 %d개 · %d자", len(skills), len(block))
    return block


def sync_cursor_skills_to_project(dest: Optional[Path] = None) -> Tuple[int, str]:
    """선택: hwido_skills/cursor 에 SKILL.md 미러(읽기 전용 백업)."""
    import shutil

    dest = dest or (_PROJECT_ROOT / "hwido_skills" / "cursor")
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    for sid, _title, _summary in discover_agent_skills(max_files=64):
        for root in _skill_search_roots():
            src = root / sid / "SKILL.md" if (root / sid / "SKILL.md").is_file() else None
            if src is None:
                for md in root.rglob("SKILL.md") if root.is_dir() else []:
                    if md.parent.name.lower().replace(" ", "-") == sid:
                        src = md
                        break
            if src and src.is_file():
                target_dir = dest / sid
                target_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, target_dir / "SKILL.md")
                n += 1
                break
    return n, str(dest)
