"""
hwido_local_pdf_corpus.py — 로컬 폴더 PDF(무료·공개·직접 보관이 허용된 자료) 텍스트 추출 → quantum_vector_docs.
대형 PDF는 여러 주기에 나눠 적재하고, 학습 완료·추출 불가 시 원본 삭제(설정).
동일 본문은 해시로 스킵·배치 후 중복 행 제거, 코퍼스 색인 행으로 자체 정리.

학습 부산물은 휘도 자아 트리에 직접 기록한다:
  · `ego_growth` curiosity/optimization 가산
  · `integration_notes` 짧은 회고 1줄
  · `autonomous_actions` PDF_LEARN/PDF_DELETE 감사 로그
  · `self_evolution|corpus_digest` 즉시 통합(다음 사이클 안 기다림)
"""
from __future__ import annotations

import gc
import hashlib
import logging
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional, Tuple

logger = logging.getLogger("HwidoLocalPdf")
# [v32.5] PDF ingest 전용 파일 로거 (logs/pdf/ingest.log)
try:
    from hwido_logging import get_logger as _hwido_get_ingest_logger

    _ingest_logger = _hwido_get_ingest_logger("ingest", subdir="pdf")
except Exception:  # import 실패 시 표준 logger로 폴백
    _ingest_logger = logger

CHUNK_SIZE = 1900
DOMAIN = "local_corpus"
QUARANTINE_DIR_NAME = "_done"        # 학습 완료 후 unlink 실패 시 격리(스캔 제외)
UNUSABLE_DIR_NAME = "_unusable"      # 텍스트 추출 불가 PDF 격리(스캔 제외)
SCAN_EXCLUDE_DIRS = {QUARANTINE_DIR_NAME, UNUSABLE_DIR_NAME}
_DEFAULT_CORPUS_SUFFIXES = (".pdf", ".json")


def _corpus_suffixes() -> frozenset:
    """HWIDO_LOCAL_CORPUS_EXTENSIONS=.pdf,.json"""
    raw = (os.getenv("HWIDO_LOCAL_CORPUS_EXTENSIONS") or ".pdf,.json").strip().lower()
    out = set()
    for part in raw.split(","):
        s = part.strip()
        if not s:
            continue
        if not s.startswith("."):
            s = f".{s}"
        out.add(s)
    return frozenset(out or _DEFAULT_CORPUS_SUFFIXES)


def _json_ingest_enabled() -> bool:
    if ".json" not in _corpus_suffixes():
        return False
    return os.getenv("HWIDO_LOCAL_JSON_INGEST", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _safe_kv_split(line: str, sep: str = ":", default: str = "") -> Tuple[str, str]:
    """
    구조가 불완전한 라인도 안전하게 2-튜플로 정규화.
    다음 사이클에서 language_skill 전용 파서가 생기면 이 헬퍼로 전환한다.
    """
    text = (line or "").strip()
    if not text:
        return ("", default)
    if sep not in text:
        return (text, default)
    left, right = text.split(sep, 1)
    return (left.strip(), right.strip() or default)


def _is_corpus_file(path: Path) -> bool:
    suf = path.suffix.lower()
    if suf not in _corpus_suffixes():
        return False
    if suf == ".json" and not _json_ingest_enabled():
        return False
    return path.is_file() and path.parent.name not in SCAN_EXCLUDE_DIRS


if TYPE_CHECKING:
    from hwido_kernel import MemoryManager

_PROJECT_ROOT = Path(__file__).resolve().parent
_SKIPPED_CORPUS_LOG = _PROJECT_ROOT / "logs" / "skipped_corpus.log"
_RESOLVE_DIR_LOGGED: set = set()


def default_pdf_dir() -> Path:
    """프로젝트 기본 코퍼스: <repo>/local_corpus/pdf"""
    return (_PROJECT_ROOT / "local_corpus" / "pdf").resolve()


def _count_pdfs_in_dir(directory: Path) -> int:
    """활성 코퍼스 파일 수(PDF·JSON 등)."""
    if not directory.is_dir():
        return 0
    return sum(1 for p in directory.iterdir() if _is_corpus_file(p))


def resolve_pdf_dir() -> Path:
    """
    로컬 PDF 스캔 폴더.
    · HWIDO_LOCAL_PDF_DIR 미설정 → default_pdf_dir()
    · 상대 경로 → 프로젝트 루트 기준
    · 설정 경로가 없거나 PDF 0개인데 기본 폴더에 PDF가 있으면 기본 폴더로 폴백(잘못된 Desktop 경로 등)
    """
    raw = (os.getenv("HWIDO_LOCAL_PDF_DIR") or "").strip()
    default = default_pdf_dir()
    if not raw:
        return default

    p = Path(os.path.expandvars(os.path.expanduser(raw)))
    if not p.is_absolute():
        p = (_PROJECT_ROOT / p).resolve()
    else:
        p = p.resolve()

    if not p.is_dir():
        logger.warning(
            "[LocalPDF] HWIDO_LOCAL_PDF_DIR 없음(%s) — 기본 %s 사용",
            p,
            default,
        )
        return default

    n_cfg = _count_pdfs_in_dir(p)
    if n_cfg == 0:
        n_def = _count_pdfs_in_dir(default)
        if n_def > 0 and p != default:
            key = f"fallback:{p}->{default}"
            if key not in _RESOLVE_DIR_LOGGED:
                _RESOLVE_DIR_LOGGED.add(key)
                logger.warning(
                    "[LocalPDF] %s 에 PDF 0개 — 프로젝트 코퍼스 %s (%d개) 사용. "
                    ".env 의 HWIDO_LOCAL_PDF_DIR 를 확인하세요.",
                    p,
                    default,
                    n_def,
                )
            return default
    key = f"dir:{p}:{n_cfg}"
    if key not in _RESOLVE_DIR_LOGGED:
        _RESOLVE_DIR_LOGGED.add(key)
        logger.info("[LocalPDF] 스캔 폴더: %s (활성 코퍼스 %d)", p, n_cfg)
    try:
        import os as _os

        _os.environ["HWIDO_RESOLVED_PDF_DIR"] = str(p)
    except Exception:
        pass
    return p


def describe_pdf_corpus_state(memory_manager: "MemoryManager | None" = None) -> dict:
    """HUD·터미널·운영 직답용 — 활성/격리/DB 청크/진행률 일관 보고."""
    d = resolve_pdf_dir()
    active = _list_active_pdfs()
    json_n = sum(1 for p in active if p.suffix.lower() == ".json")
    done_n = 0
    done_dir = d / QUARANTINE_DIR_NAME
    if done_dir.is_dir():
        done_n = sum(1 for p in done_dir.iterdir() if _is_corpus_file(p))
    out = {
        "dir": str(d),
        "active": len(active),
        "active_json": json_n,
        "done_quarantine": done_n,
        "db_pdf_chunks": 0,
        "ingest_meta_rows": 0,
        "progress_pct": 0.0,
        "ingest_done": 0,
        "ingest_total": 0,
    }
    if memory_manager is not None:
        try:
            conn = sqlite3.connect(memory_manager.db_path, timeout=8)
            out["db_pdf_chunks"] = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM quantum_vector_docs WHERE {corpus_chunk_source_clause()}"
                ).fetchone()[0]
            )
            out["ingest_meta_rows"] = int(
                conn.execute("SELECT COUNT(*) FROM local_corpus_ingest").fetchone()[0]
            )
            conn.close()
            pct, done, total = compute_corpus_ingest_progress(memory_manager)
            out["progress_pct"] = pct
            out["ingest_done"] = done
            out["ingest_total"] = total
        except Exception as e:
            logger.debug("[LocalPDF] describe state: %s", e)
    return out


def format_pdf_status_line(memory_manager: "MemoryManager | None" = None) -> str:
    """터미널·HUD 한 줄 — '비어 있음' 오해 방지."""
    st = describe_pdf_corpus_state(memory_manager)
    if st["active"] > 0:
        j = int(st.get("active_json") or 0)
        kind = f"PDF+JSON {st['active']}" if j else f"PDF {st['active']}"
        if j and j < st["active"]:
            kind = f"PDF {st['active'] - j}+JSON {j}"
        return (
            f"[PDF] {st['dir']} · 활성 {kind} · "
            f"진행 {int(st['progress_pct'] * 100)}% · DB청크 {st['db_pdf_chunks']:,}"
        )
    if st["db_pdf_chunks"] > 0 or st["ingest_meta_rows"] > 0:
        return (
            f"[PDF] 활성 0권(학습 완료·폴더 비움 가능) · DB청크 {st['db_pdf_chunks']:,} · "
            f"메타 {st['ingest_meta_rows']} · 완료격리 {st['done_quarantine']}"
        )
    return (
        f"[PDF] 활성 0 · DB청크 0 — {st['dir']} 에 PDF·JSON을 넣어 주세요"
    )


def _path_key(abs_norm: str) -> str:
    """v32.5: 파일명+크기 — 경로 이동에 불변."""
    p = Path(abs_norm)
    try:
        size = int(p.stat().st_size)
    except OSError:
        size = 0
    seed = f"{p.name.lower()}|{size}".encode("utf-8")
    return hashlib.sha256(seed).hexdigest()[:16]


def _legacy_path_key(abs_norm: str) -> str:
    """v32.4 이전 절대경로 해시(마이그레이션·조회 전용)."""
    return hashlib.sha256(abs_norm.encode("utf-8")).hexdigest()[:16]


def _legacy_abs_candidates(path: Path) -> List[str]:
    out: List[str] = []
    try:
        out.append(str(path.resolve()))
    except OSError:
        pass
    desktop = Path.home() / "Desktop" / "hwido_pdf_corpus" / path.name
    try:
        if desktop.is_file():
            out.append(str(desktop.resolve()))
    except OSError:
        pass
    seen: set[str] = set()
    uniq: List[str] = []
    for a in out:
        if a not in seen:
            seen.add(a)
            uniq.append(a)
    return uniq


