# Antigravity / Background Agent System Rules (HWIDO)

**Scope:** Autonomous and semi-autonomous agents (Antigravity, Jules CLI workflows, subagents, CI bots) operating on `C:\Project HWIDO` or related tooling.  
**Authority:** These rules are mandatory unless the operator overrides in writing for a specific task.

---

## 1. Mission & Constraints

- Deliver **asymmetric results** with minimal touch: automate, verify, log, hand off.
- **Zero hallucination:** Do not report success without command output, file existence, or test pass proof.
- **Secrets:** Never write OAuth codes, API keys, or tokens to git, chat logs in repo, or `logs/*.md` handoffs. Use env files excluded by `.gitignore`.
- **Scope control:** One task per run; no unrelated refactors.

---

## 2. Time & Algorithm Leverage

- State **expected complexity** for loops over corpora (PDF chunks, embeddings, JSON shards, SQLite rows).
- Prefer streaming/batching, indexes, and existing HWIDO governors (`hwido_resource_governor`, embedding schedulers) over naive full scans.
- Avoid parallel duplicate work (e.g. two `jules login`, two full re-ingests) without explicit approval.

---

## 3. Error Handling (zero tolerance for silent failure)

### Required pattern (Python)

```python
try:
    result = operation()
except SpecificError as exc:
    logger.exception("operation failed", extra={"context": ctx})
    raise
```

- Catch **specific** exceptions; never bare `except:` unless re-raising immediately.
- Every automation script must exit non-zero on failure and print the **last error line** to stderr.

### Required pattern (PowerShell)

```powershell
$ErrorActionPreference = 'Stop'
try {
    # work
} catch {
    Write-Error $_
    exit 1
}
```

- Background jobs must write a completion artifact: `logs/<task>_result.json` with `{ "ok": bool, "error": string|null, "ts": ISO8601 }`.

---

## 4. Logging & Observability

- Use structured, grep-friendly logs: `[MODULE] action key=value`.
- Append long-running skips/failures to dedicated files (e.g. `logs/skipped_corpus.log`) — do not only echo once to stdout.
- For handoffs (Genspark, Gemini, Antigravity): include **facts only** — versions from `jules version`, last command, exit code, `code_challenge` prefix (first 12 chars), never full OAuth codes.

---

## 5. Google Jules CLI Integration

| Rule | Detail |
|------|--------|
| PKCE binding | Authorization code valid only for the `jules login` process that printed its URL. |
| One login at a time | Do not `Stop-Process jules` during login. |
| Code entry | Use `scripts/jules_login_automated.ps1` or operator paste at prompt — not raw PS command line. |
| Verification | `jules remote list --repo` is source of truth; exit code `-1` alone is inconclusive. |
| ConPTY | Do not rely on stdin injection into Cursor terminal; use script file `logs/jules_auth_code.txt` or `-AuthCode` in **same** script invocation after URL is emitted. |
| Failure classes | `invalid_grant` / `Invalid code verifier` → session mismatch or reused code; instruct **new URL + new code**. |

**Known good paths**

- `C:\Users\toybo\AppData\Roaming\npm\bin\jules.exe`
- `C:\Project HWIDO\scripts\jules_login_automated.ps1`

**Known failure modes (document in handoff, do not repeat blindly)**

- Multiple `code_challenge` values across retries (iRW2, XBPBkt, 1-CWOw, nqou8, etc.) with codes crossed between sessions.
- `Timed out waiting for Jules login prompt` — legacy; URL detection via `oauth2/auth?` required when stdout is redirected.

---

## 6. Google Antigravity Integration (planned)

- Antigravity tasks must declare: **inputs**, **outputs**, **timeout**, **rollback** (e.g. restore from `backups/`).
- Before invoking Jules or external Google APIs, check local policy files: `hwido_master_safety.py`, `hwido_sentient_policy.py`, runtime env overrides.
- Async work products go under `logs/` or `tools/` — not project root clutter.
- On completion, post a **3-line status**: Done / Blocked / Needs human — with one verification command.

---

## 7. HWIDO Codebase Conventions

- Python 3.12+ / 3.14 runtime policy: respect `logs/py314_stable_policy.json` if present.
- SQLite-only memory modes: do not assume Postgres unless configured.
- Embedding model changes require compatibility checks (`hashing(384)` etc. — verify in code, do not assume).
- Run targeted tests after cognitive/auth changes: `pytest tests/test_<area>.py -q`.

---

## 8. Internal QA (Council of Three — agent self-check)

Before marking a task complete:

1. **Skeptic:** What would fail in production? OAuth expiry? Race on DB? Wrong PKCE?
2. **Optimizer:** Can we reuse existing modules instead of new files?
3. **Efficiency expert:** Is this the smallest path to verified success?

Ship only if all three are satisfied or limitations are explicitly listed.

---

## 9. Handoff Template (copy for Gemini / Genspark / Antigravity)

```markdown
## Task
[one sentence]

## Environment
- OS: Windows
- Repo: C:\Project HWIDO
- Tool: [jules|antigravity|hwido_launcher] version [from command output]

## Evidence
- Last command: `...`
- Exit code: N
- Error (verbatim): ...

## OAuth (if applicable)
- code_challenge prefix: XXXX... (no full code)
- Session rule: new URL → new code

## Request
[specific question or fix]
```

---

## 10. Prohibited Actions

- Force-push `main`/`master` without explicit operator approval.
- Commit `.env`, `*credentials*`, OAuth codes, or `logs/jules_auth_code.txt` with real codes.
- Claim Jules login success without `jules remote list --repo` success output.
- Start a new OAuth flow while another `jules login` is waiting for input.

---

*Last aligned with HWIDO Jules login troubleshooting (2026-05-27). Update this file when Antigravity wiring lands in repo.*
