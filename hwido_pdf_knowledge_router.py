"""
hwido_pdf_knowledge_router.py — v27 PDF 다축 지식 라우터 (Phase 1)

마스터 지시: HWIDO_PDF_AXIS_ROUTING=1 일 때만 로컬 PDF 청크에 축(axis) 라벨을 붙인다.
기본값은 .env 에서 OFF — 라우터 함수만 로드되어도 부작용 없음.

분류 시 `AXIS_KEYWORDS`(AGI·관계 축), `PERSONA_AXIS_KEYWORDS`(자기·의미·전통 등),
`TRANSLATION_AXIS_KEYWORDS`(번역·언어학·평가)를 병합한 `ROUTING_KEYWORDS`로 매칭한다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import re
import sqlite3
import time
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

logger = logging.getLogger("HwidoPdfRouter")

AXIS_KEYWORDS: Dict[str, List[str]] = {
    "self_reference": [
        "self-improving",
        "godel machine",
        "self-evolving",
        "recursive",
        "meta-learning",
        "schmidhuber",
        "자기개선",
        "메타학습",
    ],
    "consciousness": [
        "consciousness",
        "global workspace",
        "iit",
        "integrated information",
        "phi",
        "baars",
        "tononi",
        "의식",
        "전역 작업공간",
    ],
    "active_inference": [
        "free energy",
        "active inference",
        "friston",
        "predictive coding",
        "surfing uncertainty",
        "자유에너지",
        "능동추론",
    ],
    "open_ended": [
        "open-ended",
        "novelty search",
        "artificial life",
        "autopoiesis",
        "evolution",
        "maturana",
        "개방형",
        "다양성 탐색",
    ],
    "curiosity": [
        "intrinsic motivation",
        "curiosity",
        "developmental",
        "oudeyer",
        "learning progress",
        "내재동기",
        "호기심",
        "학습진행",
    ],
    "alignment": [
        "constitutional",
        "alignment",
        "harmlessness",
        "neuro-symbolic",
        "safety",
        "헌장",
        "안전",
        "정렬",
    ],
    "attachment": [
        "attachment",
        "bowlby",
        "ainsworth",
        "secure base",
        "strange situation",
        "internal working model",
        "애착",
        "안정형",
        "회피형",
        "불안형",
        "내적작동모델",
        "안전기지",
    ],
    "theory_of_mind": [
        "theory of mind",
        "mentalizing",
        "false belief",
        "premack",
        "baron-cohen",
        "mindreading",
        "마음이론",
        "타인의 마음",
        "관점취하기",
        "거짓믿음",
        "의도추론",
    ],
    "moral_psych": [
        "moral foundations",
        "haidt",
        "righteous mind",
        "care harm",
        "fairness",
        "loyalty",
        "도덕기반",
        "도덕직관",
        "공정성",
        "충성",
        "권위",
        "신성",
        "돌봄",
        "양심",
    ],
    "social_network": [
        "weak ties",
        "granovetter",
        "social capital",
        "putnam",
        "bowling alone",
        "bridging",
        "약한유대",
        "강한유대",
        "사회자본",
        "관계망",
        "연결망",
        "사회연결망",
    ],
    "empathy": [
        "empathy-altruism",
        "batson",
        "compassion",
        "nonviolent communication",
        "rosenberg",
        "nvc",
        "공감",
        "연민",
        "이타",
        "동정",
        "측은지심",
        "비폭력대화",
        "감정",
        "욕구",
    ],
    "korean_relate": [
        "jeong",
        "정",
        "우리",
        "confucian",
        "neo-confucian",
        "한국",
        "관계주의",
        "효",
        "예",
        "체면",
        "눈치",
        "맥락",
        "공동체",
        "가족주의",
        "집단주의",
    ],
    "dramaturgy": [
        "goffman",
        "presentation of self",
        "front stage",
        "back stage",
        "impression management",
        "인상관리",
        "체면",
        "사회적자아",
        "역할연기",
        "공적자아",
        "사적자아",
    ],
}

# 페르소나·자기·관계·의미 축 — PDF 자동 라우팅 확장 (v28+)
PERSONA_AXIS_KEYWORDS: Dict[str, List[str]] = {
    "self_neuro": [
        "self comes to mind",
        "consciousness",
        "core self",
        "autobiographical self",
        "neural self",
    ],
    "self_compassion": [
        "self-compassion",
        "self compassion",
        "self-kindness",
        "common humanity",
        "mindful self",
    ],
    "meaning_purpose": [
        "man's search for meaning",
        "logotherapy",
        "frankl",
        "meaning of life",
        "existential",
    ],
    "authentic_self": [
        "on becoming a person",
        "carl rogers",
        "client-centered",
        "congruence",
        "unconditional positive",
    ],
    "dual_thinking": [
        "thinking fast and slow",
        "system 1",
        "system 2",
        "heuristic",
        "cognitive bias",
    ],
    "virtue_ethics": [
        "nicomachean",
        "aristotle",
        "eudaimonia",
        "phronesis",
        "virtue",
    ],
    "stoic_calm": [
        "meditations",
        "marcus aurelius",
        "stoic",
        "epictetus",
        "amor fati",
    ],
    "taoist_wuwei": [
        "tao te ching",
        "lao tzu",
        "wu wei",
        "ziran",
        "dao",
    ],
    "emotional_iq": [
        "emotional intelligence",
        "goleman",
        "self-awareness",
        "empathy",
        "social skills",
    ],
    "korean_nunchi": [
        "눈치",
        "nunchi",
        "한국인의 심리",
        "체면",
        "정",
    ],
    "nonverbal_signal": [
        "nonverbal",
        "body language",
        "mehrabian",
        "knapp",
        "paralanguage",
    ],
    "cultural_dim": [
        "hofstede",
        "power distance",
        "individualism",
        "collectivism",
        "uncertainty avoidance",
    ],
    "habit_science": [
        "atomic habits",
        "habit loop",
        "james clear",
        "cue routine reward",
        "1% better",
    ],
    "flourishing_perma": [
        "flourish",
        "seligman",
        "perma",
        "positive psychology",
        "well-being",
    ],
    "korean_neoconfucian": [
        "toegye",
        "yulgok",
        "이기론",
        "사단칠정",
        "수기치인",
    ],
}

# 번역·한국어 언어학·평가 축 — PDF 자동 라우팅 확장
TRANSLATION_AXIS_KEYWORDS: Dict[str, List[str]] = {
    "translation_kr_en": [
        "한영번역",
        "한-영 번역",
        "korean-english translation",
        "ko-en",
        "en-ko",
        "번역 말뭉치",
        "parallel corpus",
        "bilingual corpus",
        "신경망 번역",
        "nmt",
    ],
    "korean_linguistics": [
        "한국어 문법",
        "korean grammar",
        "korean linguistics",
        "세종 코퍼스",
        "sejong corpus",
        "morpheme",
        "형태소",
        "조사",
        "어미",
    ],
    "translation_eval": [
        "bleu",
        "translation evaluation",
        "번역 평가",
        "정확도",
        "fluency",
        "adequacy",
    ],
    "korean_official_lex": [
        "국립국어원",
        "표준국어대사전",
        "공식 용어",
        "korean official",
        "표준 번역어",
    ],
}

# v30.0-C 라이프스타일 4축 — 수면·습관·집중·성장 마인드셋 (검증·다축 종합 응답)
V30_LIFESTYLE_AXIS_KEYWORDS: Dict[str, List[str]] = {
    "sleep_science": [
        "why we sleep",
        "matthew walker",
        "sleep deprivation",
        "circadian",
        "rem sleep",
        "수면",
        "잠",
        "자려",
        "푹 자",
        "잘 자",
        "취침",
        "기상",
        "불면",
        "수면 부채",
        "수면의 질",
    ],
    "habit_loop": [
        "power of habit",
        "habit loop",
        "cue routine reward",
        "charles duhigg",
        "atomic habits",
        "습관",
        "습관 루프",
        "반복",
        "신호",
        "보상",
    ],
    "deep_work": [
        "deep work",
        "cal newport",
        "focused work",
        "distraction",
        "집중",
        "몰입",
        "딥워크",
        "산만",
        "주의력",
        "집중력",
    ],
    "growth_mindset": [
        "growth mindset",
        "carol dweck",
        "fixed mindset",
        "mindset",
        "마인드셋",
        "성장 마인드",
        "고정관념",
        "노력",
        "학습 가능",
        "더 깊이",
        "어떻게 해야",
        "개선",
        "성장",
    ],
}

_SOURCE_AXIS_HINTS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("sleep_science", ("walker", "why_we_sleep", "sleep", "jsm-", "jcn.", "jkms.", "수면")),
    ("habit_loop", ("duhigg", "habit", "power_of_habit", "power-of-habit")),
    ("deep_work", ("newport", "deep_work", "deep-work", "deep work")),
    ("growth_mindset", ("dweck", "mindset", "growth-mindset", "growth_mindset")),
)


def classify_pdf_source(source: str) -> str:
    """파일명·source 태그로 v30 라이프스타일 축 추정."""
    s = (source or "").lower().replace("\\", "/")
    for axis, hints in _SOURCE_AXIS_HINTS:
        if any(h in s for h in hints):
            return axis
    return "general"


def resolve_pdf_axis(text: str, source: str = "") -> str:
    """소스 힌트 → 청크 키워드 순으로 축 결정."""
    ax = classify_pdf_source(source)
    if ax != "general":
        return ax
    return classify_pdf_chunk(text)


def infer_lifestyle_axes_from_query(text: str) -> List[str]:
    """질문에서 v30 4축 중 매칭되는 축(순서 고정)."""
    t = (text or "").lower()
    if not t.strip():
        return []
    order = ("deep_work", "habit_loop", "sleep_science", "growth_mindset")
    hits: List[str] = []
    for axis in order:
        for kw in V30_LIFESTYLE_AXIS_KEYWORDS.get(axis, []):
            if kw.lower() in t:
                hits.append(axis)
                break
    lifestyle4 = frozenset(order)
    if lifestyle4.issubset(frozenset(hits)):
        return list(order)
    if len(hits) >= 3 and "growth_mindset" not in hits:
        hits.append("growth_mindset")
    return hits


def merge_pdf_axes_for_turn(user_input: str, context_axioms: str) -> List[str]:
    """질문 의도 축 + RAG 컨텍스트 축을 합집합(중복 제거, 질문 축 우선)."""
    merged: List[str] = []
    seen: Set[str] = set()
    for ax in infer_lifestyle_axes_from_query(user_input):
        if ax not in seen:
            merged.append(ax)
            seen.add(ax)
    for ax in distinct_pdf_axes_in_context(context_axioms or ""):
        if ax not in seen:
            merged.append(ax)
            seen.add(ax)
    return merged


def _merged_routing_keywords() -> Dict[str, List[str]]:
    """AGI 축 + 페르소나 축 + 번역 축 병합. 동일 축명이 생기면 키워드 리스트를 이어 붙인다."""
    out: Dict[str, List[str]] = {k: list(v) for k, v in AXIS_KEYWORDS.items()}
    for axis, kws in PERSONA_AXIS_KEYWORDS.items():
        if axis in out:
            out[axis].extend(list(kws))
        else:
            out[axis] = list(kws)
    for axis, kws in TRANSLATION_AXIS_KEYWORDS.items():
        if axis in out:
            out[axis].extend(list(kws))
        else:
            out[axis] = list(kws)
    for axis, kws in V30_LIFESTYLE_AXIS_KEYWORDS.items():
        if axis in out:
            out[axis].extend(list(kws))
        else:
            out[axis] = list(kws)
    return out


ROUTING_KEYWORDS: Dict[str, List[str]] = _merged_routing_keywords()


def classify_pdf_chunk(text: str) -> str:
    """
    청크 본문에서 AXIS_KEYWORDS + PERSONA_AXIS_KEYWORDS + TRANSLATION_AXIS_KEYWORDS
    병합 축 중 가장 잘 맞는 축을 고른다. 동률·무득점이면 general.
    """
    try:
        t = (text or "").lower()
        scores: Dict[str, int] = {k: 0 for k in ROUTING_KEYWORDS}
        for axis, kws in ROUTING_KEYWORDS.items():
            for kw in kws:
                if kw.lower() in t:
                    scores[axis] += 1
        best = max(scores.values()) if scores else 0
        if best <= 0:
            return "general"
        winners = [a for a, s in scores.items() if s == best]
        return winners[0] if len(winners) == 1 else "general"
    except Exception:
        return "general"


def routed_pdf_domain(chunk_text: str, base_domain: str = "local_corpus") -> str:
    """학습 도메인 숙련도 집계용 문자열. 축이 general 이면 base_domain 유지."""
    try:
        ax = classify_pdf_chunk(chunk_text)
        if ax == "general":
            return base_domain
        return f"pdf:{ax}"
    except Exception:
        return base_domain


def axiom_to_decision_rule(axiom_row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Phase 2+ 에서 axiom 한 행을 구조화 룰로 변환할 예약 훅.
    Phase 1 에서는 항상 None (하위 호환).
    """
    return None


