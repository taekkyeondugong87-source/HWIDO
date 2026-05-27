"""v39 — 6대 지수·렉 박멸·BGE-M3 정책을 runtime overrides에 적용."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

V39_PAIRS = (
    ("HWIDO_SIX_QUOTIENTS", "1"),
    ("HWIDO_POST_INPUT_COOLDOWN_SEC", "30"),
    ("HWIDO_HUD_STATUS_TICK_MS", "4000"),
    ("HWIDO_HUD_STATUS_SLOW_MS", "2500"),
    ("HWIDO_BGE_M3_BOOT_PREFETCH", "1"),
    ("HWIDO_LOCAL_EMBEDDINGS", "1"),
    ("HWIDO_LOCAL_EMBED_MODEL", "BAAI/bge-m3"),
    ("HWIDO_EMBED_REJECT_HASHING", "1"),
    ("HWIDO_EMBED_AUTO_MAINTAIN", "1"),
)


def main() -> int:
    path = ROOT / "logs" / "hwido_runtime_overrides.env"
    path.parent.mkdir(exist_ok=True)
    lines: list[str] = []
    if path.is_file():
        lines = path.read_text(encoding="utf-8").splitlines()
    existing = {ln.split("=", 1)[0].strip(): ln for ln in lines if "=" in ln and not ln.strip().startswith("#")}
    for key, val in V39_PAIRS:
        existing[key] = f"{key}={val}"
    out = "\n".join(existing[k] for k in sorted(existing)) + "\n"
    path.write_text(out, encoding="utf-8")
    print(f"[v39] applied {len(V39_PAIRS)} keys → {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
