"""v32.14 적용 상태 자동 판정."""
from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

checks: list[dict] = []


def _ok(name: str, detail: str) -> None:
    checks.append({"item": name, "ok": True, "detail": detail})


def _fail(name: str, detail: str) -> None:
    checks.append({"item": name, "ok": False, "detail": detail})


def main() -> int:
    for mod in (
        "hwido_translation_engine",
        "hwido_korean_corpus_downloader",
        "hwido_reasoning_core",
        "hwido_response_policy",
    ):
        p = ROOT / f"{mod}.py"
        if p.is_file():
            _ok(f"모듈 {mod}", str(p))
        else:
            _fail(f"모듈 {mod}", "파일 없음")

    main_py = (ROOT / "hwido_main.py").read_text(encoding="utf-8")
    for needle in (
        "!한국어자료",
        "_schedule_translation_batch",
        "HWIDO_TRANSLATION_ENGINE",
    ):
        if needle in main_py:
            _ok(f"main 연동 {needle}", "포함")
        else:
            _fail(f"main 연동 {needle}", "누락")

    if "cycle % 3" not in main_py or "every cycle" in main_py.lower():
        _ok("자율 번역 주기", "매 주기(3주기 제한 제거됨)")
    elif "_translation_auto_enabled" in main_py:
        _ok("자율 번역 주기", "_translation_auto_enabled 사용")
    else:
        _fail("자율 번역 주기", "3주기 제한만 남음")

    brain_py = (ROOT / "hwido_brain.py").read_text(encoding="utf-8")
    if "korean_response_system_hint" in brain_py:
        _ok("한국어 우선 힌트", "generate_synthesis 주입")
    else:
        _fail("한국어 우선 힌트", "미연동")

    te = (ROOT / "hwido_translation_engine.py").read_text(encoding="utf-8")
    if "oa+arxiv%" in te and "local_pdf|%" in te and "_SKIP_SOURCE_SQL" in te:
        _ok("전체 학습 번역 범위", "PDF·OA·RSS·기타 VDB")
    else:
        _fail("전체 학습 번역 범위", "local_pdf만 또는 미확장")

    if "CASE WHEN source LIKE 'translation|%' THEN 0" in brain_py:
        _ok("RAG 한국어 우선", "brain translation|* ORDER 0")
    else:
        _fail("RAG 한국어 우선", "brain ORDER BY 미반영")

    for key, default in (
        ("HWIDO_TRANSLATION_ENGINE", "1"),
        ("HWIDO_TRANSLATION_AUTO", "1"),
        ("HWIDO_RESPONSE_KOREAN_FIRST", "1"),
        ("HWIDO_LEARNING_LOCALIZE_KOREAN", "1"),
        ("HWIDO_REASONING_CORE", "1"),
    ):
        val = os.getenv(key, "")
        if val == "" and default == "1":
            _ok(f".env {key}", f"미설정→코드 기본 {default}")
        elif val in ("1", "true", "yes", "on") or (val == "" and default == "1"):
            _ok(f".env {key}", val or f"(default {default})")
        else:
            _fail(f".env {key}", val or "OFF")

    from hwido_translation_engine import (
        TranslationEngine,
        _translation_auto_enabled,
        _translation_enabled,
    )
    from hwido_response_policy import (
        korean_first_enabled,
        learning_localize_to_korean_enabled,
        master_wants_source_text,
    )

    if _translation_enabled() and _translation_auto_enabled():
        _ok("번역 엔진·자동", "ON")
    else:
        _fail("번역 엔진·자동", "OFF")

    if korean_first_enabled() and learning_localize_to_korean_enabled():
        _ok("다언어학습+한국어화", "수집=전언어, 회수=translation|* 우선")
    elif korean_first_enabled() and not master_wants_source_text("안녕"):
        _ok("한국어 우선", "일반 질문=한국어만")
    if master_wants_source_text("원문 보여줘"):
        _ok("원문 요청 감지", "명시 요청 시 원문 허용")

    from hwido_kernel import DB_PATH, MemoryManager

    mm = MemoryManager()
    eng = TranslationEngine(mm)
    pending = len(eng.find_pending_english_chunks(3))
    conn = sqlite3.connect(DB_PATH)
    tr = conn.execute(
        "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'translation|%'"
    ).fetchone()[0]
    conn.close()
    _ok("DB", f"번역대기~{pending}건, translation|* {tr}건")

    from hwido_response_policy import korean_response_system_hint

    h = korean_response_system_hint("사람과 소통")
    if "한국인" in h and ("모든 언어" in h or "100% 한국어" in h):
        _ok("system 힌트", h[:80])

    fails = [c for c in checks if not c["ok"]]
    report = {
        "ok": len(fails) == 0,
        "pass": sum(1 for c in checks if c["ok"]),
        "fail": len(fails),
        "checks": checks,
    }
    out = ROOT / "logs" / "verify_v3214_apply.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== v32.14 적용 판정 ===")
    for c in checks:
        mark = "OK" if c["ok"] else "FAIL"
        print(f"  [{mark}] {c['item']}: {c['detail']}")
    print(f"\n합격 {report['pass']}/{len(checks)} — {out}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