def apply_axioms_to_modules(*_a: Any, **_k: Any) -> None:
    """
    부팅·주기마다 각 모듈 가중치를 갱신할 예약 훅.
    Phase 1 에서는 no-op.
    """
    return None


# ── v29.1 PDF 중복 제거 + 추론 연결 그래프 ───────────────────────────────────

_TOKEN_RE = re.compile(r"[\w가-힣]{2,}")


def _pdf_dedup_on() -> bool:
    v = (os.getenv("HWIDO_PDF_DEDUP", "1") or "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def _pdf_graph_on() -> bool:
    v = (os.getenv("HWIDO_PDF_GRAPH_HOPS", "2") or "2").strip()
    try:
        return int(v) > 0
    except (TypeError, ValueError):
        return True


def _graph_topk() -> int:
    try:
        return max(1, min(12, int(os.getenv("HWIDO_PDF_GRAPH_TOPK", "5") or 5)))
    except (TypeError, ValueError):
        return 5


KOREAN_RATIO_RE = re.compile(r"[가-힣]")
_HANGUL_CHAR_RE = KOREAN_RATIO_RE


def detect_korean_ratio(text: str) -> float:
    if not text:
        return 0.0
    return len(KOREAN_RATIO_RE.findall(text)) / max(len(text), 1)


def adaptive_similarity_threshold(text: str, env: Optional[Dict[str, str]] = None) -> float:
    """한국어 우세(≥30%) → HWIDO_PDF_GRAPH_SIM_MIN_KOREAN, else VIZ/SIM 기본."""
    e = env if env is not None else os.environ
    kr_ratio = detect_korean_ratio(text or "")
    if kr_ratio >= 0.30:
        return float(e.get("HWIDO_PDF_GRAPH_SIM_MIN_KOREAN", "0.45") or 0.45)
    try:
        return float(
            e.get("HWIDO_VIZ_MIN_SIMILARITY")
            or e.get("HWIDO_PDF_GRAPH_SIM_MIN", "0.72")
            or 0.72
        )
    except (TypeError, ValueError):
        return 0.72


def _korean_token_ratio(text: str) -> float:
    return detect_korean_ratio(normalize_chunk_text(text))


def _graph_sim_threshold() -> float:
    return adaptive_similarity_threshold("", os.environ)


def _adaptive_sim_threshold(
    language: str = "auto",
    text_a: str = "",
    text_b: str = "",
) -> float:
    if (language or "auto").strip().lower() in ("ko", "korean", "kr"):
        return adaptive_similarity_threshold("한글", os.environ)
    if (language or "auto").strip().lower() in ("en", "english"):
        return adaptive_similarity_threshold("english text only", os.environ)
    combined = f"{text_a} {text_b}".strip()
    if combined:
        return adaptive_similarity_threshold(combined, os.environ)
    return adaptive_similarity_threshold("", os.environ)


def normalize_chunk_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def chunk_content_hash(text: str) -> str:
    norm = normalize_chunk_text(text)[:512]
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


_PDF_GRAPH_TABLES_READY: set[str] = set()


def ensure_pdf_graph_tables(db_path: str) -> None:
    """chunk_hashes / chunk_edges — 파일당 1회만 DDL (인제스트 루프 DB 부하 절감)."""
    if db_path in _PDF_GRAPH_TABLES_READY:
        return
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS chunk_hashes (
                hash TEXT PRIMARY KEY,
                first_pdf TEXT,
                axis TEXT,
                ref_count INTEGER NOT NULL DEFAULT 1,
                created_ts REAL
            )"""
        )
        cols = {r[1] for r in conn.execute("PRAGMA table_info(chunk_hashes)").fetchall()}
        if "created_ts" not in cols:
            conn.execute("ALTER TABLE chunk_hashes ADD COLUMN created_ts REAL")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS chunk_edges (
                chunk_a TEXT NOT NULL,
                chunk_b TEXT NOT NULL,
                similarity REAL NOT NULL,
                shared_axes TEXT,
                PRIMARY KEY (chunk_a, chunk_b)
            )"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_chunk_edges_a ON chunk_edges(chunk_a)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_chunk_edges_b ON chunk_edges(chunk_b)"
        )
        conn.commit()
        _PDF_GRAPH_TABLES_READY.add(db_path)
    finally:
        conn.close()


def purge_chunk_hashes_for_path_key(
    db_path: str, path_key: str, conn: Optional[sqlite3.Connection] = None
) -> int:
    """
  local_pdf|{path_key}|* 청크 삭제 시 chunk_hashes 잔존하면 재인제스트가 전부 dup 스킵된다.
    반환: 삭제된 hash 행 수.
    """
    pattern = f"local_pdf|{path_key}|%"
    own = conn is None
    if own:
        conn = sqlite3.connect(db_path, timeout=10)
    try:
        cur = conn.execute("DELETE FROM chunk_hashes WHERE first_pdf LIKE ?", (pattern,))
        if own:
            conn.commit()
        return int(cur.rowcount or 0)
    finally:
        if own and conn is not None:
            conn.close()


def check_chunk_duplicate(
    db_path: str,
    text: str,
    source: str = "",
    axis: str = "",
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[bool, str]:
    """
    중복이면 (True, hash). 신규면 chunk_hashes에 등록 후 (False, hash).
    """
    if not _pdf_dedup_on():
        return False, chunk_content_hash(text)
    h = chunk_content_hash(text)
    ensure_pdf_graph_tables(db_path)
    own = conn is None
    if own:
        conn = sqlite3.connect(db_path, timeout=10)
    try:
        row = conn.execute(
            "SELECT ref_count FROM chunk_hashes WHERE hash=?", (h,)
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE chunk_hashes SET ref_count = ref_count + 1 WHERE hash=?",
                (h,),
            )
            conn.commit()
            return True, h
        pdf_tag = (source or "")[:120]
        conn.execute(
            "INSERT INTO chunk_hashes (hash, first_pdf, axis, ref_count, created_ts) VALUES (?,?,?,1,?)",
            (h, pdf_tag, axis or "general", time.time()),
        )
        if own:
            conn.commit()
        return False, h
    finally:
        if own and conn is not None:
            conn.close()


def _token_jaccard(a: str, b: str) -> float:
    ta = set(_TOKEN_RE.findall(normalize_chunk_text(a)))
    tb = set(_TOKEN_RE.findall(normalize_chunk_text(b)))
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


def _shared_axes_label(ax_a: str, ax_b: str) -> str:
    parts = []
    if ax_a and ax_a != "general":
        parts.append(ax_a)
    if ax_b and ax_b != "general" and ax_b not in parts:
        parts.append(ax_b)
    return ",".join(parts) if parts else "general"


def _upsert_edge(
    conn: sqlite3.Connection,
    ha: str,
    hb: str,
    sim: float,
    axes: str,
) -> None:
    if ha > hb:
        ha, hb = hb, ha
    conn.execute(
        """INSERT INTO chunk_edges (chunk_a, chunk_b, similarity, shared_axes)
           VALUES (?,?,?,?)
           ON CONFLICT(chunk_a, chunk_b) DO UPDATE SET
             similarity = MAX(chunk_edges.similarity, excluded.similarity),
             shared_axes = excluded.shared_axes""",
        (ha, hb, float(sim), axes),
    )


def _embedding_phase_active(db_path: str, body_hash: str) -> bool:
    """v32.4-A: tombstone 청크는 edge 후보에서 제외."""
    v = (os.getenv("HWIDO_EMBEDDING_GC") or "0").strip().lower()
    if v not in ("1", "true", "yes", "on"):
        return True
    eh = f"lpdf:{body_hash}" if not str(body_hash).startswith("lpdf:") else body_hash
    try:
        conn = sqlite3.connect(db_path, timeout=5)
        row = conn.execute(
            "SELECT soft_deleted FROM embedding_access_log WHERE embedding_id=? LIMIT 1",
            (eh,),
        ).fetchone()
        conn.close()
        return row is None or int(row[0] or 0) == 0
    except Exception:
        return True


def build_chunk_edges_for_batch(
    db_path: str,
    new_hashes: List[str],
    sim_min: Optional[float] = None,
    topk: Optional[int] = None,
) -> int:
    """흡수 종료 시 신규 청크와 최근 local_pdf 청크 간 유사도 edge 기록. 반환: 생성 edge 수."""
    if not new_hashes or not _pdf_graph_on():
        return 0
    default_sim = _graph_sim_threshold()
    sim_min = sim_min if sim_min is not None else default_sim
    topk = topk if topk is not None else _graph_topk()
    ensure_pdf_graph_tables(db_path)
    conn = sqlite3.connect(db_path, timeout=15)
    edges_added = 0
    try:
        recent: List[Tuple[str, str, str]] = []
        for h, content, axis in conn.execute(
            """SELECT substr(embedding_hash, 6), content, COALESCE(axis_label,'')
               FROM quantum_vector_docs
               WHERE embedding_hash LIKE 'lpdf:%' AND length(content) > 80
               ORDER BY id DESC LIMIT 400"""
        ).fetchall():
            body_h = h if len(h) == 64 else chunk_content_hash(content)
            recent.append((body_h, content or "", axis or ""))

        hash_set = set(new_hashes)
        by_hash = {h: (c, a) for h, c, a in recent}

        for nh in new_hashes:
            if nh not in by_hash:
                row = conn.execute(
                    """SELECT content, COALESCE(axis_label,'') FROM quantum_vector_docs
                       WHERE embedding_hash=? LIMIT 1""",
                    (f"lpdf:{nh}",),
                ).fetchone()
                if row:
                    by_hash[nh] = (row[0] or "", row[1] or "")

            nc, na = by_hash.get(nh, ("", ""))
            if not nc:
                continue
            scored: List[Tuple[float, str, str]] = []
            for oh, oc, oa in recent:
                if oh == nh:
                    continue
                if not _embedding_phase_active(db_path, oh):
                    continue
                sim = _token_jaccard(nc, oc)
                pair_min = _adaptive_sim_threshold("auto", nc, oc)
                if sim >= pair_min:
                    scored.append((sim, oh, _shared_axes_label(na, oa)))
            scored.sort(key=lambda x: -x[0])
            for sim, oh, axes in scored[:topk]:
                _upsert_edge(conn, nh, oh, sim, axes)
                edges_added += 1

        for i, nh1 in enumerate(new_hashes):
            nc1, na1 = by_hash.get(nh1, ("", ""))
            if not nc1:
                continue
            inner: List[Tuple[float, str, str]] = []
            for nh2 in new_hashes[i + 1 :]:
                nc2, na2 = by_hash.get(nh2, ("", ""))
                if not nc2:
                    continue
                sim = _token_jaccard(nc1, nc2)
                pair_min = _adaptive_sim_threshold("auto", nc1, nc2)
                if sim >= pair_min:
                    inner.append((sim, nh2, _shared_axes_label(na1, na2)))
            inner.sort(key=lambda x: -x[0])
            for sim, nh2, axes in inner[:topk]:
                _upsert_edge(conn, nh1, nh2, sim, axes)
                edges_added += 1

        conn.commit()
    finally:
        conn.close()
    return edges_added


def expand_pdf_graph_bfs(
    db_path: str,
    seed_hashes: List[str],
    hops: Optional[int] = None,
    max_chunks: int = 12,
) -> List[str]:
    """1차 hit 청크 hash에서 BFS depth≤hops, 최대 max_chunks 본문 회수."""
    if not seed_hashes or not _pdf_graph_on():
        return []
    try:
        hops = int(hops if hops is not None else os.getenv("HWIDO_PDF_GRAPH_HOPS", "2") or 2)
    except (TypeError, ValueError):
        hops = 2
    hops = max(0, min(3, hops))
    ensure_pdf_graph_tables(db_path)
    seen: Set[str] = set()
    order: List[str] = []
    q: deque = deque((h, 0) for h in seed_hashes if h)
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        while q and len(order) < max_chunks:
            h, depth = q.popleft()
            if h in seen:
                continue
            seen.add(h)
            order.append(h)
            if depth >= hops:
                continue
            for row in conn.execute(
                """SELECT chunk_b, similarity FROM chunk_edges WHERE chunk_a=?
                   UNION SELECT chunk_a, similarity FROM chunk_edges WHERE chunk_b=?""",
                (h, h),
            ).fetchall():
                nb = row[0]
                if nb not in seen:
                    q.append((nb, depth + 1))
    finally:
        conn.close()

    out: List[str] = []
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        for h in order[:max_chunks]:
            row = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE embedding_hash=? LIMIT 1""",
                (f"lpdf:{h}",),
            ).fetchone()
            if row and row[0]:
                snippet = (row[0] or "").strip().replace("\n", " ")[:220]
                if len(snippet) >= 12:
                    out.append(snippet)
    finally:
        conn.close()
    return out


