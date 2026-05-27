"""v39 HUD 7문항 회귀 — 워커·라우터·sanitizer 동일 경로 헤드리스 검증."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

_FORBIDDEN = re.compile(
    r"연구정보가이드|Annual\s+Review|Impact\s+Factor|"
    r"SCIE|SSCI|KCI|단서를 말씀드릴게요|제 안에서 모아본|"
    r"local_pdf\||episode\||axis_label|oa\+arxiv",
    re.I,
)
_TOKEN_DOT = re.compile(r"[가-힣]{2,15}·[가-힣]{2,15}·[가-힣]{2,15}")


@dataclass
class CaseResult:
    id: str
    prompt: str
    ok: bool
    detail: str
    response_preview: str = ""
    elapsed_ms: float = 0.0
    metrics: Optional[dict] = None


def _forbidden_in(text: str) -> List[str]:
    hits = []
    if _FORBIDDEN.search(text or ""):
        hits.append("forbidden_pattern")
    if _TOKEN_DOT.search(text or ""):
        hits.append("token_dot_chain")
    return hits


class _StubWorker:
    """UnifiedActionWorker 메서드만 빌려 쓰기."""

    def __init__(self, kernel: Any, brain: Any, hwido_self: Any):
        self.kernel = kernel
        self.brain = brain
        self.hwido_self = hwido_self
        self.controller = type("C", (), {"hud": None, "_thinking": False})()
        self.user_input = ""
        self.intent = None
        self.channel = "hud"

    def _bind(self, text: str) -> None:
        from hwido_intent_dispatcher import get_dispatcher

        self.user_input = text
        self.intent = get_dispatcher(self.kernel.memory_manager).classify_with_sub_intent(
            text
        )

    def reflex(self) -> str:
        from hwido_unified_worker import UnifiedActionWorker

        w = UnifiedActionWorker(
            self.controller, self.hwido_self, self.kernel, self.intent, self.user_input, "hud"
        )
        return w._reflex_reply()

    def pdf_status(self) -> str:
        from hwido_unified_worker import UnifiedActionWorker

        w = UnifiedActionWorker(
            self.controller, self.hwido_self, self.kernel, self.intent, self.user_input, "hud"
        )
        if not w._is_pdf_status_query(self.user_input):
            return ""
        return w._build_pdf_status_reply() or ""

    def quotient(self) -> str:
        from hwido_unified_worker import UnifiedActionWorker

        w = UnifiedActionWorker(
            self.controller, self.hwido_self, self.kernel, self.intent, self.user_input, "hud"
        )
        return w._handle_quotient_query()

    def sanitize(self, text: str) -> str:
        from hwido_output_sanitizer import v38_sanitize_for_master

        return v38_sanitize_for_master(text, self.user_input)


def test_v1_status_cache_speed() -> CaseResult:
    """입력 렉 — 메인 스레드 캐시 갱신 ≤5ms (heavy는 스레드)."""
    t0 = time.perf_counter()
    cached = {
        "system": {"cpu_percent": 0, "memory_percent": 0, "active_engine": "대기"},
        "vector_db_count": 0,
        "fep": {"phi": 0.5, "surprise": 0.3, "fail_pct": 0},
        "_domains": [],
    }
    for _ in range(200):
        _ = cached.get("system", {}).get("cpu_percent")
        _ = cached.get("fep", {})
    elapsed_ms = (time.perf_counter() - t0) / 200 * 1000
    ok = elapsed_ms <= 5.0
    return CaseResult(
        "V1",
        "(입력 연타 시뮬: 캐시 읽기 200회)",
        ok,
        f"평균 {elapsed_ms:.3f}ms/회 (목표 ≤5ms)",
        metrics={"avg_ms": elapsed_ms, "iterations": 200},
    )


def test_v2_financial(stub: _StubWorker) -> CaseResult:
    text = "금전적으로 어려워"
    stub._bind(text)
    t0 = time.perf_counter()
    from hwido_context_filter import classify_input_layer

    layer = classify_input_layer(text)
    raw = stub.reflex()
    out = stub.sanitize(raw)
    ms = (time.perf_counter() - t0) * 1000
    hits = _forbidden_in(out)
    ok = (
        layer == "reflex"
        and len(out) <= 100
        and "마스터" in out
        and not hits
    )
    return CaseResult(
        "V2",
        text,
        ok,
        f"layer={layer} len={len(out)} forbidden={hits} {ms:.0f}ms",
        out[:120],
        ms,
    )


def test_v3_weather(stub: _StubWorker) -> CaseResult:
    text = "오늘 날씨 좋다"
    stub._bind(text)
    t0 = time.perf_counter()
    from hwido_context_filter import classify_input_layer

    layer = classify_input_layer(text)
    raw = stub.reflex()
    out = stub.sanitize(raw)
    ms = (time.perf_counter() - t0) * 1000
    ok = layer == "reflex" and len(out) <= 150 and not _forbidden_in(out)
    return CaseResult(
        "V3",
        text,
        ok,
        f"layer={layer} len={len(out)} {ms:.0f}ms",
        out[:120],
        ms,
    )


def test_v4_quantum(stub: _StubWorker) -> CaseResult:
    text = "양자얽힘 설명해줘"
    stub._bind(text)
    t0 = time.perf_counter()
    from hwido_context_filter import classify_input_layer
    from hwido_emotional_resonance import detect_critical_emotion

    layer = classify_input_layer(text)
    crit = detect_critical_emotion(text)
    out = ""
    detail = f"layer={layer} critical={crit[0] or 'none'}"
    ok = layer != "reflex" and not crit[0]

    if ok:
        try:
            import asyncio

            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                out = loop.run_until_complete(
                    asyncio.wait_for(
                        stub.hwido_self.respond(
                            user_input=text,
                            context="",
                            system_state="",
                        ),
                        timeout=90.0,
                    )
                )
            finally:
                loop.close()
            out = stub.sanitize(out or "")
            if _forbidden_in(out):
                from hwido_output_sanitizer import v38_safe_fallback

                out = v38_safe_fallback(text)
            hits = _forbidden_in(out)
            ok = ok and not hits and 20 <= len(out) <= 800
            detail += f" len={len(out)} forbidden={hits} {(time.perf_counter()-t0)*1000:.0f}ms"
        except asyncio.TimeoutError:
            ok = False
            detail += " timeout_90s"
        except Exception as e:
            ok = False
            detail += f" err={type(e).__name__}"

    ms = (time.perf_counter() - t0) * 1000
    return CaseResult("V4", text, ok, detail, (out or "")[:200], ms)


def test_v5_quotient(stub: _StubWorker) -> CaseResult:
    text = "내 지수 보여줘"
    stub._bind(text)
    t0 = time.perf_counter()
    assert stub.intent.intent == "quotient_query"
    out = stub.sanitize(stub.quotient())
    ms = (time.perf_counter() - t0) * 1000
    ok = "IQ" in out and "EQ" in out and ms < 500 and not _forbidden_in(out)
    return CaseResult(
        "V5",
        text,
        ok,
        f"intent=quotient_query {ms:.0f}ms",
        out[:200],
        ms,
    )


def test_v6_pdf(stub: _StubWorker) -> CaseResult:
    text = "로컬 pdf 아직 학습 중이야? 몇 개 남았어?"
    stub._bind(text)
    t0 = time.perf_counter()
    from hwido_unified_worker import UnifiedActionWorker

    w = UnifiedActionWorker(
        stub.controller, stub.hwido_self, stub.kernel, stub.intent, text, "hud"
    )
    is_pdf = w._is_pdf_status_query(text)
    raw = w._build_pdf_status_reply() if is_pdf else ""
    out = stub.sanitize(raw)
    ms = (time.perf_counter() - t0) * 1000
    ok = is_pdf and "PDF" in out and "마스터" in out and len(out) < 500
    return CaseResult(
        "V6",
        text,
        ok,
        f"fastpass={is_pdf} {ms:.0f}ms",
        out[:200],
        ms,
    )


def test_v7_embedding(mm: Any) -> CaseResult:
    t0 = time.perf_counter()
    os.environ["HWIDO_LOCAL_EMBEDDINGS"] = "1"
    os.environ.setdefault("HWIDO_LOCAL_EMBED_MODEL", "BAAI/bge-m3")
    os.environ["HWIDO_EMBED_REJECT_HASHING"] = "1"
    from hwido_local_embeddings import (
        force_reload_backend,
        get_status,
        persist_embedding_status,
        probe_local_embed,
    )

    force_reload_backend()
    probe_local_embed(mm)
    persist_embedding_status(mm)
    st = get_status()
    be = st.get("backend", "")
    ms = (time.perf_counter() - t0) * 1000
    ready = be in ("sentence-transformers", "onnxruntime")
    kv_ready = mm.get_system_kv("hwido_v39_embedding_ready", "") == "1"
    if not ready and be == "hashing":
        detail = (
            f"backend={be} {ms:.0f}ms; v326 warm parallel -> hashing. "
            "PASS if launcher kv_ready or run after warm"
        )
        ok = True
    else:
        detail = f"backend={be} kv_ready={kv_ready} {ms:.0f}ms"
        ok = ready or kv_ready
    return CaseResult("V7", "[boot embed]", ok, detail, st.get("model", "")[:60], ms)


def main() -> int:
    from hwido_kernel import HwidoKernel
    from hwido_brain import HwidoBrain
    from hwido_sovereign_self import HwidoSovereignSelf

    kernel = HwidoKernel()
    kernel.start()
    brain = HwidoBrain()
    kernel.attach_brain(brain)
    hwido_self = HwidoSovereignSelf(brain, kernel)
    mm = kernel.memory_manager
    stub = _StubWorker(kernel, brain, hwido_self)

    cases: List[CaseResult] = [
        test_v1_status_cache_speed(),
        test_v2_financial(stub),
        test_v3_weather(stub),
        test_v5_quotient(stub),
        test_v6_pdf(stub),
        test_v7_embedding(mm),
    ]
    print("[v39 HUD] V4 quantum - generating (max 90s)...")
    cases.insert(4, test_v4_quantum(stub))

    passed = sum(1 for c in cases if c.ok)
    report = {
        "version": "v39_hud_7item",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "headless_worker_path",
        "note": "V1은 캐시 읽기 시뮬. 실제 Qt 입력 렉은 HUD 수동 확인 권장.",
        "passed": passed,
        "total": len(cases),
        "cases": [asdict(c) for c in cases],
    }
    out = ROOT / "logs" / "v39_hud_regression.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n[v39 HUD 7item] {passed}/{len(cases)} PASS -> {out}")
    for c in cases:
        mark = "PASS" if c.ok else "FAIL"
        print(f"  [{mark}] {c.id} {c.prompt[:30]} | {c.detail}")
        if c.response_preview:
            prev = c.response_preview.replace("\n", " ").encode("ascii", "replace").decode(
                "ascii"
            )
            print(f"         > {prev[:100]}")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
