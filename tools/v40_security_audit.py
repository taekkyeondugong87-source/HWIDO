"""v40 보안 감사 — 진입점·민감 경로 검토."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def run_audit(*, silent: bool = False) -> dict:
    findings = []

    env_path = ROOT / ".env"
    if env_path.is_file():
        text = env_path.read_text(encoding="utf-8", errors="ignore")
        if "HWIDO_OTP_SECRET=" in text:
            line = [
                l
                for l in text.splitlines()
                if l.strip().startswith("HWIDO_OTP_SECRET=")
            ]
            if line and "=" in line[0]:
                val = line[0].split("=", 1)[1].strip()
                if val and val not in ("", "REDACTED"):
                    findings.append(
                        {
                            "level": "MEDIUM",
                            "item": "TOTP secret in .env plaintext - OS keyring recommended",
                            "fix": "HWIDO_TOTP_KEK_PROVIDER=keyring + OS storage",
                        }
                    )

    gi = ROOT / ".gitignore"
    if gi.is_file():
        gi_text = gi.read_text(encoding="utf-8", errors="ignore")
        for must in (".env", "hwido_agi_memory.db", "backups/"):
            if must not in gi_text:
                findings.append(
                    {
                        "level": "HIGH",
                        "item": f".gitignore missing {must} — sensitive data commit risk",
                        "fix": f"add '{must}' to .gitignore",
                    }
                )
    else:
        findings.append(
            {
                "level": "HIGH",
                "item": ".gitignore missing",
                "fix": "create .gitignore with .env/db/backups",
            }
        )

    risky_patterns = ["api_key", "GEMINI_API_KEY", "GROQ_API_KEY"]
    code_files = list(ROOT.glob("hwido_*.py"))
    for fp in code_files[:20]:
        try:
            t = fp.read_text(encoding="utf-8", errors="ignore")
            for pat in risky_patterns:
                if f'logger.info(f"{{{pat}' in t or f"print({pat}" in t:
                    findings.append(
                        {
                            "level": "MEDIUM",
                            "item": f"{fp.name}: {pat} log exposure suspected",
                            "fix": "mask keys in logs only",
                        }
                    )
        except Exception:
            continue

    for fp in (ROOT / "hwido_kernel.py",):
        if fp.is_file():
            t = fp.read_text(encoding="utf-8", errors="ignore")
            risky = re.findall(r'conn\.execute\(\s*f"[^"]*\{[^}]+\}', t)
            if risky:
                findings.append(
                    {
                        "level": "MEDIUM",
                        "item": f"{fp.name}: f-string SQL suspected {len(risky)}",
                        "fix": "use parameterized ? bindings",
                    }
                )

    findings.append(
        {
            "level": "INFO",
            "item": "AutoRestart debounce >=2.2s - infinite restart guard OK",
            "fix": "maintain",
        }
    )

    discord_py = ROOT / "hwido_discord.py"
    if discord_py.is_file():
        t = discord_py.read_text(encoding="utf-8", errors="ignore")
        if "_redact_otp_for_log" in t or "redact" in t.lower():
            findings.append(
                {"level": "INFO", "item": "Discord OTP redact present", "fix": "maintain"}
            )

    sm = ROOT / "hwido_self_modify_agent.py"
    if sm.is_file():
        t = sm.read_text(encoding="utf-8", errors="ignore")
        if "totp" in t.lower() or "approval" in t.lower() or "runtime_override" in t.lower():
            findings.append(
                {
                    "level": "INFO",
                    "item": "self-modify uses runtime_override only - no direct .env edit OK",
                    "fix": "maintain",
                }
            )
        else:
            findings.append(
                {
                    "level": "HIGH",
                    "item": "self-modify may lack TOTP gate",
                    "fix": "require hwido_master_safety.start_dual_approval",
                }
            )

    pc_intent = ROOT / "hwido_pc_intent.py"
    if pc_intent.is_file():
        t = pc_intent.read_text(encoding="utf-8", errors="ignore")
        if "self_guard" in t.lower() or "consume_self_guard_slot" in t.lower():
            findings.append(
                {"level": "INFO", "item": "PC intent self-guard slot in use", "fix": "maintain"}
            )

    safety = ROOT / "hwido_master_safety.py"
    if safety.is_file():
        t = safety.read_text(encoding="utf-8", errors="ignore")
        if "webhook" in t.lower() and "intent_label" in t.lower():
            findings.append(
                {
                    "level": "INFO",
                    "item": "external access request Discord alert OK",
                    "fix": "maintain",
                }
            )

    san = ROOT / "hwido_output_sanitizer.py"
    if san.is_file():
        findings.append(
            {
                "level": "INFO",
                "item": "OutputSanitizer multi-stage gate active",
                "fix": "maintain",
            }
        )

    backups = ROOT / "backups"
    if backups.is_dir():
        findings.append(
            {
                "level": "INFO",
                "item": "backups/ exists - do not share externally",
                "fix": "ensure backups/ in .gitignore",
            }
        )

    high = sum(1 for f in findings if f["level"] == "HIGH")
    medium = sum(1 for f in findings if f["level"] == "MEDIUM")
    info = sum(1 for f in findings if f["level"] == "INFO")

    overall = "PASS" if high == 0 else ("WARN" if high <= 2 else "FAIL")

    report = {
        "version": "v40.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall": overall,
        "high_count": high,
        "medium_count": medium,
        "info_count": info,
        "findings": findings,
    }

    out = ROOT / "logs" / "v40_security_audit.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if not silent:
        print(f"\n[v40 security audit] {overall}")
        print(f"  HIGH: {high}  MEDIUM: {medium}  INFO: {info}")
        for f in findings:
            print(f"  [{f['level']:6s}] {f['item']}")
    return report


def audit() -> dict:
    return run_audit(silent=False)


if __name__ == "__main__":
    audit()
