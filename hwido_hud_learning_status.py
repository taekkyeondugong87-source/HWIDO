"""HUD 상태창 — 6대 지수 추세·학습/임베딩 파이프라인 스냅샷."""
from __future__ import annotations

import sqlite3
import time
from typing import Any, Dict, List, Optional

Trend = str  # "up" | "down" | "flat"
MetricState = str  # "up" | "down" | "active" | "done" | "idle" | "warn"


def _kv_float(memory: Any, key: str, default: float = 0.0) -> float:
    try:
        return float(memory.get_system_kv(key, "") or default)
    except (TypeError, ValueError):
        return default


def _kv_int(memory: Any, key: str, default: int = 0) -> int:
    try:
        return int(memory.get_system_kv(key, "") or default)
    except (TypeError, ValueError):
        return default


def _trend_epsilon(prev: float) -> float:
    return max(0.05, abs(prev) * 0.0005)


def compute_quotient_hud_trends(
    memory: Any, current: Dict[str, float]
) -> Dict[str, Trend]:
    """이전 HUD 갱신 대비 상승·하락·유지 (쌓이는 지수 = up)."""
    trends: Dict[str, Trend] = {}
    if memory is None or not current:
        return trends
    for key in ("iq", "eq", "aq", "cq", "mq", "fq"):
        try:
            cur = float(current.get(key, 0) or 0)
        except (TypeError, ValueError):
            cur = 0.0
        prev_key = f"hwido_hud_q_prev_{key}"
        prev_raw = memory.get_system_kv(prev_key, "") or ""
        try:
            prev = float(prev_raw) if prev_raw else cur
        except (TypeError, ValueError):
            prev = cur
        eps = _trend_epsilon(prev)
        if prev_raw:
            if cur - prev > eps:
                trends[key] = "up"
            elif cur - prev < -eps:
                trends[key] = "down"
            else:
                trends[key] = "flat"
        else:
            trends[key] = "flat"
        try:
            memory.set_system_kv(prev_key, f"{cur:.4f}")
        except Exception:
            pass
    return trends


def _metric_state_from_delta(
    prev_pct: float, cur_pct: float, *, in_progress: bool
) -> MetricState:
    if in_progress and cur_pct < 99.5:
        if cur_pct - prev_pct > 0.3:
            return "up"
        return "active"
    if cur_pct >= 99.5:
        return "done"
    if cur_pct - prev_pct > 0.3:
        return "up"
    if cur_pct - prev_pct < -0.3:
        return "down"
    return "idle"


def _count_vdb_like(memory: Any, pattern: str) -> int:
    try:
        with sqlite3.connect(memory.db_path, timeout=8) as conn:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE ?",
                    (pattern,),
                ).fetchone()[0]
            )
    except Exception:
        return 0


def _remember_metric_int(memory: Any, metric_id: str, value: int) -> int:
    key = f"hwido_hud_metric_prev_{metric_id}"
    prev = _kv_int(memory, key, value)
    try:
        memory.set_system_kv(key, str(value))
    except Exception:
        pass
    return prev


def build_task_queue_metric(task_queue: Optional[List[Any]]) -> Dict[str, Any]:
    """멀티스텝 작업 큐 — 채팅 [QUEUE] 대신 상태창 셀."""
    steps = [s for s in (task_queue or []) if isinstance(s, dict)]
    if not steps:
        return {
            "id": "queue",
            "label": "작업",
            "value": "—",
            "state": "idle",
            "tooltip": "대기 중인 멀티스텝 작업 없음",
            "row": 0,
        }
    done = sum(1 for s in steps if (s.get("status") or "") == "done")
    total = len(steps)
    current = None
    for s in steps:
        if (s.get("status") or "") == "in_progress":
            current = s
            break
    if current is None:
        for s in steps:
            if (s.get("status") or "") != "done":
                current = s
                break
    if current:
        label = (current.get("label") or current.get("id") or "작업").strip()
        pct = float(current.get("progress_pct") or 0.0)
        pct_i = int(round(max(0.0, min(1.0, pct)) * 100))
        short = label[:10] + ("…" if len(label) > 10 else "")
        state: MetricState = "done" if pct_i >= 100 else "active"
        if pct_i >= 100:
            value = f"{done}/{total}"
        else:
            value = f"{pct_i}%"
        tip = f"작업 큐 {done}/{total} 완료 · 현재: {label} ({pct_i}%)"
    else:
        short = ""
        value = f"{done}/{total}"
        state = "done" if done >= total else "idle"
        tip = f"작업 큐 {done}/{total} 단계"
    return {
        "id": "queue",
        "label": "작업",
        "value": value,
        "state": state,
        "tooltip": tip + (f" · {short}" if short else ""),
        "row": 0,
    }


