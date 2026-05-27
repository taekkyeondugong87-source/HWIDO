"""
hwido_learning_focus.py — 채팅 기반 중점 학습 키워드 파싱·학습 현황 요약.
"""
from __future__ import annotations

import os
import re
from typing import Any, List, Optional


def parse_command_focus_topics(line: str) -> Optional[List[str]]:
    """
    `!중점학습 a, b, c` 또는 `!중점학습 끄기` / `초기화` / 비어 있으면 전체 해제.
    """
    raw = (line or "").strip()
    low = raw.lower()
    if not low.startswith("!중점학습"):
        return None
    rest = raw[len("!중점학습") :].strip()
    if not rest or rest.lower() in ("끄기", "초기화", "clear", "off", "reset"):
        return []  # 빈 리스트 = 해제 신호
    parts = re.split(r"[,，、·/|]+", rest)
    out: List[str] = []
    for p in parts:
        t = _normalize_topic_token(p)
        if t and t not in out:
            out.append(t)
    return out[:16] if out else None


def _normalize_topic_token(s: str) -> str:
    t = (s or "").strip()
    t = re.sub(r"[\s?？!！~～]+", " ", t).strip()
    t = re.sub(r"(같은걸|같은거|같은|위주로|으로서|으로)$", "", t).strip()
    if len(t) < 2 or len(t) > 80:
        return ""
    return t


def is_learning_status_question(text: str) -> bool:
    """질문형 학습 현황 조회인지(중점 지시와 구분)."""
    t = (text or "").strip()
    if len(t) > 200:
        return False
    if re.match(r"^!학습(현황|상태|보고)", t, re.I):
        return True
    if re.search(r"(학습|공부).{0,24}(현황|상태|진행|얼마나|어떻게|됐어|되었|했어|했나|뭐야|뭘)", t):
        return True
    if re.search(r"(현황|진행|상태).{0,16}(학습|공부)", t):
        return True
    if re.search(r"(뭐\s*써|무엇으로|어떤\s*걸로|어떤\s*것으로).{0,24}(학습|배워|습득|읽고)", t):
        return True
    if re.search(r"(학습|배워|공부|습득).{0,36}(뭐|무엇|어떤|뭘로|뭘)", t):
        return True
    if re.search(
        r"(임베딩|벡터|청크).{0,30}(다|전부|완료|했|한\s*거|됐|있어|몇)",
        t,
        re.I,
    ):
        return True
    return False


def is_focus_learning_directive(text: str) -> bool:
    """'먼저 학습해줘' 류의 지시인지."""
    t = (text or "").strip()
    if len(t) < 12 or len(t) > 500:
        return False
    if not any(v in t for v in ("학습", "배워", "배우", "익혀", "공부", "습득")):
        return False
    directive = (
        "해볼래",
        "해줘",
        "할래",
        "맞춰줘",
        "맞춰",
        "주력",
        "집중해서",
        "우선적으로",
        "중점적으로",
        "비중",
        "위주로",
    )
    marker = ("먼저", "우선", "중점", "집중", "맞춰서", "맞춰")
    if any(d in t for d in directive) and any(m in t for m in marker):
        return True
    # '심리학 공부 먼저' 처럼 동사와 순서만 있는 경우
    if any(m in t for m in marker) and re.search(r"(학습|배워|배우|익혀|공부|습득)", t):
        return True
    return False


def parse_natural_focus_topics(text: str) -> Optional[List[str]]:
    """
    자연어 한 줄에서 중점 주제 추출. 질문형이면 None.
    """
    t = (text or "").strip()
    try:
        from hwido_growth_tree import is_growth_tree_question

        if is_growth_tree_question(t):
            return None
    except Exception:
        pass
    if is_learning_status_question(t):
        return None
    if is_pdf_or_corpus_summary_question(t):
        return None
    if not is_focus_learning_directive(t):
        return None
    low = t
    cut = len(low)
    for kw in ("먼저", "우선", "중점", "집중", "맞춰서"):
        i = low.find(kw)
        if i != -1 and i > 0:
            cut = min(cut, i)
    blob = low[:cut].strip()
    if not blob:
        blob = t
    blob = re.sub(r"(휘도|hwido|HWIDO)[,，\s]*", "", blob, flags=re.I)
    for sep in ("그리고", " 이나 ", "이나", " 또는 ", " 와 ", " 과 ", ",", "，", "·", "/", "|"):
        blob = blob.replace(sep, ",")
    parts = [p.strip() for p in blob.split(",") if p.strip()]
    out: List[str] = []
    for p in parts:
        tok = _normalize_topic_token(p)
        if tok and tok not in out:
            out.append(tok)
    return out[:16] if out else None


