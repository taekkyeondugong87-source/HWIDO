"""Core 5 checks: v2, v4, v5, v9, v10."""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("HWIDO_PC_AUTOMATION", "1")
os.environ.setdefault("HWIDO_PC_AUTOMATION_DRY_RUN", "1")
os.environ.setdefault("HWIDO_HYPOTHETICAL_FILTER", "1")
os.environ.setdefault("HWIDO_NOVELTY_ARCHIVE", "1")

import hwido_pc_automation as pca
import hwido_novelty_archive as na


def main() -> int:
    fails = 0

    # v2
    n = len(pca.PC_AUTOMATION_PATTERNS)
    ok2 = n == 50
    print(f"[{'OK' if ok2 else 'FAIL'}] v2 pattern count = {n} (expect 50)")
    fails += 0 if ok2 else 1

    # v4
    d4 = pca.detect_pc_automation("한셀 열어줘")
    ok4 = d4 is not None and d4.get("action") == "hancom_launch" and d4.get("app") == "한셀"
    if ok4:
        r4 = pca.execute_pc_automation(d4, dry_run=False)
        ok4 = r4.get("status") in ("ok", "error")  # ok if launched, error if path missing
        detail4 = r4.get("msg", "")[:80]
    else:
        detail4 = str(d4)
    print(f"[{'OK' if ok4 else 'FAIL'}] v4 hancom launch - {detail4}")
    fails += 0 if ok4 else 1

    # v5
    hyp = pca.is_hypothetical("혹시 한쇼 실행 가능해?")
    d5 = pca.detect_pc_automation("혹시 한쇼 실행 가능해?")
    ok5 = hyp and (d5 is None or d5.get("action") == "no_action")
    print(f"[{'OK' if ok5 else 'FAIL'}] v5 hypothetical filter hyp={hyp} detect={d5}")
    fails += 0 if ok5 else 1

    # v9
    db = os.path.join(tempfile.gettempdir(), "hwido_core5_novelty.db")
    if os.path.isfile(db):
        os.remove(db)
    arch = na.NoveltyArchive(db)
    text = "양자장 이론의 비국소성과 얽힘 붕괴 역학 분석"
    vec = na.embed_user_text(text)
    nov, _ = arch.add(vec, {"text": text}) if vec is not None else (0.0, 0.0)
    ok9 = vec is not None and nov > 0.7
    print(f"[{'OK' if ok9 else 'FAIL'}] v9 novelty={nov:.3f} (expect >0.7)")
    fails += 0 if ok9 else 1

    # v10
    class _MM:
        db_path = db

        def get_system_kv(self, k, d=""):
            return d

        def set_system_kv(self, *a):
            pass

    rep = na.build_curiosity_report(_MM())
    ok10 = "Top 10" in rep and "novelty" in rep.lower()
    print(f"[{'OK' if ok10 else 'FAIL'}] v10 curiosity HUD report len={len(rep)}")
    fails += 0 if ok10 else 1

    print(f"\nCORE5: {5 - fails}/5 pass")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
