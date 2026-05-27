"""v32.7/v32.8 — quantum_vector_docs 임베딩 캐시 웜업.

스팸 차단: 동일 패턴 오류는 첫 1회만 출력, 이후 카운트.
백엔드 인식: hashing 폴백 감지 시 웜업 스킵 + 처방 안내.
"""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")


_ERR_FINGERPRINT = re.compile(r"\[WinError\s*\d+\]|\b[A-Za-z]+Error\b|c10\.dll", re.I)


def _fingerprint(err: str) -> str:
    s = str(err or "")[:300]
    m = _ERR_FINGERPRINT.search(s)
    if m:
        return m.group(0)
    return s[:80]


def warm_up(memory_manager=None, log_every_pct: int = 5, *, full: bool = True) -> dict:
    """전량 웜업(CLI·수동). 런타임 자동은 hwido_embedding_scheduler 사용."""
    if not full:
        from hwido_embedding_scheduler import run_warm_batch

        return run_warm_batch(memory_manager)
    from hwido_kernel import MemoryManager
    from hwido_local_embeddings import (
        embed_text,
        get_status,
        is_local_embed_enabled,
        probe_local_embed,
    )

    mm = memory_manager or MemoryManager()
    if not is_local_embed_enabled():
        print("[Warm-up] HWIDO_LOCAL_EMBEDDINGS=0 — 스킵")
        return {"skipped": True, "total": 0, "ok": 0, "backend": "off"}

    probe_local_embed(mm)
    from hwido_local_embeddings import persist_embedding_status

    persist_embedding_status(mm)
    status = get_status()
    backend = status.get("backend") or "(none)"
    print(f"[Warm-up] 백엔드: {backend} (model={status.get('model')})")

    if backend == "hashing":
        print(
            "[Warm-up] hashing 폴백 백엔드 감지 — 무거운 웜업 의미 없어 스킵.\n"
            "  처방: py tools\\v328_runtime_doctor.py 실행 후 권고를 따르세요."
        )
        return {"skipped": True, "total": 0, "ok": 0, "backend": backend}

    if not backend or backend == "(none)":
        print(
            "[Warm-up] 백엔드 초기화 실패 — 스킵.\n"
            f"  init_error: {status.get('init_error', '')[:200]}\n"
            "  처방: py tools\\v328_runtime_doctor.py"
        )
        return {"skipped": True, "total": 0, "ok": 0, "backend": "fail"}

    conn = sqlite3.connect(mm.db_path, timeout=15)
    rows = conn.execute(
        "SELECT id, content FROM quantum_vector_docs ORDER BY id"
    ).fetchall()
    conn.close()
    total = len(rows)
    print(f"[Warm-up] 적재 대상: {total}개")
    if total == 0:
        return {"skipped": False, "total": 0, "ok": 0, "backend": backend}

    step = max(1, total * max(1, log_every_pct) // 100)
    ok = 0
    fail = 0
    err_counts: dict = {}
    first_err_str = ""

    for i, (doc_id, content) in enumerate(rows):
        try:
            vec = embed_text((content or "")[:500])
            if vec and any(v != 0.0 for v in vec[:8]):
                ok += 1
            else:
                fail += 1
                err_counts["(empty)"] = err_counts.get("(empty)", 0) + 1
        except Exception as e:
            fail += 1
            fp = _fingerprint(str(e))
            err_counts[fp] = err_counts.get(fp, 0) + 1
            if not first_err_str:
                first_err_str = str(e)[:200]
                print(f"  [경고] 첫 실패 doc#{doc_id}: {first_err_str}")
        if i > 0 and i % step == 0:
            pct = int(100 * i / total)
            print(f"  진행: {i}/{total} ({pct}%)  ok={ok} fail={fail}")

    print(
        f"[Warm-up] 완료 — 성공 {ok}/{total} 실패 {fail} (백엔드: {backend})"
    )
    if err_counts:
        print("[Warm-up] 오류 집계 (단일화):")
        for k, v in sorted(err_counts.items(), key=lambda x: -x[1])[:5]:
            print(f"  · {k} × {v}회")
        print(
            "[Warm-up] 처방: py tools\\v328_runtime_doctor.py 실행 → "
            "logs\\v328_runtime.json 의 recommendation 따르세요."
        )
    return {
        "skipped": False,
        "total": total,
        "ok": ok,
        "fail": fail,
        "backend": backend,
        "err_top": dict(sorted(err_counts.items(), key=lambda x: -x[1])[:3]),
    }


def main() -> int:
    warm_up()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