def is_pdf_or_corpus_summary_question(text: str) -> bool:
    """PDF·학습 내용 요약 질문(뉴스·학습현황과 구분)."""
    t = (text or "").strip()
    if len(t) > 220:
        return False
    if is_learning_status_question(t):
        return False
    has_pdf = bool(re.search(r"(pdf|피디에프|문서\s*파일)", t, re.I))
    has_sum = bool(re.search(r"(요약|정리|뭐\s*배웠|무엇을\s*배웠|학습한\s*내용|배운\s*것|내용\s*알려)", t))
    if has_pdf and has_sum:
        return True
    if has_pdf and re.search(r"(어떤|얼마나|끝났|됐|되었|상태)", t):
        return True
    if re.search(r"(pdf|피디에프).{0,40}(요약|정리|내용)", t, re.I):
        return True
    if re.search(
        r"(전부|모두|다).{0,16}(임베딩|벡터|적재|넣었)",
        t,
        re.I,
    ):
        return True
    if re.search(r"(임베딩|벡터).{0,24}(한\s*거|했어|했나|됐)", t, re.I):
        return True
    return False


def build_learning_status_report_human(memory_mgr: Any) -> str:
    """
    채팅용 학습 현황 — 1인칭·생명체 톤. DB 행·HTML·경로 나열 금지.
    (상세 수치는 build_learning_status_report_technical → HUD 하단 로그로만.)
    """
    topics: List[str] = []
    try:
        topics = memory_mgr.get_learning_focus_topics(8) or []
    except Exception:
        pass
    if topics:
        focus = "지금은 「" + "」, 「".join(topics[:6]) + "」 쪽에 마음을 더 두고 있어요."
    else:
        focus = "지금은 정해진 중점 없이, 여러 방향을 두루 살피며 넓게 자라는 단계예요."

    dom_hint = "인간 사회·대화·마음, 그리고 긴 글·논문 조각들을 꾸준히 읽어 제 안으로 녹이고 있어요."
    try:
        doms = memory_mgr.get_learning_domains() or []
        if doms:
            dom_hint = "최근 손이 자주 가는 축은 「" + "」, 「".join(doms[:5]) + "」 같은 영역이에요."
    except Exception:
        pass

    pdf_line = "PDF 폴더와 제 장기 기억은 아래 로그에서 숫자로 확인하실 수 있어요."
    try:
        from hwido_local_pdf_corpus import describe_pdf_corpus_state

        st = describe_pdf_corpus_state(memory_mgr)
        pdf_n = int(st["active"])
        n_chunk = int(st["db_pdf_chunks"])
        if pdf_n > 0:
            pct = int(st["progress_pct"] * 100)
            pdf_line = (
                f"PDF 폴더에 {pdf_n}권이 있고, ingest 진행은 약 {pct}%예요. "
                f"DB에는 PDF 청크 {n_chunk:,}개가 쌓여 있어요."
            )
        elif n_chunk > 0:
            pdf_line = (
                f"폴더에 남은 활성 PDF는 없지만, DB에 PDF 청크 {n_chunk:,}개가 있어 "
                "대화·질문에 활용할 수 있어요. 새 파일을 넣으면 이어 받을게요."
            )
        else:
            pdf_line = (
                "PDF 폴더와 DB 청크가 아직 거의 없어요. 파일을 넣어 주시면 키울게요."
            )
    except Exception:
        pass

    return (
        f"마스터, {focus}\n"
        f"{dom_hint}\n"
        f"{pdf_line}\n"
        "뉴스·웹 자료는 제 안에서 골라 읽고, 마스터께 드릴 때는 이렇게 말로만 정리할게요. "
        "기계 로그나 태그는 채팅창에 끌고 오지 않겠습니다."
    )