def pdf_ingest_refine_summary(
    input_chunks: int,
    unique_chunks: int,
    dup_removed: int,
    edges_created: int,
) -> str:
    return (
        f"[PDF 정제] 입력 {input_chunks}청크 → 고유 {unique_chunks}청크 "
        f"(중복 {dup_removed}개 제거, edge {edges_created}개 생성)"
    )


def accumulate_pdf_refine_stats(
    memory_mgr: Any,
    dup_removed: int,
    edges_created: int,
) -> Tuple[int, int]:
    """PDF 정제 누적 — system_kv pdf_dedup_total / pdf_edge_total. 반환 (cum_dup, cum_edge)."""
    if memory_mgr is None:
        return 0, 0
    try:
        cum_dup = int(memory_mgr.get_system_kv("pdf_dedup_total", "0") or 0) + int(dup_removed or 0)
        cum_edge = int(memory_mgr.get_system_kv("pdf_edge_total", "0") or 0) + int(edges_created or 0)
        memory_mgr.set_system_kv("pdf_dedup_total", str(cum_dup))
        memory_mgr.set_system_kv("pdf_edge_total", str(cum_edge))
        return cum_dup, cum_edge
    except Exception as e:
        logger.debug(f"[PdfRouter] refine stats: {e}")
        return 0, 0


