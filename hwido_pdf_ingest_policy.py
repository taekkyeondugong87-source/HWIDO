"""로컬 PDF 고속 인제스트·완료 후 원본 삭제 기본 정책."""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Tuple

logger = logging.getLogger("HwidoPdfIngestPolicy")

# apply 스크립트·AutoRestart 감시용
POLICY_APPLIED_TS = "2026-05-22T00:15:14Z"

# 고속 모드 기본 상한(코드 env 미설정 시)
FAST_DEFAULT_MAX_FILES = 10
FAST_DEFAULT_MAX_CHUNKS = 280

_LEGACY_MAX_FILES = 2
_LEGACY_MAX_CHUNKS = 48


def pdf_fast_ingest_enabled() -> bool:
    """기본 ON — 로컬 PDF 폴더를 주기당 최대 처리량으로 학습."""
    v = (os.getenv("HWIDO_PDF_FAST_INGEST", "1") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def delete_after_ingest_default_on() -> bool:
    return os.getenv("HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def default_max_files() -> int:
    if not pdf_fast_ingest_enabled():
        return _LEGACY_MAX_FILES
    raw = (os.getenv("HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE") or "").strip()
    if raw:
        try:
            return max(1, min(12, int(raw)))
        except ValueError:
            pass
    return FAST_DEFAULT_MAX_FILES


def default_max_chunks() -> int:
    if not pdf_fast_ingest_enabled():
        return _LEGACY_MAX_CHUNKS
    raw = (os.getenv("HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN") or "").strip()
    if raw:
        try:
            return max(4, min(200, int(raw)))
        except ValueError:
            pass
    return FAST_DEFAULT_MAX_CHUNKS


def ingest_limits() -> Tuple[int, int]:
    try:
        from hwido_system_load import effective_ingest_limits

        return effective_ingest_limits()
    except Exception:
        return default_max_files(), default_max_chunks()


def fast_policy_env_pairs() -> Tuple[Tuple[str, str], ...]:
    mf, mc = str(FAST_DEFAULT_MAX_FILES), str(FAST_DEFAULT_MAX_CHUNKS)
    return (
        ("HWIDO_LOCAL_PDF_INGEST", "1"),
        ("HWIDO_PDF_FAST_INGEST", "1"),
        ("HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST", "1"),
        ("HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE", mf),
        ("HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN", mc),
        ("HWIDO_PDF_AUTO_RECOVER_ZERO", "1"),
        ("HWIDO_LOCAL_PDF_DEDUPE_PASS", "1"),
        ("HWIDO_LOCAL_PDF_LIBRARY_INDEX", "1"),
    )


def apply_pdf_fast_policy(memory_mgr: Any = None) -> dict:
    """런타임 오버라이드·DB KV에 고속 PDF 정책 반영."""
    report: dict = {"env": [], "kv": []}
    try:
        from hwido_runtime_env import set_runtime_override

        for key, val in fast_policy_env_pairs():
            set_runtime_override(key, val)
            os.environ[key] = val
            report["env"].append(f"{key}={val}")
    except Exception as e:
        logger.warning("[PdfPolicy] runtime override: %s", e)
        for key, val in fast_policy_env_pairs():
            os.environ[key] = val
            report["env"].append(f"{key}={val}")

    if memory_mgr is not None:
        for kv_key, kv_val in (
            ("hwido_pdf_ingest_policy", "fast_delete"),
            ("hwido_pdf_fast_since", str(int(time.time()))),
        ):
            try:
                memory_mgr.set_system_kv(kv_key, kv_val)
                report["kv"].append(f"{kv_key}={kv_val}")
            except Exception:
                pass

    global POLICY_APPLIED_TS
    POLICY_APPLIED_TS = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return report
