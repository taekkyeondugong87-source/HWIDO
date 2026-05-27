"""
운영·상태 질문(임베딩/PDF/DB) — 의도 분해 후 사실 기반 직답.
학술 RAG 스니펫 대신 DB·폴더·진행률을 우선한다.
"""
from __future__ import annotations

import re
import sqlite3
from typing import Any, Optional, Tuple

_EMBED_STATUS_RE = re.compile(
    r"(임베딩|embedding|벡터\s*db|벡터db|벡터\s*적재|청크\s*적재)"
    r".{0,48}(다\s*|전부|모두|완료|끝|했|한\s*거|됐|있어|있나|몇\s*개|얼마나|상황|상태|진행|확인|알려|보여)|"
    r"(전부|모두|다).{0,24}(임베딩|벡터|적재|넣었|넣었어|들어갔)|"
    r"(pdf|피디에프).{0,30}(임베딩|벡터|적재|다\s*했|전부|완료|학습\s*됐|학습\s*했)|"
    r"^(임베딩|embedding).{0,20}(상황|상태|진행|확인|알려|보여)",
    re.I,
)
_PDF_PROGRESS_RE = re.compile(
    r"(pdf|로컬\s*pdf|피디에프|폴더)"
    r".{0,40}(남|진행|어디까지|언제\s*끝|얼마나|학습\s*중|몇\s*권|학습\s*됐|학습\s*했|다\s*한|완료)|"
    r"(학습|흡수|인제스트).{0,20}(pdf|피디에프)",
    re.I,
)
_CORPUS_COVERAGE_RE = re.compile(
    r"(vdb|벡터\s*문서|quantum_vector|db\s*행|청크).{0,30}(몇|얼마|전부|다\s*들|쌓)",
    re.I,
)


def detect_operational_query(text: str) -> Optional[str]:
    """
    Returns: embed_status | pdf_progress | corpus_coverage | None
    """
    t = (text or "").strip()
    if not t or len(t) > 280:
        return None
    if _EMBED_STATUS_RE.search(t):
        return "embed_status"
    if _PDF_PROGRESS_RE.search(t):
        return "pdf_progress"
    if _CORPUS_COVERAGE_RE.search(t):
        return "corpus_coverage"
    try:
        from hwido_learning_focus import is_learning_status_question

        if is_learning_status_question(t) and re.search(
            r"(pdf|임베딩|청크|벡터|적재)", t, re.I
        ):
            return "embed_status"
    except Exception:
        pass
    return None


def _embedding_backend_label() -> str:
    try:
        from hwido_local_embeddings import get_status

        st = get_status() or {}
        be = (st.get("backend") or "unknown").strip()
        dim = st.get("dim") or st.get("dimensions") or ""
        if be == "hashing":
            return f"hashing({dim or 384}) — 의미 검색은 약하지만 RAG·적재는 동작"
        if be in ("bge-m3", "onnx", "sentence_transformers"):
            return f"{be} ({dim or '?'})"
        return be or "미확인"
    except Exception:
        return "미확인"


def _pdf_folder_stats(memory_mgr: Any = None) -> Tuple[int, str, dict]:
    try:
        from hwido_local_pdf_corpus import describe_pdf_corpus_state

        st = describe_pdf_corpus_state(memory_mgr)
        return int(st["active"]), str(st["dir"]), st
    except Exception:
        return -1, "", {}


def _db_counts(memory_mgr: Any) -> dict:
    out = {
        "total_vdb": 0,
        "local_pdf_chunks": 0,
        "arxiv_chunks": 0,
        "ingest_rows": 0,
    }
    try:
        with sqlite3.connect(memory_mgr.db_path, timeout=10) as conn:
            out["total_vdb"] = int(
                conn.execute("SELECT COUNT(*) FROM quantum_vector_docs").fetchone()[0]
            )
            out["local_pdf_chunks"] = int(
                conn.execute(
                    """SELECT COUNT(*) FROM quantum_vector_docs
                       WHERE source LIKE 'local_pdf|%'
                          OR source LIKE 'local_json|%'
                          OR source LIKE 'language_skill|%'"""
                ).fetchone()[0]
            )
            out["arxiv_chunks"] = int(
                conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'oa+arxiv%'"
                ).fetchone()[0]
            )
            out["ingest_rows"] = int(
                conn.execute("SELECT COUNT(*) FROM local_corpus_ingest").fetchone()[0]
            )
    except Exception:
        pass
    return out