def pdf_refine_cumulative_report_line(memory_mgr: Any) -> str:
    """!본성 등에 붙일 PDF 누적 한 줄."""
    if memory_mgr is None:
        return ""
    try:
        cum_dup = int(memory_mgr.get_system_kv("pdf_dedup_total", "0") or 0)
        cum_edge = int(memory_mgr.get_system_kv("pdf_edge_total", "0") or 0)
        viz_line = ""
        try:
            from hwido_pdf_graph_viz import pdf_viz_neural_network_line

            viz_line = pdf_viz_neural_network_line(memory_mgr)
        except Exception:
            pass
        if cum_dup <= 0 and cum_edge <= 0 and not viz_line:
            return ""
        parts = []
        if cum_dup > 0 or cum_edge > 0:
            parts.append(
                f"지금까지 PDF 중복 {cum_dup}개 정리, 추론 연결 {cum_edge}개 형성했어요."
            )
        if viz_line:
            parts.append(viz_line)
        return " ".join(parts)
    except Exception:
        return ""


def migrate_chunk_hashes_created_ts(
    db_path: str,
    memory_mgr: Any = None,
) -> int:
    """
    chunk_hashes.created_ts 멱등 백필.
    system_kv pdf_chunk_hashes_ts_migrated=1 이후 스킵.
    """
    if not db_path:
        return 0
    ensure_pdf_graph_tables(db_path)
    conn = sqlite3.connect(db_path, timeout=15)
    updated = 0
    try:
        migrated = False
        if memory_mgr is not None:
            migrated = (memory_mgr.get_system_kv("pdf_chunk_hashes_ts_migrated", "") or "") == "1"
        if not migrated:
            try:
                row = conn.execute(
                    "SELECT v FROM system_kv WHERE k='pdf_chunk_hashes_ts_migrated' LIMIT 1"
                ).fetchone()
                migrated = row and str(row[0]) == "1"
            except Exception:
                pass
        if migrated:
            return 0
        rows = conn.execute(
            "SELECT hash FROM chunk_hashes WHERE created_ts IS NULL"
        ).fetchall()
        now = time.time()
        for (h,) in rows:
            ts = now - random.uniform(0, 7 * 86400)
            conn.execute(
                "UPDATE chunk_hashes SET created_ts=? WHERE hash=?",
                (ts, h),
            )
            updated += 1
        conn.commit()
        if memory_mgr is not None:
            memory_mgr.set_system_kv("pdf_chunk_hashes_ts_migrated", "1")
        else:
            conn.execute(
                "INSERT OR REPLACE INTO system_kv (k, v) VALUES (?, ?)",
                ("pdf_chunk_hashes_ts_migrated", "1"),
            )
            conn.commit()
        if updated:
            logger.info(f"[PdfRouter] chunk_hashes created_ts 백필: {updated}행")
    except Exception as e:
        logger.debug(f"[PdfRouter] created_ts migrate: {e}")
    finally:
        conn.close()
    return updated


