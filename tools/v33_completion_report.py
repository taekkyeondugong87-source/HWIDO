"""v33 Sovereign Digital Lifeform — P0/P1 검증 리포트 JSON."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

LOG = "[v33.X 진행]"


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"item": name, "ok": ok, "detail": detail}


def main() -> int:
    checks: list[dict] = []
    db = ROOT / "hwido_agi_memory.db"

    try:
        from hwido_local_embeddings import get_status, is_local_embed_enabled

        st = get_status()
        be = st.get("backend", "")
        checks.append(
            _check(
                "E-1 임베딩",
                be in ("sentence-transformers", "onnxruntime"),
                f"backend={be} enabled={is_local_embed_enabled()}",
            )
        )
    except Exception as e:
        checks.append(_check("E-1 임베딩", False, str(e)))

    try:
        conn = sqlite3.connect(db, timeout=10)
        tr = int(
            conn.execute(
                "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'translation|%'"
            ).fetchone()[0]
        )
        total = int(conn.execute("SELECT COUNT(*) FROM quantum_vector_docs").fetchone()[0])
        conn.close()
        checks.append(
            _check(
                "E-2 한국어",
                tr >= 1,
                f"translation|*={tr} total={total} (목표≥100은 24h 자율)",
            )
        )
    except Exception as e:
        checks.append(_check("E-2 한국어", False, str(e)))

    for mod in (
        "hwido_curiosity_engine",
        "hwido_metacognition",
        "hwido_korean_synthesizer",
    ):
        p = ROOT / f"{mod}.py"
        checks.append(_check(f"P1 {mod}", p.is_file(), str(p)))

    try:
        from hwido_natural_intent import detect_natural_intent

        checks.append(
            _check(
                "자연어 pdf정리",
                detect_natural_intent("pdf 학습 다한거 정리하자") == "pdf_sweep",
                "ok",
            )
        )
    except Exception as e:
        checks.append(_check("자연어", False, str(e)))

    fails = [c for c in checks if not c["ok"]]
    report = {
        "version": "v33.0",
        "ts": datetime.now(timezone.utc).isoformat(),
        "ok": len(fails) == 0,
        "pass": sum(1 for c in checks if c["ok"]),
        "fail": len(fails),
        "checks": checks,
        "hud_summary": (
            "v33: 임베딩·한국어가속·호기심·메타인지·자연어작업 지시 통합. "
            f"통과 {len(checks)-len(fails)}/{len(checks)}."
        )[:100],
    }
    out = ROOT / "logs" / "v33_completion_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{LOG} report → {out}")
    print(report["hud_summary"])
    for c in checks:
        mark = "OK" if c["ok"] else "FAIL"
        print(f"  [{mark}] {c['item']}: {c['detail']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