def _legacy_pk_candidates(conn: sqlite3.Connection, path: Path, abs_norm: str) -> List[str]:
    new_pk = _path_key(abs_norm)
    found: List[str] = []
    for abs_p in _legacy_abs_candidates(path):
        leg = _legacy_path_key(abs_p)
        if leg != new_pk:
            found.append(leg)
    for row in conn.execute(
        "SELECT path_key FROM local_corpus_ingest WHERE file_name=?", (path.name,)
    ):
        leg = row[0]
        if leg and leg != new_pk:
            found.append(leg)
    for row in conn.execute(
        "SELECT DISTINCT source FROM quantum_vector_docs "
        "WHERE source LIKE 'local_pdf|%' AND content LIKE ? LIMIT 40",
        (f"%PDF: {path.name}%",),
    ):
        m = re.match(r"local_pdf\|([a-f0-9]{16})\|", row[0] or "")
        if m and m.group(1) != new_pk:
            found.append(m.group(1))
    seen: set[str] = set()
    uniq: List[str] = []
    for pk in found:
        if pk not in seen:
            seen.add(pk)
            uniq.append(pk)
    uniq.sort(key=lambda k: -_count_db_chunks(conn, k))
    return uniq


def _migrate_legacy_pk_for_pdfs(conn: sqlite3.Connection, pdfs: List[Path]) -> int:
    """옛 절대경로 pk 청크를 새 pk(파일명+크기) source로 이관."""
    moved = 0
    for path in pdfs:
        try:
            abs_norm = str(path.resolve())
        except OSError:
            continue
        new_pk = _path_key(abs_norm)
        for leg_pk in _legacy_pk_candidates(conn, path, abs_norm):
            if leg_pk == new_pk:
                continue
            has_old = conn.execute(
                "SELECT 1 FROM quantum_vector_docs WHERE source LIKE ? LIMIT 1",
                (f"local_pdf|{leg_pk}|%",),
            ).fetchone()
            if not has_old:
                continue
            c_old = _count_db_chunks(conn, leg_pk)
            c_new = _count_db_chunks(conn, new_pk)
            if c_new >= c_old and c_new > 0:
                continue
            try:
                conn.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as e:
                if "locked" in str(e).lower():
                    logger.warning("[LocalPDF v32.5] pk 이관 대기(잠금): %s", path.name)
                continue
            try:
                cur = conn.execute(
                    """UPDATE quantum_vector_docs
                       SET source = REPLACE(source, ?, ?)
                       WHERE source LIKE ?""",
                    (
                        f"local_pdf|{leg_pk}|",
                        f"local_pdf|{new_pk}|",
                        f"local_pdf|{leg_pk}|%",
                    ),
                )
                moved += int(cur.rowcount or 0)
                conn.execute(
                    "UPDATE chunk_hashes SET first_pdf = REPLACE(first_pdf, ?, ?) "
                    "WHERE first_pdf LIKE ?",
                    (
                        f"local_pdf|{leg_pk}|",
                        f"local_pdf|{new_pk}|",
                        f"local_pdf|{leg_pk}|%",
                    ),
                )
                conn.execute(
                    "UPDATE local_corpus_ingest SET path_key=?, abs_path=? "
                    "WHERE path_key=?",
                    (new_pk, abs_norm, leg_pk),
                )
                conn.commit()
                logger.info(
                    "[LocalPDF v32.5] pk 이관: %s | %s → %s (%d행)",
                    path.name,
                    leg_pk,
                    new_pk,
                    cur.rowcount,
                )
            except Exception as e:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
                logger.warning("[LocalPDF v32.5] pk 이관 실패 %s: %s", path.name, e)
    return moved


