import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hwido_local_pdf_corpus import _count_db_chunks, _safe_kv_split


def _memory_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE quantum_vector_docs (source TEXT)")
    return conn


def test_normal_split_and_language_skill_count_guard(monkeypatch):
    monkeypatch.setenv("HWIDO_CORPUS_INGEST_KIND", "language_skill")
    conn = _memory_conn()
    try:
        conn.executemany(
            "INSERT INTO quantum_vector_docs(source) VALUES (?)",
            [
                ("language_skill|abc|p0001",),
                ("language_skill|abc|p0002",),
                ("local_pdf|abc|p0001",),
            ],
        )
        assert _count_db_chunks(conn, "abc") == 2
        assert _safe_kv_split("title:hello") == ("title", "hello")
    finally:
        conn.close()


def test_split_without_separator_uses_default():
    assert _safe_kv_split("title-only") == ("title-only", "")


def test_split_empty_line_returns_blank_pair():
    assert _safe_kv_split("") == ("", "")


def test_split_preserves_tail_with_multiple_separators():
    assert _safe_kv_split("title:hello:world") == ("title", "hello:world")


def test_split_handles_unicode_content():
    assert _safe_kv_split("제목:안녕하세요 휘도") == ("제목", "안녕하세요 휘도")
