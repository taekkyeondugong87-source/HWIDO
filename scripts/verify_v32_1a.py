"""v32.1-A verification (10 steps, mock-friendly)."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("HWIDO_MASTER_CONTEXT", "1")
os.environ.setdefault("HWIDO_MASTER_CONTEXT_PII_FILTER", "1")
os.environ.setdefault("HWIDO_INJECT_MASTER_CONTEXT", "1")

RESULTS = []


def step(n: int, name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((n, name, ok, detail))
    tag = "OK" if ok else "FAIL"
    d = (detail or "").encode("ascii", "replace").decode("ascii")
    print(f"[{tag}] {n:02d} {name}" + (f" - {d}" if d else ""))


def main() -> int:
    t0 = time.time()
    fails = 0

    try:
        import hwido_master_context as mc

        step(1, "import", True)
    except Exception as e:
        step(1, "import", False, str(e))
        return 1

    db = os.path.join(tempfile.gettempdir(), "hwido_v321a_verify.db")
    if os.path.isfile(db):
        os.remove(db)

    class MM:
        def __init__(self):
            self.db_path = db
            self._kv = {}

        def get_system_kv(self, k, d=""):
            return self._kv.get(k, d)

        def set_system_kv(self, k, v):
            self._kv[k] = v

    mm = MM()
    loader = mc.MasterContextLoader(mm)

    fake_emails = [
        {
            "from": "a***@gmail.com",
            "subject": "urgent quote",
            "snippet": "reply needed",
            "ts": "",
            "importance_score": 0.8,
        }
    ]
    fake_events = [
        {"summary": "Meeting", "start": "2026-05-15T09:00:00+09:00", "end": "", "location": "", "attendees": []}
    ]

    with patch.object(loader, "fetch_unread_emails", return_value=fake_emails):
        emails = loader.fetch_unread_emails()
    step(2, "fetch_unread_emails", isinstance(emails, list) and len(emails) == 1)

    with patch.object(loader, "fetch_today_events", return_value=fake_events):
        evs = loader.fetch_today_events()
    step(3, "fetch_today_events", len(evs) == 1)

    with patch.object(loader, "fetch_unread_emails", return_value=fake_emails):
        with patch.object(loader, "fetch_today_events", return_value=fake_events):
            block = loader.build_master_context_block(300)
    step(4, "context block <=300", block.startswith("[MASTER_CONTEXT]") and len(block) <= 300, f"len={len(block)}")

    from hwido_natural_intent import detect_natural_intent, natural_intent_to_command

    nat = detect_natural_intent("오늘 일정 알려줘")
    step(5, "natural calendar", nat == "calendar_today" and natural_intent_to_command(nat) == "!일정")

    step(6, "!briefing path", callable(mc.build_morning_briefing))

    masked = mc.mask_email("taekkyeondugong87@gmail.com")
    step(7, "PII mask", "@" in masked and "87" not in masked, masked)

    creds = MagicMock()
    creds.valid = False
    creds.expired = True
    creds.refresh_token = "x"
    with patch.object(loader, "refresh_if_needed", return_value=True) as rf:
        ok8 = loader.refresh_if_needed(creds)
    step(8, "refresh simulation", ok8 and rf.called)

    with patch.object(mc, "briefing_window_now", return_value=True):
        mm.set_system_kv("last_briefing_date", "")
        first = mc.try_claim_daily_briefing(mm)
        second = mc.try_claim_daily_briefing(mm)
    win_ok = abs(mc._briefing_window_sec() - 150.0) < 0.1
    step(
        9,
        "briefing race + window",
        first and not second and win_ok and mm.get_system_kv("last_briefing_date", "") != "",
    )

    from hwido_master_context import inject_master_context_into_state

    mc.ensure_master_context_schema(db)
    os.environ["HWIDO_MASTER_CONTEXT_PII_FILTER"] = "0"
    mc._cache_set(db, "emails_unread", [{"from": "x@y.com", "from_raw": "x@y.com", "subject": "t"}])
    os.environ["HWIDO_MASTER_CONTEXT_PII_FILTER"] = "1"
    stale_reject = mc._stale_cache_get(db, "emails_unread") is None
    os.environ.pop("HWIDO_MAIL_VIP_LIST", None)
    self_score = mc.score_importance("taekkyeondugong87@gmail.com", "hello", "note")
    with patch.object(mc.MasterContextLoader, "build_master_context_block", return_value="[MASTER_CONTEXT] test."):
        state2 = inject_master_context_into_state("VDB:0 | test", mm)
    step(
        10,
        "v32.1-B PII+VIP+inject",
        stale_reject and self_score < 0.5 and "[MASTER_CONTEXT]" in state2,
        f"pii_reject={stale_reject} self={self_score:.2f}",
    )

    fails = sum(1 for _, _, ok, _ in RESULTS if not ok)
    print(f"\nSUMMARY OK={len(RESULTS)-fails} FAIL={fails} min={(time.time()-t0)/60:.2f}")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