def _resync_ingest_meta_for_pdfs(conn: sqlite3.Connection, pdfs: List[Path]) -> int:
    """현재 pk 기준 DB 청크 수로 ingest 메타 보정."""
    synced = 0
    legacy_resync = 0
    now_iso = datetime.now().isoformat()
    for path in pdfs:
        try:
            st = path.stat()
        except OSError:
            continue
        abs_norm = str(path.resolve())
        new_pk = _path_key(abs_norm)
        try:
            conn.execute(
                "DELETE FROM local_corpus_ingest WHERE file_name=? AND path_key!=?",
                (path.name, new_pk),
            )
        except Exception:
            pass
        cdb = _count_db_chunks(conn, new_pk)
        row = conn.execute(
            "SELECT expected_chunks, next_chunk_index FROM local_corpus_ingest "
            "WHERE path_key=?",
            (new_pk,),
        ).fetchone()
        if row is None:
            for leg_pk in _legacy_pk_candidates(conn, path, abs_norm):
                row = conn.execute(
                    "SELECT expected_chunks, next_chunk_index FROM local_corpus_ingest "
                    "WHERE path_key=?",
                    (leg_pk,),
                ).fetchone()
                if row:
                    conn.execute(
                        "UPDATE local_corpus_ingest SET path_key=?, abs_path=? "
                        "WHERE path_key=?",
                        (new_pk, abs_norm, leg_pk),
                    )
                    row = conn.execute(
                        "SELECT expected_chunks, next_chunk_index FROM local_corpus_ingest "
                        "WHERE path_key=?",
                        (new_pk,),
                    ).fetchone()
                    break
        if cdb == 0:
            continue
        if row is None:
            conn.execute(
                """INSERT INTO local_corpus_ingest
                   (path_key, abs_path, file_name, mtime, size_bytes,
                    chunk_count, ts, expected_chunks, next_chunk_index)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    new_pk,
                    abs_norm,
                    path.name,
                    st.st_mtime,
                    int(st.st_size),
                    cdb,
                    now_iso,
                    -1,
                    cdb,
                ),
            )
            synced += 1
            continue
        exp_i = int(row[0]) if row[0] is not None else -1
        nxt_i = int(row[1]) if row[1] is not None else 0
        fix = False
        new_nxt = nxt_i
        if exp_i > 0 and (nxt_i > cdb or (nxt_i >= exp_i and cdb < exp_i)):
            new_nxt = cdb
            fix = True
        elif exp_i > 0 and cdb >= exp_i and nxt_i < exp_i:
            new_nxt = exp_i
            fix = True
        elif exp_i <= 0 and cdb > 0 and nxt_i >= cdb:
            try:
                cap = int(os.getenv("HWIDO_PDF_LEGACY_RESYNC_MAX", "6") or 6)
            except ValueError:
                cap = 6
            if legacy_resync < cap:
                try:
                    n = _chunk_count_for_pdf(path)
                except Exception:
                    n = -1
                if n > 0:
                    new_nxt = n if cdb >= n else cdb
                    conn.execute(
                        "UPDATE local_corpus_ingest "
                        "SET expected_chunks=?, next_chunk_index=?, chunk_count=?, ts=? "
                        "WHERE path_key=?",
                        (n, new_nxt, cdb, now_iso, new_pk),
                    )
                    synced += 1
                    legacy_resync += 1
                    logger.info(
                        "[LocalPDF] 레거시 expected 보정 %s: exp=%d cdb=%d",
                        path.name,
                        n,
                        cdb,
                    )
                    continue
        if fix:
            conn.execute(
                "UPDATE local_corpus_ingest "
                "SET next_chunk_index=?, chunk_count=?, ts=? WHERE path_key=?",
                (new_nxt, cdb, now_iso, new_pk),
            )
            synced += 1
            logger.info(
                "[LocalPDF v32.5] 메타 보정 %s: next %d→%d (expected=%d db=%d)",
                path.name,
                nxt_i,
                new_nxt,
                exp_i,
                cdb,
            )
    if synced:
        conn.commit()
    return synced


def _list_active_pdfs() -> List[Path]:
    """활성 코퍼스 파일(PDF·JSON). 이름은 하위 호환."""
    d = resolve_pdf_dir()
    if not d.is_dir():
        return []
    return sorted(
        (p for p in d.iterdir() if _is_corpus_file(p)),
        key=lambda x: x.name.lower(),
    )


def compute_corpus_ingest_progress(memory_manager: "MemoryManager") -> Tuple[float, int, int]:
    """
    폴더 내 PDF 대비 ingest 진행률.
    Returns (progress_pct 0~1, 완료 파일 수, 전체 PDF 수).
    """
    pdfs = _list_active_pdfs()
    total = len(pdfs)
    if total == 0:
        return 0.0, 0, 0
    acc = 0.0
    done = 0
    try:
        conn = sqlite3.connect(memory_manager.db_path, timeout=8)
        for path in pdfs:
            pk = _path_key(str(path.resolve()))
            row = conn.execute(
                "SELECT expected_chunks, next_chunk_index FROM local_corpus_ingest WHERE path_key=?",
                (pk,),
            ).fetchone()
            if not row:
                continue
            exp = int(row[0] if row[0] is not None else -1)
            nxt = int(row[1] if row[1] is not None else 0)
            if exp <= 0:
                continue
            if nxt >= exp:
                acc += 1.0
                done += 1
            else:
                acc += min(1.0, nxt / float(exp))
        conn.close()
    except Exception as e:
        logger.debug("[LocalPDF] ingest progress: %s", e)
    return min(1.0, acc / total), done, total


def publish_ingest_task_progress(memory_manager: "MemoryManager") -> None:
    """HUD TaskQueueBar 폴링용 system_kv 갱신."""
    pct, done, total = compute_corpus_ingest_progress(memory_manager)
    try:
        memory_manager.set_system_kv("task_queue_ingest_progress_pct", f"{pct:.4f}")
        memory_manager.set_system_kv("task_queue_ingest_done", str(done))
        memory_manager.set_system_kv("task_queue_ingest_total", str(total))
    except Exception:
        pass


_EXTRACTOR_SCRIPT = Path(__file__).resolve().parent / "hwido_pdf_extractor.py"


def _extract_text(path: Path) -> str:
    """
    PDF → 텍스트. **서브프로세스 격리** 방식으로 GIL 경쟁·hang을 근본 차단.

    설계 근거:
      · 호스트 HWIDO 프로세스는 PyQt5 + Discord 폴링 + 자율 학습 + Brain 워커가 동시
        구동되어 PyPDF2가 비정상적으로 느려지거나 단일 페이지에서 행(hang)됨이 관찰됨.
      · 추출만 별도 Python 서브프로세스로 분리하면 GIL이 격리되고,
        timeout 도래 시 OS 레벨로 강제 종료할 수 있다.

    환경 변수:
      · HWIDO_LOCAL_PDF_MAX_PAGES_PER_FILE (기본 1500)
      · HWIDO_LOCAL_PDF_EXTRACT_TIMEOUT_S  (기본 240) — 하드 타임아웃
    """
    if not _EXTRACTOR_SCRIPT.is_file():
        logger.warning("[LocalPDF] 추출 워커 스크립트 없음: %s — 폴백 추출", _EXTRACTOR_SCRIPT)
        return _extract_text_inline(path)

    try:
        max_pages = int(os.getenv("HWIDO_LOCAL_PDF_MAX_PAGES_PER_FILE", "1500") or 1500)
    except ValueError:
        max_pages = 1500
    max_pages = max(10, min(4000, max_pages))
    try:
        hard_timeout = float(os.getenv("HWIDO_LOCAL_PDF_EXTRACT_TIMEOUT_S", "240") or 240.0)
    except ValueError:
        hard_timeout = 240.0
    hard_timeout = max(10.0, min(1200.0, hard_timeout))

    t0 = time.time()
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        proc = subprocess.run(
            [sys.executable, str(_EXTRACTOR_SCRIPT), str(path), str(max_pages)],
            capture_output=True,
            timeout=hard_timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        logger.warning(
            "[LocalPDF] %s: 서브프로세스 하드 타임아웃(%ds) — _unusable로 격리 예정",
            path.name,
            int(hard_timeout),
        )
        _ingest_logger.warning(
            "[v32.5][extract] EMPTY name=%s reason=timeout limit_s=%s",
            path.name,
            int(hard_timeout),
        )
        return ""
    except FileNotFoundError as e:
        logger.warning("[LocalPDF] 서브프로세스 실행 실패: %s — 폴백", e)
        _ingest_logger.warning(
            "[v32.5][extract] EMPTY name=%s reason=subprocess_fnf exc=%s",
            path.name,
            e,
        )
        return _extract_text_inline(path)
    except Exception as e:
        logger.debug("[LocalPDF] 서브프로세스 예외 %s: %s", path.name, e)
        _ingest_logger.warning(
            "[v32.5][extract] EMPTY name=%s reason=subprocess exc=%s",
            path.name,
            type(e).__name__,
        )
        return ""

    elapsed = time.time() - t0
    stderr_text = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
    if proc.returncode != 0:
        logger.info(
            "[LocalPDF] %s: 추출 워커 rc=%d (%.1fs) %s",
            path.name, proc.returncode, elapsed, stderr_text[:200],
        )
        _ingest_logger.warning(
            "[v32.5][extract] EMPTY name=%s reason=worker_rc=%s stderr=%s",
            path.name,
            proc.returncode,
            (stderr_text or "")[:400],
        )
        stderr_low = stderr_text.lower()
        if any(x in stderr_low for x in ("memory", "oom", "malloc", "bad_alloc")):
            return _extract_text_half_pages_retry(path, max_pages, hard_timeout, env)
        return _extract_text_ocr(path) or ""

    if stderr_text:
        logger.info("[LocalPDF] %s: %s (%.1fs)", path.name, stderr_text[:200], elapsed)
    try:
        text = proc.stdout.decode("utf-8", errors="replace")
    except Exception:
        _ingest_logger.warning(
            "[v32.5][extract] EMPTY name=%s reason=stdout_decode",
            path.name,
        )
        return _extract_text_ocr(path) or ""
    if not text.strip() and stderr_text:
        stderr_low = stderr_text.lower()
        if any(x in stderr_low for x in ("memory", "oom", "malloc")):
            return _extract_text_half_pages_retry(path, max_pages, hard_timeout, env)
    if not (text or "").strip():
        return _extract_text_ocr(path) or text
    return text


def _ocr_fallback_enabled() -> bool:
    """v32.11-P2 — Tesseract OCR 폴백 토글. 기본 OFF."""
    v = (os.getenv("HWIDO_PDF_OCR_FALLBACK", "0") or "0").strip().lower()
    return v in ("1", "true", "yes", "on")


def _extract_text_ocr(path: Path) -> str:
    """v32.11-P2 — `pytesseract` + `pdf2image` OCR 폴백.

    의존성: ``pytesseract`` (pip) + Tesseract 바이너리 + ``pdf2image`` + Poppler.
    어느 하나라도 부재 시 빈 문자열 반환(안전 폴백). 페이지·시간 상한:
      · HWIDO_PDF_OCR_MAX_PAGES (기본 80)
      · HWIDO_PDF_OCR_TIMEOUT_S (기본 600)
    """
    if not _ocr_fallback_enabled():
        return ""
    try:
        import pytesseract  # type: ignore
    except Exception as e:
        logger.warning("[LocalPDF/OCR] pytesseract 미설치 — OCR 폴백 비활성: %s", e)
        return ""
    try:
        from pdf2image import convert_from_path  # type: ignore
    except Exception as e:
        logger.warning("[LocalPDF/OCR] pdf2image 미설치 — OCR 폴백 비활성: %s", e)
        return ""
    try:
        version = pytesseract.get_tesseract_version()
        logger.info("[LocalPDF/OCR] Tesseract %s 활성 — %s", version, path.name)
    except Exception as e:
        logger.warning(
            "[LocalPDF/OCR] Tesseract 바이너리 호출 실패(미설치 가능) — 폴백 비활성: %s",
            e,
        )
        return ""
    try:
        ocr_max_pages = int(os.getenv("HWIDO_PDF_OCR_MAX_PAGES", "80") or 80)
    except ValueError:
        ocr_max_pages = 80
    ocr_max_pages = max(1, min(500, ocr_max_pages))
    try:
        ocr_timeout = float(os.getenv("HWIDO_PDF_OCR_TIMEOUT_S", "600") or 600.0)
    except ValueError:
        ocr_timeout = 600.0
    lang = (os.getenv("HWIDO_PDF_OCR_LANG", "kor+eng") or "kor+eng").strip() or "kor+eng"
    t0 = time.time()
    try:
        images = convert_from_path(
            str(path), dpi=200, first_page=1, last_page=ocr_max_pages
        )
    except Exception as e:
        logger.warning("[LocalPDF/OCR] pdf2image 변환 실패 %s: %s", path.name, e)
        return ""
    parts: List[str] = []
    for i, img in enumerate(images):
        if (time.time() - t0) >= ocr_timeout:
            logger.warning(
                "[LocalPDF/OCR] %s OCR 타임아웃(%.0fs) — %d/%d 페이지에서 중단",
                path.name,
                ocr_timeout,
                i,
                len(images),
            )
            break
        try:
            t = pytesseract.image_to_string(img, lang=lang)
            if t and t.strip():
                parts.append(t.strip())
        except Exception as e:
            logger.debug("[LocalPDF/OCR] page %d 실패 %s: %s", i, path.name, e)
            continue
    result = "\n\n".join(parts)
    if result.strip():
        logger.info(
            "[LocalPDF/OCR] %s OCR 추출 성공 — %d 페이지, %d 자",
            path.name,
            len(parts),
            len(result),
        )
    else:
        logger.info("[LocalPDF/OCR] %s OCR 결과 비어있음", path.name)
    return result


def _extract_text_half_pages_retry(
    path: Path, max_pages: int, hard_timeout: float, env: dict
) -> str:
    """OOM 의심 시 max_pages 절반으로 1회 재시도."""
    half = max(10, max_pages // 2)
    if half >= max_pages:
        return ""
    logger.info("[LocalPDF] %s: OOM 의심 — max_pages %d→%d 재시도", path.name, max_pages, half)
    try:
        proc = subprocess.run(
            [sys.executable, str(_EXTRACTOR_SCRIPT), str(path), str(half)],
            capture_output=True,
            timeout=hard_timeout,
            env=env,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.decode("utf-8", errors="replace")
    except Exception as e:
        logger.debug("[LocalPDF] half-page retry %s: %s", path.name, e)
    return ""


def _extract_text_inline(path: Path) -> str:
    """폴백용 인라인 추출(외부 워커 스크립트 없을 때만). 페이지 캡·소프트 타임아웃 적용."""
    try:
        from PyPDF2 import PdfReader
    except ImportError:
        return ""
    try:
        max_pages = int(os.getenv("HWIDO_LOCAL_PDF_MAX_PAGES_PER_FILE", "1500") or 1500)
    except ValueError:
        max_pages = 1500
    try:
        soft_timeout = float(os.getenv("HWIDO_LOCAL_PDF_EXTRACT_TIMEOUT_S", "180") or 180.0)
    except ValueError:
        soft_timeout = 180.0
    try:
        reader = PdfReader(str(path), strict=False)
    except Exception:
        _ingest_logger.warning(
            "[v32.5][extract] EMPTY name=%s reason=pdfreader_open",
            path.name,
        )
        return ""
    parts: List[str] = []
    t0 = time.time()
    failures = 0
    for i, page in enumerate(reader.pages):
        if i >= max_pages:
            break
        if (time.time() - t0) >= soft_timeout:
            break
        try:
            t = page.extract_text()
        except Exception:
            failures += 1
            if failures > 30:
                break
            continue
        if t and t.strip():
            parts.append(t.strip())
    return "\n\n".join(parts)


def _json_skip_over_bytes() -> int:
    raw_bytes_env = os.getenv("HWIDO_LOCAL_JSON_SKIP_OVER_BYTES")
    raw_bytes = (raw_bytes_env or "").strip()
    if raw_bytes:
        try:
            return int(raw_bytes)
        except (TypeError, ValueError):
            logger.warning(
                "[LocalPDF/JSON] HWIDO_LOCAL_JSON_SKIP_OVER_BYTES 파싱 실패(%r) — KB 설정 확인",
                raw_bytes,
            )
    raw_kb = (os.getenv("HWIDO_JSON_INGEST_MAX_KB") or "").strip()
    if raw_kb:
        try:
            kb = int(raw_kb)
            return max(1, kb) * 1024
        except (TypeError, ValueError):
            logger.warning(
                "[LocalPDF/JSON] HWIDO_JSON_INGEST_MAX_KB 파싱 실패(%r) — 기본 2048KB 사용",
                raw_kb,
            )
    return 2_097_152


def _append_skipped_corpus_log(path: Path, reason: str) -> None:
    try:
        _SKIPPED_CORPUS_LOG.parent.mkdir(parents=True, exist_ok=True)
        with _SKIPPED_CORPUS_LOG.open("a", encoding="utf-8") as fh:
            fh.write(
                f"{datetime.now().isoformat(timespec='seconds')}\t{path.name}\t{reason}\n"
            )
    except OSError as e:
        logger.warning("[LocalPDF/JSON] skipped_corpus.log 기록 실패 %s: %s", path.name, e)


def _should_skip_large_json(path: Path) -> bool:
    if path.suffix.lower() != ".json":
        return False
    try:
        return path.stat().st_size > _json_skip_over_bytes()
    except OSError:
        return False


def _extract_json_text(path: Path) -> str:
    """로컬 JSON → 평문(배열·객체 재귀). PDF와 동일 청크·ingest 파이프."""
    import json as _json

    if _should_skip_large_json(path):
        skip_bytes = _json_skip_over_bytes()
        limit_kb = max(1, skip_bytes // 1024)
        logger.warning(
            "[LocalPDF/JSON] %s — 대용량 스킵(>%d bytes). 분할·요약 JSON 권장.",
            path.name,
            skip_bytes,
        )
        try:
            size_bytes = path.stat().st_size
        except OSError as e:
            logger.warning("[LocalPDF/JSON] %s 크기 확인 실패: %s", path.name, e)
            size_bytes = -1
        _append_skipped_corpus_log(
            path,
            f"skip_large_json limit_kb={limit_kb} size_bytes={size_bytes}",
        )
        return ""

    try:
        max_bytes = int(os.getenv("HWIDO_LOCAL_JSON_MAX_BYTES", "1048576") or 1048576)
    except ValueError:
        max_bytes = 1_048_576
    max_bytes = max(4096, min(8_000_000, max_bytes))
    try:
        raw_bytes = path.read_bytes()
    except OSError as e:
        logger.warning("[LocalPDF/JSON] 읽기 실패 %s: %s", path.name, e)
        return ""
    if len(raw_bytes) > max_bytes:
        logger.warning(
            "[LocalPDF/JSON] %s 크기 초과(%d > %d) — 앞부분만 파싱",
            path.name,
            len(raw_bytes),
            max_bytes,
        )
        raw_bytes = raw_bytes[:max_bytes]
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = raw_bytes.decode("utf-8", errors="replace")
    try:
        data = _json.loads(text)
    except _json.JSONDecodeError as e:
        _ingest_logger.warning("[JSON] parse fail name=%s err=%s", path.name, e)
        return ""

    _TEXT_KEYS = frozenset(
        {
            "text",
            "content",
            "body",
            "message",
            "title",
            "description",
            "summary",
            "chunk",
            "passage",
            "paragraph",
            "abstract",
            "question",
            "answer",
            "prompt",
            "response",
            "data",
            "markdown",
            "md",
        }
    )
    parts: List[str] = []

    def _walk(obj: object, depth: int = 0) -> None:
        if depth > 10 or len(parts) > 400:
            return
        if obj is None:
            return
        if isinstance(obj, str):
            s = obj.strip()
            if len(s) >= 2:
                parts.append(s)
            return
        if isinstance(obj, (int, float, bool)):
            parts.append(str(obj))
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = str(k).lower()
                if kl in _TEXT_KEYS or kl.endswith("_text") or kl.endswith("_content"):
                    _walk(v, depth + 1)
                elif isinstance(v, (str, list, dict)) and kl not in (
                    "id",
                    "uuid",
                    "hash",
                    "embedding",
                    "vector",
                    "tokens",
                ):
                    _walk(v, depth + 1)
            return
        if isinstance(obj, list):
            for item in obj[:800]:
                _walk(item, depth + 1)

    _walk(data)
    if not parts:
        return ""
    joined = "\n\n".join(parts)
    try:
        max_chars = int(os.getenv("HWIDO_LOCAL_JSON_MAX_CHARS", "120000") or 120000)
    except ValueError:
        max_chars = 120_000
    max_chars = max(8_000, min(400_000, max_chars))
    if len(joined) > max_chars:
        joined = joined[:max_chars]
    return joined


def _extract_corpus_text(path: Path) -> str:
    """PDF 또는 JSON — 단일 추출 진입점."""
    if path.suffix.lower() == ".json":
        return _extract_json_text(path)
    return _extract_text(path)


def _corpus_ingest_kind() -> str:
    return (os.getenv("HWIDO_CORPUS_INGEST_KIND") or "").strip().lower()


def _corpus_source_prefix(path: Path) -> str:
    kind = _corpus_ingest_kind()
    if kind == "language_skill":
        return "language_skill"
    if path.suffix.lower() == ".json":
        return "local_json"
    return "local_pdf"


def corpus_chunk_source_clause(column: str = "source") -> str:
    """SQL WHERE fragment — local_pdf + local_json + language_skill 청크."""
    c = column.strip() or "source"
    return (
        f"({c} LIKE 'local_pdf|%' OR {c} LIKE 'local_json|%' "
        f"OR {c} LIKE 'language_skill|%')"
    )


def _corpus_source_like_patterns(path_key: str) -> Tuple[str, ...]:
    pk = path_key
    if _corpus_ingest_kind() == "language_skill":
        return (f"language_skill|{pk}|%",)
    return (f"local_pdf|{pk}|%", f"local_json|{pk}|%")


def _corpus_header(path: Path) -> str:
    if _corpus_ingest_kind() == "language_skill" or path.parent.name == "language_skill":
        return f"[언어 스킬 JSON: {path.name} — 한국어·표현 학습용]"
    if path.suffix.lower() == ".json":
        return (
            f"[로컬 JSON: {path.name} — PDF 폴더와 동일 파이프·합법·허용 자료만]"
        )
    return (
        f"[로컬 PDF: {path.name} — 합법·무료·공개 등 보관·학습이 허용된 자료만 넣을 것]"
    )


def _chunk(body: str, size: int = CHUNK_SIZE) -> List[str]:
    body = re.sub(r"\s+", " ", (body or "").strip())
    if len(body) < 25:
        return []
    chunks: List[str] = []
    i = 0
    while i < len(body):
        piece = body[i : i + size].strip()
        if len(piece) >= 25:
            chunks.append(piece)
        i += size
    return chunks


def _delete_chunks(conn: sqlite3.Connection, path_key: str) -> None:
    for pat in _corpus_source_like_patterns(path_key):
        conn.execute(
            "DELETE FROM quantum_vector_docs WHERE source LIKE ?",
            (pat,),
        )
    try:
        for pat in _corpus_source_like_patterns(path_key):
            conn.execute(
                "DELETE FROM chunk_hashes WHERE first_pdf LIKE ?",
                (pat,),
            )
    except Exception:
        pass


def _count_db_chunks(conn: sqlite3.Connection, path_key: str) -> int:
    patterns = _corpus_source_like_patterns(path_key)
    if not patterns:
        logger.warning("[LocalPDF] source 패턴 없음 — path_key=%s", path_key)
        return 0
    where = " OR ".join(["source LIKE ?"] * len(patterns))
    row = conn.execute(
        """SELECT COUNT(*) FROM quantum_vector_docs
           WHERE """
        + where,
        tuple(patterns),
    ).fetchone()
    return int(row[0] or 0)


def _chunk_count_for_pdf(path: Path) -> int:
    """코퍼스 본문 기준 예상 청크 수(완료 판정·레거시 메타 보정용)."""
    return len(_chunk(_extract_corpus_text(path)))


def _is_pdf_ingest_complete(
    conn: sqlite3.Connection,
    path: Path,
    pk: str,
    exp_i: int,
    nxt_i: int,
    *,
    allow_extract: bool = True,
) -> Tuple[bool, int]:
    """
    학습 완료 여부. expected>0 이면 DB·메타 기준.
    expected<=0(레거시) 이면 추출 청크 수와 cdb 비교(allow_extract=False 시 미판정).
    """
    cdb = _count_db_chunks(conn, pk)
    if cdb <= 0:
        return False, 0
    if exp_i > 0:
        return (cdb >= exp_i and nxt_i >= exp_i), exp_i
    if not allow_extract:
        return False, -1
    if nxt_i < cdb:
        return False, -1
    try:
        n = _chunk_count_for_pdf(path)
    except Exception:
        return False, -1
    if n <= 0:
        return False, 0
    return (cdb >= n), n


def _sweep_retire_completed_pdfs(
    conn: sqlite3.Connection,
    pdfs: List[Path],
    root: Path,
    do_delete: bool,
    deleted_files: List[str],
) -> int:
    """
    청크 예산과 무관하게 폴더 전체를 훑어 학습 완료 PDF를 삭제/격리.
    레거시(expected=-1) 완료본이 주기 한도에 걸려 남는 문제를 해소.
    """
    if not do_delete:
        return 0
    try:
        max_legacy = int(os.getenv("HWIDO_PDF_SWEEP_LEGACY_VERIFY_MAX", "15") or 15)
    except ValueError:
        max_legacy = 15
    max_legacy = max(1, min(40, max_legacy))
    retired = 0
    legacy_checks = 0

    for path in pdfs:
        if not path.is_file():
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        abs_norm = str(path.resolve())
        pk = _path_key(abs_norm)
        row = conn.execute(
            """SELECT expected_chunks, next_chunk_index FROM local_corpus_ingest
               WHERE path_key=?""",
            (pk,),
        ).fetchone()
        exp_i = int(row[0]) if row and row[0] is not None else -1
        nxt_i = int(row[1]) if row and row[1] is not None else 0

        allow_extract = exp_i <= 0 and legacy_checks < max_legacy
        complete, expected_n = _is_pdf_ingest_complete(
            conn, path, pk, exp_i, nxt_i, allow_extract=allow_extract
        )
        if exp_i <= 0 and allow_extract:
            legacy_checks += 1
        if not complete:
            continue

        if expected_n > 0 and (exp_i != expected_n or nxt_i < expected_n):
            _upsert_progress(
                conn,
                pk,
                abs_norm,
                path.name,
                st.st_mtime,
                int(st.st_size),
                expected_n,
                expected_n,
            )
            conn.commit()

        ok, mode = _retire_pdf(path, root, QUARANTINE_DIR_NAME)
        if ok:
            _clear_meta(conn, pk)
            conn.commit()
            tag = f"{path.name}(스윕·학습완료|{mode})"
            deleted_files.append(tag)
            retired += 1
            logger.info("[LocalPDF] 스윕 정리: %s (%s)", path.name, mode)

    return retired


def sweep_completed_local_pdfs(memory_manager: "MemoryManager") -> str:
    """인제스트 없이 학습 완료 PDF만 정리(자율 루프·수동 !pdf정리)."""
    if not _delete_after_ingest_enabled():
        return "⏸️ HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST=0 — 원본 유지"
    d = resolve_pdf_dir()
    pdfs = _list_active_pdfs()
    if not pdfs:
        return f"ℹ️ 정리 대상 PDF 없음 — {d}"
    deleted: List[str] = []
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(memory_manager.db_path, timeout=60)
        conn.execute("PRAGMA busy_timeout=120000")
        _migrate_ingest_columns(conn)
        _resync_ingest_meta_for_pdfs(conn, pdfs)
        n = _sweep_retire_completed_pdfs(conn, pdfs, d, True, deleted)
        conn.commit()
    except Exception as e:
        return f"❌ PDF 스윕 실패: {e}"
    finally:
        if conn:
            conn.close()
    if not deleted:
        return f"ℹ️ 학습 완료·삭제 대기 PDF 없음 (활성 {len(pdfs)}개) — {d}"
    tail = ", ".join(deleted[:10])
    if len(deleted) > 10:
        tail += f" 외 {len(deleted) - 10}개"
    return f"✅ PDF 스윕 정리 {n}건 | {tail}"


def _delete_after_ingest_enabled() -> bool:
    # 기본 1: 학습 완료·불가 판정 시 원본 제거(보관하려면 HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST=0)
    return os.getenv("HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _unlink_pdf_under_root(path: Path, root: Path) -> bool:
    """
    코퍼스 루트 직하위 PDF 삭제(경로 이탈 방지) — Windows 핸들 잠금 대비 재시도.
    """
    try:
        rp = path.resolve()
        rr = root.resolve()
        if rp.parent != rr:
            return False
        if not rp.is_file() or not _is_corpus_file(rp):
            return False
    except OSError:
        return False

    last_err: Optional[BaseException] = None
    for attempt in range(3):
        try:
            rp.unlink()
            return True
        except PermissionError as e:
            last_err = e
            gc.collect()
            time.sleep(0.25 * (attempt + 1))
        except FileNotFoundError:
            return True
        except OSError as e:
            last_err = e
            time.sleep(0.15 * (attempt + 1))
    if last_err is not None:
        logger.info("[LocalPDF] unlink 재시도 실패 %s: %s — 격리 폴더로 이동 시도", path.name, last_err)
    return False


def _quarantine_pdf(path: Path, root: Path, subdir: str) -> bool:
    """unlink 가 안 되는 경우, 코퍼스 루트 하위 격리 폴더(`_done`/`_unusable`)로 이동.
    이동된 파일은 스캔 대상에서 자동 제외(`SCAN_EXCLUDE_DIRS`). 이동도 실패하면 False."""
    try:
        rp = path.resolve()
        rr = root.resolve()
        if rp.parent != rr or not _is_corpus_file(rp):
            return False
    except OSError:
        return False
    try:
        target_dir = rr / subdir
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / rp.name
        if target.exists():
            stem = target.stem
            ext = target.suffix
            i = 1
            while True:
                cand = target_dir / f"{stem}__{i}{ext}"
                if not cand.exists():
                    target = cand
                    break
                i += 1
                if i > 999:
                    return False
        rp.replace(target)
        logger.info("[LocalPDF] 격리 이동: %s → %s/%s", path.name, subdir, target.name)
        return True
    except OSError as e:
        logger.warning("[LocalPDF] 격리 이동 실패 %s: %s", path.name, e)
        return False


def _retire_pdf(path: Path, root: Path, subdir: str) -> Tuple[bool, str]:
    """삭제 시도 → 실패 시 격리 폴더로 이동. (성공여부, 사유태그) 반환."""
    if _unlink_pdf_under_root(path, root):
        return True, "deleted"
    if _quarantine_pdf(path, root, subdir):
        return True, f"quarantined:{subdir}"
    return False, "stuck"


def _migrate_ingest_columns(conn: sqlite3.Connection) -> None:
    cur = conn.execute("PRAGMA table_info(local_corpus_ingest)")
    have = {row[1] for row in cur.fetchall()}
    if "expected_chunks" not in have:
        try:
            conn.execute("ALTER TABLE local_corpus_ingest ADD COLUMN expected_chunks INTEGER DEFAULT -1")
        except sqlite3.OperationalError:
            pass
    if "next_chunk_index" not in have:
        try:
            conn.execute("ALTER TABLE local_corpus_ingest ADD COLUMN next_chunk_index INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass


def _upsert_progress(
    conn: sqlite3.Connection,
    path_key: str,
    abs_path: str,
    name: str,
    mtime: float,
    size: int,
    expected: int,
    next_idx: int,
) -> None:
    ts = datetime.now().isoformat()
    conn.execute(
        """INSERT INTO local_corpus_ingest (
             path_key, abs_path, file_name, mtime, size_bytes, chunk_count, ts, expected_chunks, next_chunk_index)
           VALUES (?,?,?,?,?,?,?,?,?)
           ON CONFLICT(path_key) DO UPDATE SET
             abs_path=excluded.abs_path,
             file_name=excluded.file_name,
             mtime=excluded.mtime,
             size_bytes=excluded.size_bytes,
             chunk_count=excluded.next_chunk_index,
             ts=excluded.ts,
             expected_chunks=excluded.expected_chunks,
             next_chunk_index=excluded.next_chunk_index""",
        (path_key, abs_path, name, mtime, size, next_idx, ts, expected, next_idx),
    )


def _clear_meta(conn: sqlite3.Connection, path_key: str) -> None:
    conn.execute("DELETE FROM local_corpus_ingest WHERE path_key=?", (path_key,))


def _finalize_unusable_or_done(
    conn: sqlite3.Connection,
    path: Path,
    root: Path,
    pk: str,
    do_delete: bool,
    deleted_files: List[str],
    reason: str,
) -> None:
    """DB에 넣을 텍스트가 없거나 이미 전부 반영된 상태에서 원본·메타 정리.
    추출불가는 `_unusable/`, 학습완료는 `_done/` 으로 격리 폴백."""
    _delete_chunks(conn, pk)
    _clear_meta(conn, pk)
    conn.commit()
    if not do_delete:
        return
    subdir = UNUSABLE_DIR_NAME if "추출" in reason else QUARANTINE_DIR_NAME
    ok, mode = _retire_pdf(path, root, subdir)
    if ok:
        deleted_files.append(f"{path.name}({reason}|{mode})")
        logger.info("[LocalPDF] %s — %s (%s)", reason, path.name, mode)


def _body_dedupe_key(content: str) -> str:
    norm = re.sub(r"\s+", " ", (content or "").strip())[:2000]
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _feed_evolution_tree(
    memory_manager: "MemoryManager",
    *,
    new_rows: int,
    dup_skips: int,
    files_started: int,
    deleted_files: List[str],
    total_chunks: int,
    dedupe_n: int,
    notes: List[str],
) -> None:
    """
    PDF 흡수의 결과를 휘도의 자아 트리에 직접 반영한다.

    설계:
      curiosity   ← 신규 흡수량(새로운 본문 신호) → 0.04·new_rows, 사이클당 1.5 상한
      optimization ← 정리 효율(삭제·dedupe = 시스템 군더더기 제거) → 0.08·(deleted_files+dedupe_n/4), 1.5 상한
      resilience  ← 중복 스킵·격리(파일 잠금 등 외부 마찰에도 학습 지속) → 0.02·(dup_skips/8 + quarantined), 0.6 상한
    """
    if memory_manager is None:
        return
    if new_rows <= 0 and not deleted_files and dup_skips <= 0 and dedupe_n <= 0 and files_started <= 0:
        return

    try:
        ego = memory_manager.get_latest_ego_state() or {}
    except Exception:
        ego = {"curiosity": 50.0, "resilience": 50.0, "optimization": 50.0}

    quarantined = sum(1 for tag in deleted_files if "quarantined" in tag)
    deleted_n = max(0, len(deleted_files) - quarantined)

    d_cu = min(1.5, 0.04 * float(max(0, new_rows)))
    d_op = min(1.5, 0.08 * (float(deleted_n) + float(dedupe_n) / 4.0))
    d_re = min(0.6, 0.02 * (float(max(0, dup_skips)) / 8.0 + float(quarantined)))

    if d_cu == 0.0 and d_op == 0.0 and d_re == 0.0:
        return

    new_cu = min(100.0, float(ego.get("curiosity", 50.0)) + d_cu)
    new_re = min(100.0, float(ego.get("resilience", 50.0)) + d_re)
    new_op = min(100.0, float(ego.get("optimization", 50.0)) + d_op)
    try:
        memory_manager.save_ego_state(new_cu, new_re, new_op)
    except Exception as e:
        logger.debug("[LocalPDF] ego save: %s", e)

    parts = [f"PDF 흡수 +{new_rows}청크"]
    if dup_skips:
        parts.append(f"중복스킵 {dup_skips}")
    if deleted_files:
        parts.append(f"정리 {len(deleted_files)}건(삭제 {deleted_n}/격리 {quarantined})")
    if dedupe_n:
        parts.append(f"dedupe {dedupe_n}행")
    if notes:
        parts.append("note: " + (notes[0][:80]))
    note = "[자아] " + " | ".join(parts) + f" → ego Δcu={d_cu:+.2f} Δop={d_op:+.2f} Δre={d_re:+.2f}"
    try:
        memory_manager.save_integration_note(note[:480], source="local_pdf|evolution")
    except Exception as e:
        logger.debug("[LocalPDF] integration_note: %s", e)

    try:
        memory_manager.log_autonomous_action(
            "local_corpus",
            "PDF_LEARN" if new_rows > 0 else "PDF_MAINTAIN",
            "INFO" if new_rows < 24 else "GROWTH",
            f"new={new_rows} dup={dup_skips} files={files_started} retired={len(deleted_files)} dedupe={dedupe_n}",
        )
        if deleted_files:
            memory_manager.log_autonomous_action(
                "local_corpus",
                "PDF_RETIRE",
                "INFO",
                ", ".join(deleted_files[:8])[:480],
            )
    except Exception as e:
        logger.debug("[LocalPDF] autonomous_action: %s", e)

    if new_rows > 0:
        try:
            sig = memory_manager.ingest_new_corpus_into_self_evolution()
            if sig:
                logger.info("[LocalPDF] 자기화 통합: %s", sig)
        except Exception as e:
            logger.debug("[LocalPDF] self ingest: %s", e)


def dedupe_local_pdf_sqlite(db_path: str) -> int:
    """local_pdf 행 중 정규화 본문이 같은 것은 가장 오래된 id 한 줄만 남긴다."""
    if os.getenv("HWIDO_LOCAL_PDF_DEDUPE_PASS", "1").strip().lower() not in ("1", "true", "yes", "on"):
        return 0
    try:
        lim = int(os.getenv("HWIDO_LOCAL_PDF_DEDUPE_MAX_ROWS", "12000") or 12000)
    except ValueError:
        lim = 12000
    lim = max(500, min(100_000, lim))
    conn = sqlite3.connect(db_path, timeout=20)
    rows = conn.execute(
        """SELECT id, content FROM quantum_vector_docs
           WHERE source LIKE 'local_pdf|%'
           ORDER BY id ASC LIMIT ?""",
        (lim,),
    ).fetchall()
    seen: dict[str, int] = {}
    delete_ids: List[int] = []
    for rid, content in rows:
        h = _body_dedupe_key(content or "")
        if h in seen:
            delete_ids.append(int(rid))
        else:
            seen[h] = int(rid)
    for bid in delete_ids:
        conn.execute("DELETE FROM quantum_vector_docs WHERE id=?", (bid,))
    conn.commit()
    conn.close()
    if delete_ids:
        logger.info("[LocalPDF] 본문 중복 제거 %s행", len(delete_ids))
    return len(delete_ids)


def refresh_local_corpus_library_index(memory_manager: "MemoryManager") -> None:
    """로컬 PDF 메타·통계 + 자아 컨텍스트를 한 줄 색인으로 묶어 Brain 컨텍스트·검색·자기화에 쓰이게 한다."""
    if os.getenv("HWIDO_LOCAL_PDF_LIBRARY_INDEX", "1").strip().lower() not in ("1", "true", "yes", "on"):
        return
    conn = sqlite3.connect(memory_manager.db_path, timeout=12)
    conn.execute("DELETE FROM quantum_vector_docs WHERE source = 'local_corpus|library_index'")
    conn.commit()
    rows = conn.execute(
        """SELECT file_name, expected_chunks, next_chunk_index
           FROM local_corpus_ingest ORDER BY ts DESC LIMIT 40"""
    ).fetchall()
    r1 = conn.execute(
        "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
    ).fetchone()
    cnt_lp = int(r1[0] or 0)
    r2 = conn.execute(
        """SELECT COUNT(*) FROM (
             SELECT embedding_hash FROM quantum_vector_docs
             WHERE source LIKE 'local_pdf|%' AND embedding_hash LIKE 'lpdf:%'
             GROUP BY embedding_hash) AS uq"""
    ).fetchone()
    dist_h = int(r2[0] or 0)
    r3 = conn.execute(
        "SELECT COUNT(*) FROM autonomous_actions WHERE domain='local_corpus' AND decision='PDF_LEARN'"
    ).fetchone()
    learn_events = int(r3[0] or 0)
    r4 = conn.execute(
        "SELECT COUNT(*) FROM autonomous_actions WHERE domain='local_corpus' AND decision='PDF_RETIRE'"
    ).fetchone()
    retire_events = int(r4[0] or 0)
    conn.close()

    try:
        ego = memory_manager.get_latest_ego_state() or {}
    except Exception:
        ego = {}
    try:
        focus = memory_manager.get_learning_focus_topics(6) or []
    except Exception:
        focus = []

    lines = [
        "[로컬 코퍼스 색인 — 내부 검색·연결용, 사용자에게 그대로 출력 금지]",
        f"- 로컬 PDF 청크 총 {cnt_lp}행, 유니크 본문(해시) 약 {dist_h}개.",
        f"- 학습 이벤트 PDF_LEARN={learn_events}, 정리 PDF_RETIRE={retire_events}.",
        "- 자아 상태: "
        + ", ".join(
            f"{k}={float(ego.get(k, 0.0)):.1f}"
            for k in ("curiosity", "resilience", "optimization")
            if k in ego
        )
        if ego
        else "- 자아 상태: (집계 전)",
    ]
    if focus:
        lines.append("- 중점 키워드(파일명 매칭 우선): " + ", ".join(focus[:6]))
    for fn, exp, nxt in rows:
        exp_i = int(exp) if exp is not None else -1
        nxt_i = int(nxt) if nxt is not None else 0
        if exp_i <= 0:
            st = "추출불가/빈문서"
        elif exp_i > 0 and nxt_i >= exp_i:
            st = "학습완료"
        else:
            st = f"진행 {nxt_i}/{exp_i}"
        lines.append(f"· {fn}: {st}")
    blob = "\n".join(lines)[:1950]
    if len(blob) < 45 and cnt_lp == 0 and not rows:
        return
    memory_manager.add_vector_memory(blob, source="local_corpus|library_index", domain=DOMAIN)


def _purge_chunk_hashes_for_pdf(conn: sqlite3.Connection, path: Path) -> int:
    """chunk_hashes stale dedup — header+chunk blob 기준."""
    from hwido_pdf_knowledge_router import chunk_content_hash

    text = _extract_text(path)
    if not (text or "").strip():
        return 0
    chunks = _chunk(text)
    if not chunks:
        return 0
    header = (
        f"[로컬 PDF: {path.name} — 합법·무료·공개 등 보관·학습이 허용된 자료만 넣을 것]"
    )
    deleted = 0
    for chunk_text in chunks:
        blob = f"{header}\n{chunk_text}"
        for h in (chunk_content_hash(blob), chunk_content_hash(chunk_text)):
            try:
                cur = conn.execute("DELETE FROM chunk_hashes WHERE hash=?", (h,))
                deleted += int(cur.rowcount or 0)
            except sqlite3.OperationalError:
                continue
    return deleted


def _db_retry(op, *, attempts: int = 10, base_delay: float = 0.4):
    last: Exception | None = None
    for i in range(attempts):
        try:
            return op()
        except sqlite3.OperationalError as e:
            last = e
            msg = str(e).lower()
            if "locked" not in msg and "busy" not in msg:
                raise
            if i >= attempts - 1:
                raise
            time.sleep(base_delay * (1.6**i))
    if last:
        raise last
    return None


def recover_never_attempted_zero_pdfs(
    memory_manager: "MemoryManager",
    *,
    conn: sqlite3.Connection | None = None,
    max_files: int = 3,
    only_names: list[str] | None = None,
    skip_if_has_chunks: bool = True,
) -> dict:
    """never_attempted·청크 0건 PDF를 직접 인제스트(자율 P1).

    logs/zero_chunks.json 기반. extract_zero/in_progress 는 건드리지 않음.
    """
    import json as _json

    out: dict = {"recovered": 0, "failed": 0, "items": [], "summary": ""}
    zpath = _PROJECT_ROOT / "logs" / "zero_chunks.json"
    if not zpath.is_file():
        return out
    try:
        report = _json.loads(zpath.read_text(encoding="utf-8"))
    except Exception:
        return out
    never = list(report.get("buckets", {}).get("never_attempted", []) or [])
    if only_names:
        allow = {n.strip() for n in only_names if n.strip()}
        never = [n for n in never if n in allow]
    if not never:
        return out

    own_conn = conn is None
    if own_conn:
        conn = sqlite3.connect(memory_manager.db_path, timeout=60)
        conn.execute("PRAGMA busy_timeout=120000")
    assert conn is not None

    pdf_dir = resolve_pdf_dir()
    max_files = max(1, min(7, int(max_files or 3)))
    done = 0

    for name in never:
        if done >= max_files:
            break
        path = pdf_dir / name
        if not path.is_file():
            continue
        pk = _path_key(str(path.resolve()))
        if skip_if_has_chunks and _count_db_chunks(conn, pk) > 0:
            continue
        text = _extract_text(path)
        if not (text or "").strip():
            out["items"].append({"file": name, "error": "extract_zero_still"})
            out["failed"] += 1
            continue
        entry: dict = {"file": name, "path_key": pk}
        try:

            def _reset():
                try:
                    conn.execute("DELETE FROM local_corpus_ingest WHERE path_key=?", (pk,))
                except sqlite3.OperationalError:
                    pass
                _delete_chunks(conn, pk)
                purged = _purge_chunk_hashes_for_pdf(conn, path)
                conn.commit()
                return purged

            purged = _db_retry(_reset)
            entry["chunk_hashes_purged"] = purged
        except Exception as e:
            entry["error"] = f"meta_reset_failed:{e}"
            out["items"].append(entry)
            out["failed"] += 1
            continue

        chunks = _chunk(text)
        if not chunks:
            entry["error"] = "no_chunks"
            out["items"].append(entry)
            out["failed"] += 1
            continue
        header = (
            f"[로컬 PDF: {name} — 합법·무료·공개 등 보관·학습이 허용된 자료만 넣을 것]"
        )
        inserted = 0
        dup = 0
        for j, ch in enumerate(chunks):
            blob = f"{header}\n{ch}"
            src = f"local_pdf|{pk}|p{j:04d}"

            def _ins(b=blob, s=src):
                return memory_manager.add_local_pdf_memory(
                    b, source=s, domain=DOMAIN, sqlite_conn=conn
                )

            try:
                ok = _db_retry(_ins, attempts=6)
            except Exception:
                ok = False
            if ok:
                inserted += 1
            else:
                dup += 1
        try:
            conn.commit()
        except Exception:
            pass
        entry["inserted"] = inserted
        entry["dup_skipped"] = dup
        entry["chunks_after"] = _count_db_chunks(conn, pk)
        entry["ok"] = entry["chunks_after"] > 0
        out["items"].append(entry)
        if entry["ok"]:
            out["recovered"] += 1
            done += 1
        else:
            out["failed"] += 1

    if own_conn:
        conn.close()
    out["summary"] = f"recovered={out['recovered']} failed={out['failed']}"
    return out


def ingest_local_pdf_folder(memory_manager: "MemoryManager") -> str:
    """
    PDF 폴더 스캔 → 청크를 DB에 적재(동일 본문은 insert 생략). 대형 파일은 next_chunk_index 로 이어 받기.
    학습 완료(전 청크 반영) 또는 추출 불가 시 HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST 가 켜져 있으면 원본 삭제.
    주기 끝에 SQLite 본문 중복 제거·library_index 색인 갱신.
    """
    if os.getenv("HWIDO_LOCAL_PDF_INGEST", "1").strip().lower() not in ("1", "true", "yes", "on"):
        return "⏸️ 로컬 PDF 인제스트 비활성(HWIDO_LOCAL_PDF_INGEST=0)"

    d = resolve_pdf_dir()
    d.mkdir(parents=True, exist_ok=True)

    if not d.is_dir():
        return f"❌ PDF 폴더 없음: {d}"

    try:
        from hwido_system_load import defer_heavy_learning, effective_ingest_limits

        if defer_heavy_learning(memory_manager):
            return (
                "⏸️ 로컬 코퍼스 인제스트 양보(UI 부하·메인 지연) — "
                f"{int(os.getenv('HWIDO_DEFER_HEAVY_SEC', '900') or 900)}초 후 재시도"
            )
        max_files, max_chunks = effective_ingest_limits(memory_manager)
    except Exception:
        max_files, max_chunks = 3, 48
    max_files = max(1, min(12, max_files))
    max_chunks = max(4, min(200, max_chunks))

    raw_pdfs = _list_active_pdfs()
    focus_terms: List[str] = []
    try:
        focus_terms = [
            t.lower()
            for t in (memory_manager.get_learning_focus_topics(8) or [])
            if isinstance(t, str) and len(t) >= 2
        ]
    except Exception:
        focus_terms = []

    def _focus_score(p: Path) -> int:
        if not focus_terms:
            return 0
        name = p.name.lower()
        return sum(1 for t in focus_terms if t and t in name)

    if not raw_pdfs:
        st = describe_pdf_corpus_state(memory_manager)
        if st["db_pdf_chunks"] > 0 or st["ingest_meta_rows"] > 0:
            return (
                f"ℹ️ 활성 PDF 0권 — {d} (폴더는 비었거나 학습 완료 후 비움). "
                f"DB에 PDF청크 {st['db_pdf_chunks']:,}개·ingest메타 {st['ingest_meta_rows']}행 유지. "
                f"완료격리 {st['done_quarantine']}권 · 새 PDF 넣으면 이어 받습니다."
            )
        exts = ", ".join(sorted(_corpus_suffixes()))
        return f"ℹ️ 로컬 코퍼스 0개 — {d} 에 {exts} 파일을 넣어 주세요."

    conn: sqlite3.Connection | None = None
    db_path = memory_manager.db_path
    try:
        from hwido_pdf_knowledge_router import ensure_pdf_graph_tables

        ensure_pdf_graph_tables(db_path)
    except Exception:
        pass
    try:
        conn = sqlite3.connect(db_path, timeout=60)
        conn.execute("PRAGMA busy_timeout=120000")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS local_corpus_ingest (
                path_key TEXT PRIMARY KEY,
                abs_path TEXT NOT NULL,
                file_name TEXT NOT NULL,
                mtime REAL NOT NULL,
                size_bytes INTEGER NOT NULL,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                ts TEXT NOT NULL,
                expected_chunks INTEGER DEFAULT -1,
                next_chunk_index INTEGER DEFAULT 0)"""
        )
        _migrate_ingest_columns(conn)
        conn.commit()
    except Exception as e:
        if conn:
            conn.close()
        return f"❌ DB 준비 실패: {e}"

    def _korean_filename_first(p: Path) -> int:
        """v32.14 — 한글 파일명 PDF를 먼저 처리(우선순위만, 영문 PDF 제외 아님)."""
        if any("\uac00" <= c <= "\ud7a3" for c in p.name):
            return 0
        return 1

    def _large_json_penalty(p: Path) -> int:
        if p.suffix.lower() != ".json":
            return 0
        try:
            sz = p.stat().st_size
            if sz > _json_skip_over_bytes():
                return 50
            if sz > 512_000:
                return 5
        except OSError:
            pass
        return 0

    def _sort_key(p: Path) -> tuple:
        try:
            pk = _path_key(str(p.resolve()))
            zero_first = 0 if _count_db_chunks(conn, pk) == 0 else 1
        except Exception:
            zero_first = 1
        try:
            mtime = -p.stat().st_mtime
        except OSError:
            mtime = 0.0
        return (
            zero_first,
            _korean_filename_first(p),
            _large_json_penalty(p),
            -_focus_score(p),
            mtime,
        )

    pdfs = sorted(raw_pdfs, key=_sort_key)

    if os.getenv("HWIDO_PDF_AUTO_RECOVER_ZERO", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    ):
        try:
            rec = recover_never_attempted_zero_pdfs(
                memory_manager, conn=conn, max_files=min(6, max_files)
            )
            if rec.get("recovered"):
                _ingest_logger.info(
                    "[v32.11] zero-chunk recover: %s", rec.get("summary", "")
                )
        except Exception as e:
            _ingest_logger.debug("[v32.11] zero-chunk recover skip: %s", e)

    total_chunks = 0
    new_rows = 0
    dup_skips = 0
    new_hashes: List[str] = []
    files_started = 0
    skipped = 0
    notes: List[str] = []
    deleted_files: List[str] = []
    do_delete = _delete_after_ingest_enabled()

    def _mtime_match(row_mtime: float, st_mtime: float) -> bool:
        return abs(float(row_mtime) - st_mtime) < 0.05

    try:
        _migrate_legacy_pk_for_pdfs(conn, pdfs)
        _resync_ingest_meta_for_pdfs(conn, pdfs)
        sweep_pre = _sweep_retire_completed_pdfs(conn, pdfs, d, do_delete, deleted_files)
        if sweep_pre:
            _ingest_logger.info("[v32.16] pre-sweep retired=%s", sweep_pre)

        for path in pdfs:
            if total_chunks >= max_chunks:
                _ingest_logger.warning(
                    "[v32.5][ingest] CYCLE_LIMIT chunks total=%s max=%s",
                    total_chunks,
                    max_chunks,
                )
                break
            try:
                st = path.stat()
            except OSError:
                continue
            abs_norm = str(path.resolve())
            pk = _path_key(abs_norm)

            row: Optional[Tuple] = conn.execute(
                """SELECT mtime, size_bytes, chunk_count, expected_chunks, next_chunk_index
                   FROM local_corpus_ingest WHERE path_key=?""",
                (pk,),
            ).fetchone()

            meta_ok = (
                row is not None
                and _mtime_match(float(row[0]), st.st_mtime)
                and int(row[1]) == int(st.st_size)
            )

            # 이미 진행 정보가 있고 완료된 경우: 원본만 정리하고 스킵
            if meta_ok and row is not None:
                exp = row[3]
                nxt = row[4]
                exp_i = int(exp) if exp is not None else -1
                nxt_i = int(nxt) if nxt is not None else 0
                if exp_i == 0:
                    if do_delete and path.is_file():
                        _finalize_unusable_or_done(conn, path, d, pk, do_delete, deleted_files, "추출불가")
                    else:
                        skipped += 1
                    continue
                cdb_now = _count_db_chunks(conn, pk)
                if exp_i <= 0 and cdb_now > 0 and nxt_i >= cdb_now:
                    done_legacy, exp_n = _is_pdf_ingest_complete(
                        conn, path, pk, exp_i, nxt_i, allow_extract=True
                    )
                    if done_legacy and do_delete and path.is_file():
                        if exp_n > 0:
                            _upsert_progress(
                                conn,
                                pk,
                                abs_norm,
                                path.name,
                                st.st_mtime,
                                int(st.st_size),
                                exp_n,
                                exp_n,
                            )
                        ok, mode = _retire_pdf(path, d, QUARANTINE_DIR_NAME)
                        if ok:
                            _clear_meta(conn, pk)
                            conn.commit()
                            deleted_files.append(f"{path.name}(학습완료·레거시스윕|{mode})")
                            logger.info("[LocalPDF] 레거시 완료 정리: %s", path.name)
                            skipped += 1
                            continue
                if exp_i > 0 and nxt_i >= exp_i and cdb_now >= exp_i:
                    _ingest_logger.info(
                        "[v32.5][ingest] SKIP complete name=%s pk=%s expected=%s next=%s",
                        path.name,
                        pk,
                        exp_i,
                        nxt_i,
                    )
                    if do_delete and path.is_file():
                        ok, mode = _retire_pdf(path, d, QUARANTINE_DIR_NAME)
                        if ok:
                            _clear_meta(conn, pk)
                            conn.commit()
                            deleted_files.append(f"{path.name}(학습완료|{mode})")
                            logger.info("[LocalPDF] 학습 완료 후 정리: %s (%s)", path.name, mode)
                    skipped += 1
                    continue

            if files_started >= max_files:
                _ingest_logger.warning(
                    "[v32.5][ingest] CYCLE_LIMIT files_started=%s max=%s next=%s",
                    files_started,
                    max_files,
                    path.name,
                )
                break
            files_started += 1

            # DB에 전량 반영됐으면 추출 생략·즉시 정리(next 메타와 무관하게 cdb 기준)
            if meta_ok and row is not None:
                exp_pre = int(row[3]) if row[3] is not None else -1
                nxt_pre = int(row[4]) if row[4] is not None else 0
                cdb_pre = _count_db_chunks(conn, pk)
                if exp_pre > 0 and cdb_pre >= exp_pre:
                    if do_delete and path.is_file():
                        ok, mode = _retire_pdf(path, d, QUARANTINE_DIR_NAME)
                        if ok:
                            _clear_meta(conn, pk)
                            conn.commit()
                            deleted_files.append(f"{path.name}(학습완료·캐시|{mode})")
                            logger.info("[LocalPDF] DB 반영 완료 — 추출 생략·정리: %s", path.name)
                    else:
                        skipped += 1
                    continue

            if _should_skip_large_json(path):
                notes.append(
                    f"{path.name}: 대용량 JSON 스킵(>{_json_skip_over_bytes() // 1024}KB)"
                )
                if do_delete:
                    _finalize_unusable_or_done(
                        conn, path, d, pk, True, deleted_files, "대용량JSON스킵"
                    )
                else:
                    _upsert_progress(conn, pk, abs_norm, path.name, st.st_mtime, int(st.st_size), 0, 0)
                    conn.commit()
                continue

            chunks = _chunk(_extract_corpus_text(path))
            n = len(chunks)

            if n == 0:
                if path.suffix.lower() == ".json":
                    hint = (
                        "대용량/파싱실패/텍스트필드 없음"
                        if _should_skip_large_json(path)
                        else "JSON 파싱·text 필드 없음"
                    )
                else:
                    hint = "스캔본 등"
                notes.append(f"{path.name}: 추출 텍스트 없음({hint})")
                if do_delete:
                    _finalize_unusable_or_done(conn, path, d, pk, True, deleted_files, "추출불가")
                else:
                    _delete_chunks(conn, pk)
                    _upsert_progress(conn, pk, abs_norm, path.name, st.st_mtime, int(st.st_size), 0, 0)
                    conn.commit()
                continue

            cdb = _count_db_chunks(conn, pk)

            if not meta_ok or row is None:
                _delete_chunks(conn, pk)
                start = 0
                expected = n
            else:
                exp_legacy = row[3]
                nxt_legacy = row[4]
                exp_i = int(exp_legacy) if exp_legacy is not None else -1
                nxt_i = int(nxt_legacy) if nxt_legacy is not None else 0

                if exp_i < 0:
                    if cdb >= n > 0:
                        removed = False
                        if do_delete and path.is_file():
                            ok, mode = _retire_pdf(path, d, QUARANTINE_DIR_NAME)
                            if ok:
                                _clear_meta(conn, pk)
                                conn.commit()
                                deleted_files.append(f"{path.name}(학습완료·레거시|{mode})")
                                removed = True
                        if not removed:
                            _upsert_progress(conn, pk, abs_norm, path.name, st.st_mtime, int(st.st_size), n, n)
                            conn.commit()
                        skipped += 1
                        continue
                    if cdb > 0:
                        start = cdb
                        expected = n
                    else:
                        _delete_chunks(conn, pk)
                        start = 0
                        expected = n
                else:
                    if exp_i != n:
                        _delete_chunks(conn, pk)
                        start = 0
                        expected = n
                    else:
                        start = max(nxt_i, cdb)
                        expected = n
                        if start >= expected:
                            removed = False
                            if do_delete and path.is_file():
                                ok, mode = _retire_pdf(path, d, QUARANTINE_DIR_NAME)
                                if ok:
                                    _clear_meta(conn, pk)
                                    conn.commit()
                                    deleted_files.append(f"{path.name}(학습완료|{mode})")
                                    removed = True
                            if not removed:
                                _upsert_progress(conn, pk, abs_norm, path.name, st.st_mtime, int(st.st_size), expected, start)
                                conn.commit()
                            skipped += 1
                            continue

            remaining = max_chunks - total_chunks
            if remaining <= 0:
                break
            header = _corpus_header(path)
            src_kind = _corpus_source_prefix(path)
            slice_chunks = chunks[start : start + remaining]
            written = 0
            for j, ch in enumerate(slice_chunks):
                if total_chunks >= max_chunks:
                    break
                idx = start + j
                blob = f"{header}\n{ch}"
                src = f"{src_kind}|{pk}|p{idx:04d}"
                ingest_domain = (
                    os.getenv("HWIDO_CORPUS_INGEST_DOMAIN", "").strip() or DOMAIN
                )
                if memory_manager.add_local_pdf_memory(
                    blob, source=src, domain=ingest_domain, sqlite_conn=conn
                ):
                    new_rows += 1
                    try:
                        from hwido_pdf_knowledge_router import chunk_content_hash

                        new_hashes.append(chunk_content_hash(blob))
                    except Exception:
                        pass
                else:
                    dup_skips += 1
                total_chunks += 1
                written += 1

            slice_len = len(slice_chunks)
            new_next = start + written
            if written == 0 and dup_skips > 0 and slice_len > 0:
                new_next = min(expected, start + slice_len)
            cdb_after = _count_db_chunks(conn, pk)
            if cdb_after >= expected:
                new_next = expected
            _upsert_progress(conn, pk, abs_norm, path.name, st.st_mtime, int(st.st_size), expected, new_next)
            conn.commit()

            if new_next >= expected and do_delete and path.is_file():
                ok, mode = _retire_pdf(path, d, QUARANTINE_DIR_NAME)
                if ok:
                    _clear_meta(conn, pk)
                    conn.commit()
                    deleted_files.append(f"{path.name}(학습완료|{mode})")
                    logger.info("[LocalPDF] 학습 완료 후 정리: %s (%s)", path.name, mode)

    finally:
        if conn:
            try:
                sweep_post = _sweep_retire_completed_pdfs(
                    conn, pdfs, d, do_delete, deleted_files
                )
                if sweep_post:
                    _ingest_logger.info("[v32.16] post-sweep retired=%s", sweep_post)
            except Exception as e:
                logger.debug("[LocalPDF] post-sweep: %s", e)
            conn.close()

    dedupe_n = 0
    run_dedupe = new_rows > 0 or dup_skips > 0
    if run_dedupe and os.getenv("HWIDO_LOCAL_PDF_DEDUPE_PASS", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    ):
        try:
            dedupe_n = dedupe_local_pdf_sqlite(memory_manager.db_path)
        except Exception as e:
            logger.debug("[LocalPDF] dedupe: %s", e)
    if (new_rows > 0 or deleted_files) and os.getenv(
        "HWIDO_LOCAL_PDF_LIBRARY_INDEX", "1"
    ).strip().lower() in ("1", "true", "yes", "on"):
        try:
            refresh_local_corpus_library_index(memory_manager)
        except Exception as e:
            logger.debug("[LocalPDF] library_index: %s", e)

    # === 자아 진화 트리 가산 ===
    # 1) ego_growth(curiosity·optimization·resilience) — 실제 신규 흡수·정리량에 비례
    # 2) integration_notes — 짧은 회고 한 줄
    # 3) autonomous_actions — 학습/삭제 이벤트
    # 4) self_evolution|corpus_digest — 즉시 자기화(다음 사이클 안 기다림)
    try:
        _feed_evolution_tree(
            memory_manager,
            new_rows=new_rows,
            dup_skips=dup_skips,
            files_started=files_started,
            deleted_files=deleted_files,
            total_chunks=total_chunks,
            dedupe_n=dedupe_n,
            notes=notes,
        )
    except Exception as e:
        logger.debug("[LocalPDF] evolution tree feed: %s", e)

    edges_created = 0
    try:
        from hwido_pdf_knowledge_router import (
            accumulate_pdf_refine_stats,
            build_chunk_edges_for_batch,
            pdf_ingest_refine_summary,
        )

        if new_hashes:
            edges_created = build_chunk_edges_for_batch(memory_manager.db_path, new_hashes)
        refine_line = pdf_ingest_refine_summary(
            total_chunks, new_rows, dup_skips, edges_created
        )
        accumulate_pdf_refine_stats(memory_manager, dup_skips, edges_created)
        logger.info(refine_line)
    except Exception as e:
        logger.debug("[LocalPDF] graph edges: %s", e)

    if files_started == 0 and total_chunks == 0 and skipped > 0 and not deleted_files:
        publish_ingest_task_progress(memory_manager)
        return f"ℹ️ 로컬 PDF {skipped}개 이미 반영·완료 상태 | {d}"

    publish_ingest_task_progress(memory_manager)

    tail = f"폴더: {d}"
    if new_rows or dup_skips:
        tail += f" | 신규저장 {new_rows}, 중복스킵 {dup_skips}"
        try:
            memory_manager.set_system_kv("hwido_last_pdf_new_rows", str(new_rows))
            memory_manager.set_system_kv("hwido_last_pdf_dup_skips", str(dup_skips))
            memory_manager.set_system_kv(
                "hwido_last_pdf_ingest_ts", str(int(time.time()))
            )
        except Exception:
            pass
    if dedupe_n:
        tail += f" | 정리삭제 {dedupe_n}행"
    if notes:
        tail += " | " + "; ".join(notes[:4])
    if deleted_files:
        tail += f" | 삭제: {', '.join(deleted_files[:8])}"
        if len(deleted_files) > 8:
            tail += f" 외 {len(deleted_files) - 8}개"
    return (
        f"✅ 로컬 PDF: 시작 {files_started}파일, 청크 +{total_chunks}, 스킵 {skipped} | {tail}"
    )