def _remember_metric_pct(memory: Any, metric_id: str, pct: float) -> float:
    key = f"hwido_hud_metric_prev_{metric_id}"
    prev = _kv_float(memory, key, pct)
    try:
        memory.set_system_kv(key, f"{pct:.2f}")
    except Exception:
        pass
    return prev


def build_learning_pipeline_metrics(
    memory: Any,
    *,
    task_queue: Optional[List[Any]] = None,
) -> List[Dict[str, Any]]:
    """학습·임베딩·작업 큐 전 지표 — HUD 상태창 2행."""
    if memory is None:
        return []

    metrics: List[Dict[str, Any]] = []
    now = time.time()

    metrics.append(build_task_queue_metric(task_queue))

    # PDF 인제스트
    try:
        from hwido_local_pdf_corpus import compute_corpus_ingest_progress

        frac, done, total = compute_corpus_ingest_progress(memory)
        pct = min(100.0, max(0.0, frac * 100.0))
        prev = _remember_metric_pct(memory, "pdf", pct)
        if total <= 0:
            state: MetricState = "idle"
            value = "—"
        else:
            in_prog = done < total or pct < 99.5
            state = _metric_state_from_delta(prev, pct, in_progress=in_prog)
            value = f"{int(pct)}%"
        tip = f"PDF 학습 {done}/{total}권 · 진행 {pct:.1f}%"
        metrics.append(
            {
                "id": "pdf",
                "label": "PDF",
                "value": value,
                "state": state,
                "tooltip": tip,
                "row": 0,
            }
        )
    except Exception:
        metrics.append(
            {
                "id": "pdf",
                "label": "PDF",
                "value": "—",
                "state": "idle",
                "tooltip": "PDF 진행률 조회 불가",
                "row": 0,
            }
        )

    # 임베딩 웜업 / 백엔드
    try:
        from hwido_local_embeddings import get_status

        st = get_status() or {}
        be = (st.get("backend") or "").strip() or "—"
        try:
            with sqlite3.connect(memory.db_path, timeout=8) as conn:
                total = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM quantum_vector_docs"
                    ).fetchone()[0]
                )
        except Exception:
            total = 0
        offset = _kv_int(memory, "hwido_embed_warm_offset", 0)
        pct = min(100.0, 100.0 * offset / max(1, total))
        prev = _remember_metric_pct(memory, "embed", pct)
        pulse_ts = _kv_float(memory, "hwido_embed_pulse_last_ts", 0)
        warm_ts = _kv_float(memory, "hwido_embed_warm_last_ts", 0)
        recent = (now - max(pulse_ts, warm_ts)) < 180.0
        if be in ("hashing", "(none)", ""):
            state = "warn"
            value = "hash" if be == "hashing" else "—"
        elif pct >= 99.5 and total > 0:
            state = "done"
            value = f"{int(pct)}%"
        elif recent or pct < 99.0:
            state = _metric_state_from_delta(prev, pct, in_progress=True)
            value = f"{int(pct)}%"
        else:
            state = "idle"
            value = be[:4].upper() if len(be) > 4 else be
        tip = (
            f"임베딩 {be} · VDB {total:,}행 · 웜업 ~{pct:.0f}% "
            f"(offset {offset:,})"
        )
        metrics.append(
            {
                "id": "embed",
                "label": "임베",
                "value": value,
                "state": state,
                "tooltip": tip,
                "row": 0,
            }
        )
    except Exception:
        metrics.append(
            {
                "id": "embed",
                "label": "임베",
                "value": "—",
                "state": "warn",
                "tooltip": "임베딩 상태 조회 불가",
                "row": 0,
            }
        )

    # 자율 학습 주기
    try:
        from hwido_system_load import defer_heavy_learning

        cycle = _kv_int(memory, "autonomous_cycle_total", 0)
        deferred = defer_heavy_learning(memory)
        prev_cycle = _kv_int(memory, "hwido_hud_metric_prev_auto_cycle", cycle)
        try:
            memory.set_system_kv("hwido_hud_metric_prev_auto_cycle", str(cycle))
        except Exception:
            pass
        if deferred:
            state = "warn"
            value = f"#{cycle}"
            tip = f"자율 학습 #{cycle} — UI 부하로 일시 양보 중"
        elif cycle > prev_cycle:
            state = "up"
            value = f"#{cycle}"
            tip = f"자율 학습 진행 중 · 누적 #{cycle}회 (+{cycle - prev_cycle})"
        elif cycle > 0:
            state = "active"
            value = f"#{cycle}"
            tip = f"자율 학습 가동 · 누적 #{cycle}회"
        else:
            state = "idle"
            value = "0"
            tip = "자율 학습 주기 대기"
        metrics.append(
            {
                "id": "auto",
                "label": "자율",
                "value": value,
                "state": state,
                "tooltip": tip,
                "row": 0,
            }
        )
    except Exception:
        pass

    # 한국어 번역·자기화
    try:
        tr = _count_vdb_like(memory, "translation|%")
        prev_tr = _remember_metric_int(memory, "trans_chunks", tr)
        if tr <= 0:
            state = "idle"
            value = "0"
        elif tr > prev_tr:
            state = "up"
            value = f"{tr // 1000}k" if tr >= 1000 else str(tr)
        else:
            state = "active" if tr > 0 else "idle"
            value = f"{tr // 1000}k" if tr >= 1000 else str(tr)
        tip = f"한국어 자기화 translation|* {tr:,}청크"
        if tr > prev_tr:
            tip += f" (+{tr - prev_tr})"
        metrics.append(
            {
                "id": "trans",
                "label": "번역",
                "value": value,
                "state": state,
                "tooltip": tip,
                "row": 0,
            }
        )
    except Exception:
        pass

    # 언어 스킬 코퍼스
    try:
        from hwido_language_skill_corpus import describe_language_skill_state

        st = describe_language_skill_state(memory)
        files = int(st.get("active_json", 0) or 0)
        chunks = int(st.get("db_chunks", 0) or 0)
        meta = int(st.get("ingest_meta_rows", 0) or 0)
        prev_chunks = _kv_int(memory, "hwido_hud_metric_prev_lang_chunks", chunks)
        try:
            memory.set_system_kv("hwido_hud_metric_prev_lang_chunks", str(chunks))
        except Exception:
            pass
        if files == 0 and chunks == 0:
            state = "idle"
            value = "—"
        elif chunks > prev_chunks:
            state = "up"
            value = f"{chunks // 1000}k" if chunks >= 1000 else str(chunks)
        elif meta < files and files > 0:
            state = "active"
            value = f"{meta}/{files}"
        else:
            state = "done" if files > 0 and meta >= files else "idle"
            value = f"{chunks // 1000}k" if chunks >= 1000 else str(chunks)
        tip = (
            f"언어스킬 JSON {files} · DB청크 {chunks:,} · 메타 {meta}/{files}"
        )
        metrics.append(
            {
                "id": "lang",
                "label": "언어",
                "value": value,
                "state": state,
                "tooltip": tip,
                "row": 1,
            }
        )
    except Exception:
        pass

    # 로컬 JSON 코퍼스 (pdf 폴더 내 json)
    try:
        js = _count_vdb_like(memory, "local_json|%")
        prev_js = _remember_metric_int(memory, "json_chunks", js)
        if js <= 0:
            state = "idle"
            value = "—"
        elif js > prev_js:
            state = "up"
            value = f"{js // 1000}k" if js >= 1000 else str(js)
        else:
            state = "idle"
            value = f"{js // 1000}k" if js >= 1000 else str(js)
        tip = f"JSON 코퍼스 local_json|* {js:,}청크"
        if js > prev_js:
            tip += f" (+{js - prev_js})"
        metrics.append(
            {
                "id": "json",
                "label": "JSON",
                "value": value,
                "state": state,
                "tooltip": tip,
                "row": 1,
            }
        )
    except Exception:
        pass

    # 추론 체화 패턴
    try:
        rn = _count_vdb_like(memory, "reasoning|%")
        rn += _count_vdb_like(memory, "reason_embodiment|%")
        prev_rn = _remember_metric_int(memory, "reason_chunks", rn)
        if rn <= 0:
            state = "idle"
            value = "—"
        elif rn > prev_rn:
            state = "up"
            value = f"{rn // 1000}k" if rn >= 1000 else str(rn)
        else:
            state = "active" if rn > 0 else "idle"
            value = f"{rn // 1000}k" if rn >= 1000 else str(rn)
        tip = f"추론·체화 패턴 {rn:,}청크"
        if rn > prev_rn:
            tip += f" (+{rn - prev_rn})"
        metrics.append(
            {
                "id": "reason",
                "label": "추론",
                "value": value,
                "state": state,
                "tooltip": tip,
                "row": 1,
            }
        )
    except Exception:
        pass

    # PDF 지식 그래프 엣지 백필
    try:
        done_edges = (memory.get_system_kv("pdf_chunk_edges_backfill_done", "") or "") == "1"
        raw_pct = (memory.get_system_kv("pdf_edges_backfill_progress_pct", "") or "").strip()
        try:
            epct = float(raw_pct) if raw_pct else (100.0 if done_edges else 0.0)
        except (TypeError, ValueError):
            epct = 100.0 if done_edges else 0.0
        prev_e = _remember_metric_pct(memory, "edges", epct)
        if done_edges or epct >= 99.5:
            state = "done"
            value = "100%"
        elif epct > 0:
            state = _metric_state_from_delta(prev_e, epct, in_progress=True)
            value = f"{int(epct)}%"
        else:
            state = "idle"
            value = "—"
        tip = f"PDF 청크 엣지 백필 {epct:.0f}%"
        metrics.append(
            {
                "id": "edges",
                "label": "엣지",
                "value": value,
                "state": state,
                "tooltip": tip,
                "row": 1,
            }
        )
    except Exception:
        pass

    # VDB 누적 (학습이 쌓이는지)
    try:
        with sqlite3.connect(memory.db_path, timeout=8) as conn:
            total = int(
                conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs"
                ).fetchone()[0]
            )
        prev = _kv_int(memory, "hwido_hud_metric_prev_vdb", total)
        try:
            memory.set_system_kv("hwido_hud_metric_prev_vdb", str(total))
        except Exception:
            pass
        if total > prev:
            state = "up"
        elif total == prev and total > 0:
            state = "idle"
        else:
            state = "idle"
        if total >= 1_000_000:
            value = f"{total // 1_000_000:.1f}M".replace(".0M", "M")
        elif total >= 1000:
            value = f"{total // 1000}k"
        else:
            value = str(total)
        delta = total - prev
        tip = f"벡터 DB {total:,}행" + (
            f" (+{delta:,} 증가)" if delta > 0 else ""
        )
        metrics.append(
            {
                "id": "vdb",
                "label": "VDB",
                "value": value,
                "state": state,
                "tooltip": tip,
                "row": 0,
            }
        )
    except Exception:
        pass

    return metrics


def enrich_quotient_payload(
    memory: Any, quotients: Dict[str, float]
) -> Dict[str, Any]:
    """HUD용 quotients + trends."""
    trends = compute_quotient_hud_trends(memory, quotients)
    return {"values": quotients, "trends": trends}