def _migrate_chunk_edges_dedup(db_path: str) -> int:
    """
    chunk_edges (chunk_a, chunk_b) 를 lexicographic a<b 정규형으로 1회 정리.
    멱등: system_kv pdf_chunk_edges_migrated=1 이면 스킵.
    반환: 마이그레이션 전 행 수(참고용).
    """
    if not db_path:
        return 0
    ensure_pdf_graph_tables(db_path)
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        try:
            row = conn.execute(
                "SELECT v FROM system_kv WHERE k='pdf_chunk_edges_migrated' LIMIT 1"
            ).fetchone()
            if row and str(row[0]).strip() in ("1", "true", "yes"):
                return 0
        except Exception:
            pass
        before = int(conn.execute("SELECT COUNT(*) FROM chunk_edges").fetchone()[0] or 0)
        if before == 0:
            try:
                from datetime import datetime as _dt

                conn.execute(
                    "INSERT OR REPLACE INTO system_kv (k, v, ts) VALUES (?,?,?)",
                    (
                        "pdf_chunk_edges_migrated",
                        "1",
                        _dt.now().isoformat(timespec="seconds"),
                    ),
                )
                conn.commit()
            except Exception:
                pass
            return 0
        conn.execute(
            """CREATE TABLE IF NOT EXISTS chunk_edges_new (
                chunk_a TEXT NOT NULL,
                chunk_b TEXT NOT NULL,
                similarity REAL NOT NULL,
                shared_axes TEXT,
                PRIMARY KEY (chunk_a, chunk_b)
            )"""
        )
        conn.execute(
            """INSERT OR REPLACE INTO chunk_edges_new (chunk_a, chunk_b, similarity, shared_axes)
               SELECT
                 CASE WHEN chunk_a < chunk_b THEN chunk_a ELSE chunk_b END,
                 CASE WHEN chunk_a < chunk_b THEN chunk_b ELSE chunk_a END,
                 MAX(similarity),
                 MAX(shared_axes)
               FROM chunk_edges
               GROUP BY
                 CASE WHEN chunk_a < chunk_b THEN chunk_a ELSE chunk_b END,
                 CASE WHEN chunk_a < chunk_b THEN chunk_b ELSE chunk_a END"""
        )
        conn.execute("DROP TABLE chunk_edges")
        conn.execute("ALTER TABLE chunk_edges_new RENAME TO chunk_edges")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_chunk_edges_a ON chunk_edges(chunk_a)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_chunk_edges_b ON chunk_edges(chunk_b)"
        )
        try:
            from datetime import datetime as _dt

            conn.execute(
                "INSERT OR REPLACE INTO system_kv (k, v, ts) VALUES (?,?,?)",
                (
                    "pdf_chunk_edges_migrated",
                    "1",
                    _dt.now().isoformat(timespec="seconds"),
                ),
            )
        except Exception:
            pass
        conn.commit()
        after = int(conn.execute("SELECT COUNT(*) FROM chunk_edges").fetchone()[0] or 0)
        logger.info(
            f"[PdfRouter] chunk_edges 마이그레이션: {before}행 → {after}행 (정규형 a<b)"
        )
        return before
    except Exception as e:
        logger.debug(f"[PdfRouter] chunk_edges migrate: {e}")
        return 0
    finally:
        conn.close()


