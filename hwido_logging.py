"""HWIDO v32.5 통합 로깅 모듈.

- 로테이팅 파일 핸들러 (10MB × 5 백업)
- 모듈별 sub-logger
- 환경변수 HWIDO_LOG_DIR 로 경로 override 가능
"""
from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Dict

_LOG_FORMAT = "%(asctime)s | %(process)d | %(name)s | %(levelname)s | %(message)s"
_initialized: Dict[str, logging.Logger] = {}


def _resolve_log_dir() -> Path:
    root = os.environ.get("HWIDO_LOG_DIR")
    if root:
        p = Path(root)
    else:
        p = Path(__file__).resolve().parent / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_logger(name: str, subdir: str = "", filename: str | None = None) -> logging.Logger:
    """이름·subdir·파일 조합당 싱글톤 로거. 중복 핸들러 부착 방지."""
    fname = filename or f"{name}.log"
    key = f"{subdir or '.'}:{name}:{fname}"
    if key in _initialized:
        return _initialized[key]
    log = logging.getLogger(f"hwido.{subdir}.{name}" if subdir else f"hwido.{name}")
    log.setLevel(logging.INFO)
    log.propagate = False
    try:
        log_dir = _resolve_log_dir()
        if subdir:
            log_dir = log_dir / subdir
            log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / fname,
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter(_LOG_FORMAT))
        log.addHandler(handler)
    except Exception as exc:  # PermissionError, OSError
        fallback = logging.StreamHandler()
        fallback.setFormatter(logging.Formatter(_LOG_FORMAT))
        log.addHandler(fallback)
        log.warning("file logging fallback: %s", exc)
    _initialized[key] = log
    return log
