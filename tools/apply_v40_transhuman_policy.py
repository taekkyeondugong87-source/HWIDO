"""v40 런타임 정책을 logs/hwido_runtime_overrides.env에 병합."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / "logs" / "hwido_runtime_overrides.env"

LINES = [
    "HWIDO_EVOLUTION_ENGINE=1",
    "HWIDO_EVOLUTION_INTERVAL_SEC=1800",
    "HWIDO_TRANSHUMAN_SCALE=1",
    "HWIDO_ZERO_TOUCH_BOOT=1",
    "HWIDO_AUTO_EMBED_RECOVERY=1",
]


def main() -> None:
    ENV.parent.mkdir(exist_ok=True)
    text = ENV.read_text(encoding="utf-8") if ENV.is_file() else ""
    for line in LINES:
        key = line.split("=", 1)[0]
        if key not in text:
            text = text.rstrip() + ("\n" if text else "") + line + "\n"
    ENV.write_text(text, encoding="utf-8")
    print(f"[v40] policy merged -> {ENV}")


if __name__ == "__main__":
    main()