def backfill_chunk_edges(
    memory_mgr: Any,
    log_fn: Optional[Callable[[str], None]] = None,
    max_pdfs: int = 200,
) -> None:
    """부팅 1회: 최근 lpdf 청크를 adaptive threshold로 edge 재계산."""
    progress_key = "pdf_edges_backfill_progress_pct"
    if (memory_mgr.get_system_kv("pdf_chunk_edges_backfill_done", "") or "") == "1":
        return
    db_path = memory_mgr.db_path
    ensure_pdf_graph_tables(db_path)
    env = os.environ

    def _log(msg: str) -> None:
        if log_fn:
            try:
                log_fn(msg)
            except Exception:
                pass

    try:
        limit = max(2, int(max_pdfs))
        conn = sqlite3.connect(db_path, timeout=15)
        rows = conn.execute(
            """SELECT substr(embedding_hash, 6) AS h, content, COALESCE(axis_label,'') AS axis
               FROM quantum_vector_docs
               WHERE embedding_hash LIKE 'lpdf:%' AND length(content) > 80
               ORDER BY id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        conn.close()
    except Exception as e:
        memory_mgr.set_system_kv(progress_key, "-1")
        _log(f"[PDF 백필] 로드 실패: {e}")
        raise

    if len(rows) < 2:
        memory_mgr.set_system_kv("pdf_chunk_edges_backfill_done", "1")
        memory_mgr.set_system_kv(progress_key, "100")
        return

    chunks: List[Dict[str, str]] = []
    for h, content, axis in rows:
        body_h = h if len(h) == 64 else chunk_content_hash(content)
        chunks.append({"hash": body_h, "text": content or "", "axis": axis or ""})

    total = len(chunks)
    done = 0
    try:
        conn = sqlite3.connect(db_path, timeout=20)
        for i, a in enumerate(chunks):
            thr = adaptive_similarity_threshold(a["text"], env)
            na = a["axis"]
            for b in chunks[i + 1 :]:
                sim = _token_jaccard(a["text"], b["text"])
                if sim >= thr:
                    _upsert_edge(
                        conn,
                        a["hash"],
                        b["hash"],
                        sim,
                        _shared_axes_label(na, b["axis"]),
                    )
            done += 1
            if done % 20 == 0 or done == total:
                memory_mgr.set_system_kv(progress_key, str(int(done / total * 100)))
            if done % 10 == 0:
                conn.commit()
        conn.commit()
        conn.close()
        memory_mgr.set_system_kv("pdf_chunk_edges_backfill_done", "1")
        memory_mgr.set_system_kv(progress_key, "100")
        n = count_chunk_edges(db_path)
        _log(f"[PDF 백필] 완료 — chunk_edges {n}행 (max_pdfs={max_pdfs})")
    except MemoryError:
        half = max(10, max_pdfs // 2)
        memory_mgr.set_system_kv("pdf_chunk_edges_backfill_done", "0")
        _log(f"[PDF 백필] OOM — max_pdfs {max_pdfs}→{half}")
        backfill_chunk_edges(memory_mgr, log_fn, max_pdfs=half)
    except Exception as e:
        memory_mgr.set_system_kv(progress_key, "-1")
        _log(f"[PDF 백필] 오류: {e}")
        raise


def run_chunk_edges_korean_backfill(
    memory_mgr: Any,
    log_fn: Optional[Callable[[str], None]] = None,
    max_chunks: int = 200,
) -> None:
    """Legacy alias → backfill_chunk_edges."""
    try:
        max_pdfs = int(
            os.getenv("HWIDO_PDF_EDGES_BACKFILL_MAX", str(max_chunks)) or max_chunks
        )
    except (TypeError, ValueError):
        max_pdfs = max_chunks
    backfill_chunk_edges(memory_mgr, log_fn, max_pdfs=max_pdfs)


def count_chunk_edges(db_path: str) -> int:
    try:
        ensure_pdf_graph_tables(db_path)
        conn = sqlite3.connect(db_path, timeout=5)
        try:
            return int(conn.execute("SELECT COUNT(*) FROM chunk_edges").fetchone()[0] or 0)
        finally:
            conn.close()
    except Exception:
        return 0


def distinct_pdf_axes_in_context(context_axioms: str) -> List[str]:
    """RAG 블록·axis 라벨에서 서로 다른 PDF 축 개수 추정."""
    axes: Set[str] = set()
    for m in re.finditer(r"axis[=:]\s*([a-z0-9_]+)", context_axioms or "", re.I):
        axes.add(m.group(1).lower())
    for m in re.finditer(r"\[([a-z0-9_]+)\]", context_axioms or ""):
        tag = m.group(1).lower()
        if (
            tag in ROUTING_KEYWORDS
            or tag in PERSONA_AXIS_KEYWORDS
            or tag in V30_LIFESTYLE_AXIS_KEYWORDS
        ):
            axes.add(tag)
    if not axes and "local_pdf" in (context_axioms or "").lower():
        for line in (context_axioms or "").split("\n"):
            ax = classify_pdf_chunk(line)
            if ax != "general":
                axes.add(ax)
    return sorted(axes)


def enqueue_novelty_deep_learning_queue(
    memory_mgr: Any,
    embedding: Any,
    meta: Dict[str, Any],
    intrinsic_reward: float,
) -> bool:
    """v32 — novelty 트리거 시 심화 학습 큐 등록 (hwido_novelty_archive 위임)."""
    try:
        from hwido_novelty_archive import enqueue_deep_learning

        return enqueue_deep_learning(memory_mgr, embedding, meta, intrinsic_reward)
    except Exception as e:
        logger.debug(f"[PdfRouter] novelty enqueue: {e}")
        return False


def novelty_learning_queue_length(memory_mgr: Any) -> int:
    try:
        from hwido_novelty_archive import novelty_queue_length

        return novelty_queue_length(memory_mgr)
    except Exception:
        return 0
