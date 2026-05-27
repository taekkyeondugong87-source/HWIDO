"""
hwido_language_skill_corpus.py — 한국어·언어 스킬 JSON 전용 코퍼스.

PDF 인제스트와 분리:
  · 폴더: local_corpus/language_skill/*.json
  · DB source: language_skill|<path_key>|p####
  · 대용량 JSON도 주기별 청크 적재(삭제하지 않음)
  · 대화·합성·RAG에서 자연스럽게 회수
"""
from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, List, Tuple

logger = logging.getLogger("HwidoLanguageSkill")

if TYPE_CHECKING:
    from hwido_kernel import MemoryManager

_PROJECT_ROOT = Path(__file__).resolve().parent
_DIR_NAME = "language_skill"


def default_language_skill_dir() -> Path:
    return (_PROJECT_ROOT / "local_corpus" / _DIR_NAME).resolve()


def resolve_language_skill_dir() -> Path:
    raw = (os.getenv("HWIDO_LANGUAGE_SKILL_DIR") or "").strip()
    if not raw:
        return default_language_skill_dir()
    p = Path(os.path.expandvars(os.path.expanduser(raw)))
    if not p.is_absolute():
        p = (_PROJECT_ROOT / p).resolve()
    else:
        p = p.resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def language_skill_ingest_enabled() -> bool:
    return os.getenv("HWIDO_LANGUAGE_SKILL_INGEST", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _ingest_env_overrides() -> dict[str, str]:
    sk = resolve_language_skill_dir()
    return {
        "HWIDO_LOCAL_PDF_DIR": str(sk),
        "HWIDO_LOCAL_CORPUS_EXTENSIONS": ".json",
        "HWIDO_LOCAL_JSON_INGEST": "1",
        "HWIDO_CORPUS_INGEST_KIND": "language_skill",
        "HWIDO_CORPUS_INGEST_DOMAIN": "language_skill",
        "HWIDO_LOCAL_PDF_DELETE_AFTER_INGEST": "0",
        "HWIDO_LOCAL_JSON_SKIP_OVER_BYTES": (
            os.getenv("HWIDO_LANGUAGE_SKILL_JSON_SKIP_OVER_BYTES", "67108864") or "67108864"
        ),
        "HWIDO_LOCAL_JSON_MAX_BYTES": (
            os.getenv("HWIDO_LANGUAGE_SKILL_JSON_READ_BYTES", "8388608") or "8388608"
        ),
        "HWIDO_LOCAL_JSON_MAX_CHARS": (
            os.getenv("HWIDO_LANGUAGE_SKILL_JSON_MAX_CHARS", "200000") or "200000"
        ),
        "HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE": (
            os.getenv("HWIDO_LANGUAGE_SKILL_MAX_FILES_PER_CYCLE", "1") or "1"
        ),
        "HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN": (
            os.getenv("HWIDO_LANGUAGE_SKILL_MAX_CHUNKS_PER_RUN", "32") or "32"
        ),
    }


def migrate_json_from_pdf_folder() -> Tuple[int, List[str]]:
    """
    local_corpus/pdf 에 남은 *.json 을 language_skill 로 이동(덮어쓰기 없음).
    Returns (moved_count, notes).
    """
    from hwido_local_pdf_corpus import default_pdf_dir, resolve_pdf_dir

    src = resolve_pdf_dir()
    dst = resolve_language_skill_dir()
    dst.mkdir(parents=True, exist_ok=True)
    moved = 0
    notes: List[str] = []
    if not src.is_dir():
        return 0, [f"PDF 폴더 없음: {src}"]

    for p in sorted(src.glob("*.json")):
        if not p.is_file():
            continue
        target = dst / p.name
        if target.exists():
            notes.append(f"스킵(이미 있음): {p.name}")
            try:
                p.unlink()
            except OSError:
                pass
            continue
        try:
            shutil.move(str(p), str(target))
            moved += 1
            logger.info("[LanguageSkill] JSON 이동: %s → %s", p.name, dst)
        except OSError as e:
            notes.append(f"이동 실패 {p.name}: {e}")

    if moved:
        notes.insert(0, f"JSON {moved}개 → {dst}")
    return moved, notes


def describe_language_skill_state(memory_manager: "MemoryManager | None" = None) -> dict:
    import sqlite3

    d = resolve_language_skill_dir()
    files = sorted(d.glob("*.json")) if d.is_dir() else []
    out = {
        "dir": str(d),
        "active_json": len(files),
        "db_chunks": 0,
        "ingest_meta_rows": 0,
    }
    if memory_manager is not None:
        try:
            conn = sqlite3.connect(memory_manager.db_path, timeout=8)
            out["db_chunks"] = int(
                conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'language_skill|%'"
                ).fetchone()[0]
            )
            out["ingest_meta_rows"] = int(
                conn.execute(
                    """SELECT COUNT(*) FROM local_corpus_ingest
                       WHERE abs_path LIKE ?""",
                    (f"%{_DIR_NAME}%",),
                ).fetchone()[0]
            )
            conn.close()
        except Exception as e:
            logger.debug("[LanguageSkill] state: %s", e)
    return out