def build_embed_status_reply(memory_mgr: Any) -> str:
    """「전부 임베딩 했어?」류 — DB·폴더·진행률 사실만."""
    file_n, folder, st = _pdf_folder_stats(memory_mgr)
    counts = _db_counts(memory_mgr)
    pct, done, total = 0.0, 0, 0
    try:
        from hwido_local_pdf_corpus import compute_corpus_ingest_progress

        pct, done, total = compute_corpus_ingest_progress(memory_mgr)
    except Exception:
        pass

    backend = _embedding_backend_label()
    pct_i = int(round(pct * 100))

    lines = [
        "마스터, 질문을 이렇게 이해했어요: "
        "「지금 PDF·코퍼스가 벡터 DB에 얼마나 들어갔고, 방금 주기는 새로 쌓였는지」 확인이시죠.",
        "",
    ]

    if file_n < 0:
        lines.append("로컬 PDF 폴더는 잠깐 읽지 못했어요. DB 숫자만 말씀드릴게요.")
    elif file_n == 0:
        if counts["local_pdf_chunks"] > 0 or st.get("ingest_meta_rows", 0) > 0:
            lines.append(
                f"활성 PDF는 0권이에요(학습 완료 후 폴더에서 비운 상태일 수 있어요). "
                f"DB에는 PDF 청크 {counts['local_pdf_chunks']:,}개·ingest 메타 "
                f"{st.get('ingest_meta_rows', 0)}행이 남아 있어요."
            )
            if st.get("done_quarantine", 0) > 0:
                lines.append(
                    f"완료 격리(_done) 폴더에 {st['done_quarantine']}권이 있어요."
                )
        else:
            lines.append(
                f"PDF 폴더는 비어 있어요 ({folder or 'local_corpus/pdf'}). "
                "파일을 넣으시면 자율 주기가 흡수합니다."
            )
    else:
        lines.append(
            f"PDF 폴더에는 {file_n}권이 남아 있고, "
            f"파일별 ingest 진행은 약 {pct_i}% (완료 {done}/{max(total, file_n)} 기준)예요."
        )

    lines.append(
        f"벡터 DB 전체 {counts['total_vdb']:,}행 중 "
        f"로컬 PDF 청크 {counts['local_pdf_chunks']:,}개, "
        f"학술(arXiv 등) {counts['arxiv_chunks']:,}개가 들어 있어요."
    )
    lines.append(f"임베딩 엔진: {backend}.")

    last_new = memory_mgr.get_system_kv("hwido_last_pdf_new_rows", "") or ""
    last_dup = memory_mgr.get_system_kv("hwido_last_pdf_dup_skips", "") or ""
    if last_dup or last_new:
        lines.append(
            f"가장 최근 PDF 주기: 신규 저장 {last_new or '0'}건, "
            f"중복 스킵 {last_dup or '0'}건."
        )
        if str(last_dup).isdigit() and int(last_dup) > 0 and (
            not str(last_new).isdigit() or int(last_new) == 0
        ):
            lines.append(
                "→ 이미 같은 본문이 DB에 있어서 이번엔 추가 저장 없이 건너뛴 거예요. "
                "「안 한 것」이 아니라 「이미 반영됨」에 가깝습니다."
            )

    if file_n > 0 and pct_i < 100:
        lines.append(
            "아직 폴더에 남은 PDF가 있으니, 자율 학습 주기가 이어서 흡수합니다. "
            "끝나면 폴더에서 자동으로 비워져요."
        )
    elif file_n == 0 and counts["local_pdf_chunks"] > 0:
        lines.append(
            "폴더는 비었고, 청크는 DB에 남아 있어요 — 질문하시면 이 청크를 근거로 답할게요."
        )

    lines.append(
        "\n특정 책·주제가 궁금하시면 제목이나 키워드 한 줄만 더 주세요. "
        "그때는 해당 PDF 청크만 골라 설명하겠습니다."
    )
    return "\n".join(lines)


