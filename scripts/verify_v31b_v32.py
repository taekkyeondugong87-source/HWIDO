"""v31.0-B + v32.0 integration verification (14 steps, non-interactive)."""
from __future__ import annotations

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

os.environ.setdefault("HWIDO_PC_AUTOMATION", "1")
os.environ.setdefault("HWIDO_PC_AUTOMATION_DRY_RUN", "1")
os.environ.setdefault("HWIDO_HYPOTHETICAL_FILTER", "1")
os.environ.setdefault("HWIDO_NOVELTY_ARCHIVE", "1")

RESULTS: list[tuple[int, str, bool, str]] = []


def _safe(s: str) -> str:
    return (s or "").encode("ascii", "replace").decode("ascii")


def step(n: int, name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((n, name, ok, detail))
    tag = "OK" if ok else "FAIL"
    print(f"[{tag}] {n:02d} {name}" + (f" - {_safe(detail)}" if detail else ""))


def main() -> int:
    t0 = time.time()
    # 1
    try:
        import hwido_pc_automation
        import hwido_novelty_archive

        step(1, "import modules", True)
    except Exception as e:
        step(1, "import modules", False, str(e))
        return 1

    # 2
    n_pat = len(hwido_pc_automation.PC_AUTOMATION_PATTERNS)
    step(2, "50 automation patterns", n_pat == 50, f"count={n_pat}")

    # 3
    hyp = hwido_pc_automation.is_hypothetical("만약 카카오톡 실행할 수 있다면?")
    step(3, "hypothetical filter", hyp is True)

    # 4
    d4 = hwido_pc_automation.detect_pc_automation("한셀 열어줘")
    step(4, "hancom detect", d4 is not None and d4.get("action") == "hancom_launch")

    # 5
    d5 = hwido_pc_automation.detect_pc_automation("혹시 한쇼 실행 가능해?")
    step(
        5,
        "hypothetical blocks automation",
        d5 is None or d5.get("action") == "no_action",
        str(d5),
    )

    # 6
    r6 = hwido_pc_automation.execute_pc_automation(
        hwido_pc_automation.detect_pc_automation("스크린샷 찍어줘") or {},
        dry_run=True,
    )
    step(6, "screenshot dry", r6.get("status") in ("dry", "ok", "denied"))

    # 7
    rep = hwido_pc_automation.get_automation_report()
    step(7, "!automation report", "50" in rep and "카테고리" in rep)

    # 8
    lock_pat = next(
        p for p in hwido_pc_automation.PC_AUTOMATION_PATTERNS if p.get("handler") == "_lock_screen"
    )
    r8 = hwido_pc_automation.execute_pc_automation(lock_pat, dry_run=False)
    step(8, "high risk TOTP deny", r8.get("status") == "denied", r8.get("msg", "")[:60])

    # 9-10 novelty
    import tempfile

    db = os.path.join(tempfile.gettempdir(), "hwido_verify_novelty.db")
    if os.path.isfile(db):
        os.remove(db)
    arch = hwido_novelty_archive.NoveltyArchive(db)
    v = hwido_novelty_archive.embed_user_text("양자장 이론의 비국소성 분석")
    nov1, ir1 = arch.add(v, {"text": "양자장 이론의 비국소성 분석"}) if v is not None else (0, 0)
    step(9, "novelty first add", v is not None, f"novelty={nov1:.3f}")

    rep10 = hwido_novelty_archive.build_curiosity_report(
        type("M", (), {"db_path": db, "get_system_kv": lambda s, d="": d, "set_system_kv": lambda *a: None})()
    )
    step(10, "curiosity report", "Top 10" in rep10)

    # 11 autonomous hook exists
    step(11, "autonomous novelty pop", callable(hwido_novelty_archive.pop_novelty_learning_batch))

    # 12 phi 14 modules
    import math
    from hwido_global_workspace import MODULE_KEYS, _LOG2_14, GlobalWorkspaceBus

    from hwido_global_workspace import STAGE_NAMES

    step(12, "novelty in MODULE_KEYS", "novelty_archive" in MODULE_KEYS)
    bus = GlobalWorkspaceBus()
    scores = {n: 0.75 for n in STAGE_NAMES}
    phi = bus.compute_phi(scores, set(MODULE_KEYS))
    step(12, "phi 14-module scale", phi > 0.5, f"phi={phi:.3f} log2(14)={_LOG2_14:.3f}")

    # 13 repeat decay (fresh archive, same embedding)
    if v is not None:
        db2 = db + ".decay"
        if os.path.isfile(db2):
            os.remove(db2)
        arch2 = hwido_novelty_archive.NoveltyArchive(db2)
        scores13 = [arch2.novelty_score(v)]
        arch2.add(v, {"text": "repeat"})
        for _ in range(9):
            scores13.append(arch2.novelty_score(v))
            arch2.add(v, {"text": "repeat"})
        decay = scores13[0] > scores13[-1] + 0.05
        step(13, "novelty decay on repeat", decay, f"{scores13[0]:.3f}->{scores13[-1]:.3f}")
    else:
        step(13, "novelty decay on repeat", False, "no numpy/embed")

    # 14 intrinsic reward range
    if v is not None:
        irs = [arch.intrinsic_reward(v) for _ in range(5)]
        avg = sum(irs) / len(irs)
        step(14, "intrinsic_reward band", 0.0 <= avg <= 1.0, f"avg={avg:.3f}")
    else:
        step(14, "intrinsic_reward band", False, "skip")

    ok_n = sum(1 for _, _, ok, _ in RESULTS if ok)
    fail_n = len(RESULTS) - ok_n
    elapsed = (time.time() - t0) / 60.0
    print(f"\nSUMMARY OK={ok_n} FAIL={fail_n} elapsed={elapsed:.2f} min")
    return 0 if fail_n == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