def format_language_skill_status_line(memory_manager: "MemoryManager | None" = None) -> str:
    st = describe_language_skill_state(memory_manager)
    return (
        f"[언어스킬] {st['dir']} · JSON {st['active_json']} · "
        f"DB청크 {st['db_chunks']:,} · 메타 {st['ingest_meta_rows']}"
    )


def ingest_language_skill_folder(memory_manager: "MemoryManager") -> str:
    """언어 스킬 JSON 폴더 인제스트(환경 스코프 후 기존 파이프 재사용)."""
    if not language_skill_ingest_enabled():
        return "⏸️ 언어 스킬 인제스트 비활성(HWIDO_LANGUAGE_SKILL_INGEST=0)"

    migrate_json_from_pdf_folder()

    overrides = _ingest_env_overrides()
    prev: dict[str, str | None] = {}
    for k, v in overrides.items():
        prev[k] = os.environ.get(k)
        os.environ[k] = v
    try:
        from hwido_local_pdf_corpus import ingest_local_pdf_folder

        msg = ingest_local_pdf_folder(memory_manager)
        if msg.startswith("✅") or msg.startswith("ℹ️"):
            return f"🈯 언어스킬 {msg}"
        return f"🈯 언어스킬 {msg}"
    finally:
        for k, old in prev.items():
            if old is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = old
        os.environ.pop("HWIDO_CORPUS_INGEST_KIND", None)
        os.environ.pop("HWIDO_CORPUS_INGEST_DOMAIN", None)


def sample_language_skill_snippets(
    memory_manager: "MemoryManager",
    query_hint: str = "",
    limit: int = 4,
) -> List[str]:
    """대화·한국어 합성용 — language_skill 청크에서 짧은 발췌."""
    import re
    import sqlite3

    toks = [t for t in re.findall(r"[가-힣a-zA-Z]{2,}", query_hint or "") if len(t) >= 2][:4]
    out: List[str] = []
    try:
        conn = sqlite3.connect(memory_manager.db_path, timeout=8)
        if toks:
            clause = " OR ".join(["content LIKE ?"] * len(toks))
            params: list = [f"%{t}%" for t in toks]
            params.append(limit)
            rows = conn.execute(
                f"""SELECT content FROM quantum_vector_docs
                    WHERE source LIKE 'language_skill|%'
                      AND length(content) > 30
                      AND ({clause})
                    ORDER BY id DESC LIMIT ?""",
                params,
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source LIKE 'language_skill|%'
                     AND length(content) > 40
                   ORDER BY id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        conn.close()
        for (c,) in rows:
            s = (c or "").strip().replace("\n", " ")[:220]
            if len(s) >= 12 and s not in out:
                out.append(s)
    except Exception as e:
        logger.debug("[LanguageSkill] sample: %s", e)
    return out[:limit]