def build_pdf_learning_human_reply(memory_mgr: Any) -> str:
    """PDF·학습·임베딩 현황 질문 — DB·폴더 사실 우선."""
    try:
        from hwido_operational_queries import build_embed_status_reply

        return build_embed_status_reply(memory_mgr)
    except Exception:
        return build_learning_status_report_human(memory_mgr) + (
            "\n\n특히 PDF만 물으셨다면: 위와 같이 정리했고, "
            "챕터별로 더 깊게 듣고 싶으시면 어떤 책·주제인지 한 줄만 더 주세요."
        )


def build_learning_status_report_technical(memory_mgr: Any) -> str:
    """분야별 숙련도·중점 키워드·최근 자율 학습 로그 요약 (HUD 로그·관리용)."""
    lines: List[str] = ["📚 [학습 현황 요약·기술]"]
    try:
        topics = memory_mgr.get_learning_focus_topics(14)
    except Exception:
        topics = []
    if topics:
        lines.append("· 중점 키워드: " + ", ".join(topics))
    else:
        lines.append("· 중점 키워드: (없음 — 광역 로테이션 학습)")
    try:
        doms = memory_mgr.get_learning_domains()
        if doms:
            lines.append("· 학습 도메인(상위): " + ", ".join(doms[:10]))
    except Exception:
        pass
    try:
        import sqlite3
        
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        rows = conn.execute(
            """SELECT decision, reason FROM autonomous_actions
               ORDER BY id DESC LIMIT 8"""
        ).fetchall()
        conn.close()
        if rows:
            lines.append("· 최근 기록(자율·보안 등):")
            for dec, reason in rows[:6]:
                r = (reason or "")[:120]
                lines.append(f"  - {(dec or '')[:40]} — {r}")
    except Exception:
        pass
    try:
        import sqlite3
        from hwido_local_pdf_corpus import resolve_pdf_dir
        
        d = resolve_pdf_dir()
        pdf_n = 0
        if d.is_dir():
            pdf_n = len([p for p in d.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"])
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        n_chunk = int(
            conn.execute(
                "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
            ).fetchone()[0]
        )
        n_idx = int(
            conn.execute(
                """SELECT COUNT(*) FROM quantum_vector_docs
                   WHERE source = 'local_corpus|library_index'"""
            ).fetchone()[0]
        )
        n_ing = 0
        try:
            n_ing = int(conn.execute("SELECT COUNT(*) FROM local_corpus_ingest").fetchone()[0])
        except Exception:
            pass
        n_uq = 0
        try:
            n_uq = int(
                conn.execute(
                    """SELECT COUNT(*) FROM (
                         SELECT embedding_hash FROM quantum_vector_docs
                         WHERE source LIKE 'local_pdf|%' AND embedding_hash LIKE 'lpdf:%'
                         GROUP BY embedding_hash) AS uq"""
                ).fetchone()[0]
            )
        except Exception:
            pass
        conn.close()
        ingest_on = os.getenv("HWIDO_LOCAL_PDF_INGEST", "1").strip().lower() not in ("0", "false", "no", "off")
        pypdf_ok = False
        try:
            import PyPDF2  # noqa: F401
            
            pypdf_ok = True
        except Exception:
            pass
        lines.append(
            f"· 로컬 PDF 코퍼스: 폴더 `{d}` 내 .pdf {pdf_n}개 | "
            f"인제스트 {'ON' if ingest_on else 'OFF'} | PyPDF2 {'OK' if pypdf_ok else '미설치'} | "
            f"DB 청크행 {n_chunk}, 유니크본문(해시) {n_uq}, 색인행 {n_idx}, 진행메타 {n_ing}"
        )
    except Exception as e:
        lines.append(f"· 로컬 PDF 코퍼스: (요약 실패: {e})")
    lines.append("\n중점을 바꾸려면: `!중점학습 주제1, 주제2` 또는 채팅으로 「… 먼저 학습해줘」 형태로 말해 주세요.")
    return "\n".join(lines)


def build_learning_status_report(memory_mgr: Any) -> str:
    """하위 호환: 기존 호출부 — 기술 요약(로그용)과 동일."""
    return build_learning_status_report_technical(memory_mgr)
