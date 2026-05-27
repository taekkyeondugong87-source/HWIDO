"""tools/cleanup_obsolete_files.py — v42 정리 도구."""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PROTECTED_DIRS = {
    "local_corpus",
    "hwido_chromadb",
    "logs",
    "tools",
    "tests",
    "scripts",
    ".venv312",
    ".git",
    "cursor_evolution_reports",
}


def _safe_cprint(*args) -> None:
    try:
        print(*args)
    except UnicodeEncodeError:
        msg = " ".join(str(a) for a in args)
        sys.stdout.buffer.write((msg + "\n").encode("utf-8", errors="replace"))


def cleanup_old_backups(keep: int = 3) -> int:
    backup_dir = ROOT / "backups"
    if not backup_dir.is_dir():
        return 0
    dbs = sorted(
        backup_dir.glob("*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for old in dbs[keep:]:
        try:
            size_mb = old.stat().st_size / 1024 / 1024
            old.unlink()
            _safe_cprint(f"  removed: {old.name} ({size_mb:.1f}MB)")
            removed += 1
        except OSError as e:
            _safe_cprint(f"  skip: {old.name} ({e})")
    return removed


def cleanup_pycache(root: Path = ROOT) -> int:
    removed = 0
    for cache in root.rglob("__pycache__"):
        try:
            if ".venv312" in str(cache):
                continue
            shutil.rmtree(cache)
            removed += 1
        except (OSError, PermissionError):
            pass
    return removed


def cleanup_old_logs(days: int = 60) -> int:
    logs_dir = ROOT / "logs"
    if not logs_dir.is_dir():
        return 0
    cutoff = time.time() - days * 86400
    removed = 0
    for p in logs_dir.iterdir():
        if not p.is_file():
            continue
        name = p.name.lower()
        if name.startswith("genspark_") or name.endswith(".json"):
            continue
        if name.startswith("_test_") or name.endswith(".svg") or name.endswith(".tmp"):
            if p.stat().st_mtime < cutoff:
                try:
                    p.unlink()
                    removed += 1
                except OSError:
                    pass
    return removed


def cleanup_v43_obsolete() -> int:
    """v43 — language_skill 하위 빈 폴더 제거."""
    base = ROOT / "local_corpus" / "language_skill"
    if not base.is_dir():
        return 0
    removed = 0
    for sub in ("reasoning", "computation", "stock"):
        d = base / sub
        if d.is_dir() and not any(d.iterdir()):
            try:
                d.rmdir()
                removed += 1
            except OSError:
                pass
    return removed


def cleanup_done_quarantine() -> int:
    done_dir = ROOT / "local_corpus" / "pdf" / "_done"
    if not done_dir.is_dir():
        return 0
    cutoff = time.time() - 30 * 86400
    removed = 0
    for pdf in done_dir.glob("*.pdf"):
        if pdf.stat().st_mtime < cutoff:
            try:
                pdf.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def main() -> int:
    _safe_cprint("\n=== HWIDO v42 파일 정리 ===\n")

    _safe_cprint("1. 백업 DB 정리 (최신 3개만 유지)")
    n1 = cleanup_old_backups(keep=3)
    _safe_cprint(f"   삭제: {n1}개\n")

    _safe_cprint("2. __pycache__ 정리")
    n2 = cleanup_pycache()
    _safe_cprint(f"   삭제: {n2}개\n")

    _safe_cprint("3. 오래된 임시 로그 정리 (60일+)")
    n3 = cleanup_old_logs(days=60)
    _safe_cprint(f"   삭제: {n3}개\n")

    _safe_cprint("4. 완료된 PDF 격리 정리 (30일+)")
    n4 = cleanup_done_quarantine()
    _safe_cprint(f"   삭제: {n4}개\n")

    _safe_cprint("5. v43 빈 language_skill 하위 폴더")
    n5 = cleanup_v43_obsolete()
    _safe_cprint(f"   삭제: {n5}개\n")

    _safe_cprint(f"=== 총 {n1 + n2 + n3 + n4 + n5}개 정리 완료 ===\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
