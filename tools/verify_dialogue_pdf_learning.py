"""대화 학습·PDF 코퍼스 상태 검증."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    checks = []

    try:
        from hwido_dialogue_learning import (
            build_dialogue_context_block,
            dialogue_learning_enabled,
            recall_dialogue_for_query,
        )
        from hwido_kernel import MemoryManager

        mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
        checks.append({"name": "대화학습 활성", "ok": dialogue_learning_enabled()})
        turns = recall_dialogue_for_query(mm, "임베딩", limit=2)
        checks.append({
            "name": "대화 회수",
            "ok": isinstance(turns, list),
            "count": len(turns),
        })
        blk = build_dialogue_context_block(mm, "아까 말한 PDF")
        checks.append({
            "name": "대화 컨텍스트 블록",
            "ok": blk == "" or "마스터" in blk or "대화" in blk,
        })
    except Exception as e:
        checks.append({"name": "dialogue_learning", "ok": False, "detail": str(e)})

    try:
        from hwido_local_pdf_corpus import describe_pdf_corpus_state, format_pdf_status_line
        from hwido_kernel import MemoryManager

        mm = MemoryManager(str(ROOT / "hwido_agi_memory.db"))
        st = describe_pdf_corpus_state(mm)
        line = format_pdf_status_line(mm)
        checks.append({
            "name": "PDF 상태 일관",
            "ok": st["dir"] and "비어" not in line or st["db_pdf_chunks"] > 0,
            "active": st["active"],
            "db_chunks": st["db_pdf_chunks"],
            "line": line[:120],
        })
    except Exception as e:
        checks.append({"name": "pdf_state", "ok": False, "detail": str(e)})

    passed = sum(1 for c in checks if c.get("ok"))
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }
    out = ROOT / "logs" / "dialogue_pdf_learning_verify.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