def build_pdf_progress_reply(memory_mgr: Any) -> str:
    file_n, folder, st = _pdf_folder_stats(memory_mgr)
    counts = _db_counts(memory_mgr)
    pct, done, total = 0.0, 0, 0
    try:
        from hwido_local_pdf_corpus import compute_corpus_ingest_progress

        pct, done, total = compute_corpus_ingest_progress(memory_mgr)
    except Exception:
        pass
    pct_i = int(round(pct * 100))
    if file_n < 0:
        return (
            "마스터, PDF 폴더 상태를 잠깐 못 읽었어요. "
            f"DB에는 PDF 청크 {counts['local_pdf_chunks']:,}개가 있어요."
        )
    if file_n == 0:
        if counts["local_pdf_chunks"] > 0:
            return (
                f"마스터, 폴더에 남은 활성 PDF는 없어요(이미 흡수·비운 상태). "
                f"DB에는 PDF 청크 {counts['local_pdf_chunks']:,}개가 있어 질문에 활용할 수 있어요. "
                "새 PDF를 넣으시면 이어서 받을게요."
            )
        return (
            f"마스터, 로컬 PDF 폴더는 비어 있어요. "
            "새 파일을 넣으시면 자율 주기가 흡수합니다."
        )
    eta_lo = max(1, file_n * 3)
    eta_hi = file_n * 6
    return (
        f"마스터, PDF {file_n}권이 {folder}에 남아 있고, "
        f"진행 약 {pct_i}% (완료 {done}/{max(total, file_n)}). "
        f"DB 청크 {counts['local_pdf_chunks']:,}개. "
        f"대략 {eta_lo}~{eta_hi}분 더 걸릴 수 있어요."
    )


def build_operational_reply(kind: str, memory_mgr: Any) -> str:
    if kind == "pdf_progress":
        return build_pdf_progress_reply(memory_mgr)
    if kind == "corpus_coverage":
        c = _db_counts(memory_mgr)
        return (
            f"마스터, 벡터 DB에는 총 {c['total_vdb']:,}행이 있고, "
            f"그중 로컬 PDF {c['local_pdf_chunks']:,}, "
            f"학술 {c['arxiv_chunks']:,}, "
            f"ingest 메타 {c['ingest_rows']:,}행이에요. "
            f"임베딩: {_embedding_backend_label()}."
        )
    return build_embed_status_reply(memory_mgr)


def build_operational_context_block(text: str, memory_mgr: Any) -> str:
    """LLM 경로 — 무관한 arXiv 스니펫 대신 운영 사실 주입."""
    kind = detect_operational_query(text)
    if not kind:
        return ""
    body = build_operational_reply(memory_mgr)
    return (
        "[운영_사실 — 마스터 질문에 직접 답할 것. 아래만 근거로 쓰고 "
        "무관한 학술·양자·과거 잡담 인용 금지]\n"
        + body[:3200]
    )


def try_operational_fast_reply(text: str, memory_mgr: Any) -> Optional[str]:
    kind = detect_operational_query(text)
    if not kind:
        return None
    try:
        n = int(memory_mgr.get_system_kv("hwido_operational_reply_count", "0") or 0)
        memory_mgr.set_system_kv("hwido_operational_reply_count", str(n + 1))
        memory_mgr.set_system_kv("hwido_last_operational_kind", kind)
    except Exception:
        pass
    return build_operational_reply(kind, memory_mgr)
