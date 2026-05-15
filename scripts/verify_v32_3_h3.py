"""v32.3-H3: local bootstrap embedding warmup after auto-install."""
from __future__ import annotations

import inspect
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILS = 0


def step(label: str, ok: bool, detail: str = "") -> None:
    global FAILS
    print(f"[{'OK' if ok else 'FAIL'}] {label}" + (f" - {detail}" if detail else ""))
    if not ok:
        FAILS += 1


def main() -> int:
    import hwido_local_bootstrap as lb

    src = inspect.getsource(lb.run_automatic_install_thread)
    step("probe_local_embed in install thread", "probe_local_embed" in src)
    step("HWIDO_LOCAL_EMBEDDINGS hint", "HWIDO_LOCAL_EMBEDDINGS" in src)
    step("sentence_transformers gate", "check_sentence_transformers" in src)
    step("import hwido_local_embeddings", "hwido_local_embeddings" in src)
    print(f"\nH3: {4 - FAILS}/4 pass")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
