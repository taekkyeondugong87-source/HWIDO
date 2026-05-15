"""
hwido_self_guard.py — HWIDO 설치 디렉터리·자체 리소스 보호.

다른 PC 영역은 전권으로 두되, HWIDO 본체(소스·DB·Chroma·.env 등)를 건드리는
!pc / 파일 쓰기는 마스터 Authenticator OTP(`!승인 ######`) 후에만 허용한다.
"""
from __future__ import annotations

import os
from pathlib import Path


def install_dir() -> Path:
    return Path(__file__).resolve().parent


def install_dir_str_normcase() -> str:
    return os.path.normcase(str(install_dir()))


def pc_command_touches_hwido(inner: str) -> bool:
    """
    !pc 한 줄이 HWIDO 설치 경로 또는 핵심 자산을 가리키는지(휴리스틱).
    """
    if not inner or not inner.strip():
        return False
    root = install_dir_str_normcase()
    s = os.path.normcase(inner.strip())
    if root in s:
        return True
    low = inner.lower().replace("/", "\\")
    root_low = root.lower()
    if root_low in low:
        return True
    markers = (
        "hwido_agi_memory.db",
        "hwido_chromadb",
        ".env",
        "hwido_kernel.py",
        "hwido_main.py",
        "hwido_brain.py",
        "hwido_launcher.py",
        "_hwido_child_runner.py",
    )
    for m in markers:
        if m.lower() in low:
            return True
    return False


def write_relative_is_protected(relative_path: str) -> bool:
    """
    프로젝트 루트 기준 상대 경로가 HWIDO 본체 보호 대상인지.
    (일반 데이터·문서는 .py/.db/.env/chroma 등이 아니면 비보호)
    """
    rp = (relative_path or "").strip().replace("\\", "/")
    if not rp or ".." in rp:
        return True
    low = rp.lower()
    if low.endswith(".env") or "/.env" in low or low == ".env":
        return True
    if low.startswith("hwido_chromadb") or "/hwido_chromadb/" in low:
        return True
    if ".git/" in low or low.startswith(".git/"):
        return True
    if low.endswith(".py"):
        return True
    if os.path.basename(low) == "hwido_agi_memory.db":
        return True
    base = os.path.basename(low)
    if base in ("quick_start.bat", "hwido_launcher.py", "_hwido_child_runner.py"):
        return True
    if low.endswith((".bat", ".cmd")) and "/" not in low.strip("/"):
        return True
    return False
