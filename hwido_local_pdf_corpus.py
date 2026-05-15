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

CHUNK_SIZE = 1900
DOMAIN = "local_corpus"
QUARANTINE_DIR_NAME = "_done"        # 학습 완료 후 unlink 실패 시 격리(스캔 제외)
UNUSABLE_DIR_NAME = "_unusable"      # 텍스트 추출 불가 PDF 격리(스캔 제외)
SCAN_EXCLUDE_DIRS = {QUARANTINE_DIR_NAME, UNUSABLE_DIR_NAME}

if TYPE_CHECKING:
    from hwido_kernel import MemoryManager


def resolve_pdf_dir() -> Path:
    raw = (os.getenv("HWIDO_LOCAL_PDF_DIR") or "").strip()
    if raw:
        return Path(os.path.expandvars(os.path.expanduser(raw))).resolve()
    return (Path(__file__).resolve().parent / "local_corpus" / "pdf").resolve()


def _path_key(abs_norm: str) -> str:
    return hashlib.sha256(abs_norm.encode("utf-8")).hexdigest()[:16]


def _list_active_pdfs() -> List[Path]:
    d = resolve_pdf_dir()
    if not d.is_dir():
        return []
    return [
        p
        for p in d.iterdir()
        if p.is_file()
        and p.suffix.lower() == ".pdf"
        and p.parent.name not in SCAN_EXCLUDE_DIRS
    ]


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
            path.name, int(hard_timeout),
        )
        return ""
    except FileNotFoundError as e:
        logger.warning("[LocalPDF] 서브프로세스 실행 실패: %s — 폴백", e)
        return _extract_text_inline(path)
    except Exception as e:
        logger.debug("[LocalPDF] 서브프로세스 예외 %s: %s", path.name, e)
        return ""

    elapsed = time.time() - t0
    stderr_text = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
    if proc.returncode != 0:
        logger.info(
            "[LocalPDF] %s: 추출 워커 rc=%d (%.1fs) %s",
            path.name, proc.returncode, elapsed, stderr_text[:200],
        )
        return ""

    if stderr_text:
        logger.info("[LocalPDF] %s: %s (%.1fs)", path.name, stderr_text[:200], elapsed)
    try:
        return proc.stdout.decode("utf-8", errors="replace")
    except Exception:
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
    conn.execute(
        "DELETE FROM quantum_vector_docs WHERE source LIKE ?",
        (f"local_pdf|{path_key}|%",),
    )


def _count_db_chunks(conn: sqlite3.Connection, path_key: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE ?",
        (f"local_pdf|{path_key}|%",),
    ).fetchone()
    return int(row[0] or 0)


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
        if not rp.is_file() or rp.suffix.lower() != ".pdf":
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
        if rp.parent != rr or rp.suffix.lower() != ".pdf":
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
        max_files = int(os.getenv("HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE", "2") or 2)
    except ValueError:
        max_files = 2
    try:
        max_chunks = int(os.getenv("HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN", "48") or 48)
    except ValueError:
        max_chunks = 48
    max_files = max(1, min(12, max_files))
    max_chunks = max(4, min(200, max_chunks))

    raw_pdfs = [
        p
        for p in d.iterdir()
        if p.is_file()
        and p.suffix.lower() == ".pdf"
        and p.parent.name not in SCAN_EXCLUDE_DIRS
    ]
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

    pdfs = sorted(
        raw_pdfs,
        key=lambda p: (-_focus_score(p), -p.stat().st_mtime),
    )
    if not pdfs:
        return f"ℹ️ 로컬 PDF 0개 — {d} 에 .pdf 파일을 넣어 주세요."

    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(memory_manager.db_path, timeout=12)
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
        for path in pdfs:
            if total_chunks >= max_chunks:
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
                if exp_i > 0 and nxt_i >= exp_i:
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
                break
            files_started += 1

            chunks = _chunk(_extract_text(path))
            n = len(chunks)

            if n == 0:
                notes.append(f"{path.name}: 추출 텍스트 없음(스캔본 등)")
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
            header = f"[로컬 PDF: {path.name} — 합법·무료·공개 등 보관·학습이 허용된 자료만 넣을 것]"
            slice_chunks = chunks[start : start + remaining]
            written = 0
            for j, ch in enumerate(slice_chunks):
                if total_chunks >= max_chunks:
                    break
                idx = start + j
                blob = f"{header}\n{ch}"
                src = f"local_pdf|{pk}|p{idx:04d}"
                if memory_manager.add_local_pdf_memory(blob, source=src, domain=DOMAIN):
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

            new_next = start + written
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
            conn.close()

    dedupe_n = 0
    if os.getenv("HWIDO_LOCAL_PDF_DEDUPE_PASS", "1").strip().lower() in ("1", "true", "yes", "on"):
        try:
            dedupe_n = dedupe_local_pdf_sqlite(memory_manager.db_path)
        except Exception as e:
            logger.debug("[LocalPDF] dedupe: %s", e)
    if os.getenv("HWIDO_LOCAL_PDF_LIBRARY_INDEX", "1").strip().lower() in ("1", "true", "yes", "on"):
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
