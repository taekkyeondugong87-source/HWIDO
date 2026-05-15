"""hwido_self_coding.py — 휘도가 자기 코드를 제안하는 회로 (Phase 3 자기 코딩)

휘도가 직접 코드를 쓰지는 않는다. 정적 분석·헌장 통계·(선택) LLM diff 제안과
OTP 보호된 적용 경로(pending_self_coding)만 다룬다.
"""
from __future__ import annotations

import ast
import asyncio
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("HwidoSelfCoding")

ROOT = os.path.dirname(os.path.abspath(__file__))


def is_self_coding_enabled() -> bool:
    v = os.getenv("HWIDO_SELF_CODING", "0").strip().lower()
    return v in ("1", "true", "yes", "on")


def _env_apply_on() -> bool:
    return os.getenv("HWIDO_SELF_CODING_APPLY", "0").strip().lower() in ("1", "true", "yes", "on")


def _env_llm_on() -> bool:
    return os.getenv("HWIDO_SELF_CODING_LLM", "0").strip().lower() in ("1", "true", "yes", "on")


def ensure_schema(memory_mgr: Any) -> None:
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS pending_self_coding (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            target_path TEXT NOT NULL,
            reason TEXT,
            proposed_diff TEXT,
            status TEXT DEFAULT 'pending')"""
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.debug(f"[SelfCoding] schema: {e}")


def analyze_module_complexity(rel_path: str) -> Dict[str, Any]:
    """한 .py 파일의 함수·클래스·라인 수·try 블록 등 정적 점수."""
    full = os.path.join(ROOT, rel_path)
    if not os.path.isfile(full):
        return {"error": "not_found"}
    try:
        with open(full, "r", encoding="utf-8", errors="replace") as f:
            src = f.read()
        tree = ast.parse(src)
        n_func = sum(1 for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))
        n_class = sum(1 for n in ast.walk(tree) if isinstance(n, ast.ClassDef))
        n_lines = len(src.splitlines())
        try_count = sum(1 for n in ast.walk(tree) if isinstance(n, ast.Try))
        return {
            "lines": n_lines,
            "functions": n_func,
            "classes": n_class,
            "try_blocks": try_count,
            "ratio_try_per_func": (try_count / max(1, n_func)),
        }
    except Exception as e:
        return {"error": str(e)[:80]}


def _snippet_for_target(rel_path: str, max_chars: int = 4500) -> str:
    full = os.path.join(ROOT, rel_path)
    if not os.path.isfile(full):
        return ""
    try:
        with open(full, "r", encoding="utf-8", errors="replace") as f:
            src = f.read()
        if "def critique" in src:
            i = src.index("def critique")
            src = src[i : i + max_chars]
        return src[:max_chars]
    except Exception:
        try:
            with open(full, "r", encoding="utf-8", errors="replace") as f:
                return f.read()[:max_chars]
        except Exception:
            return ""


def _strip_md_fences(text: str) -> str:
    t = (text or "").strip()
    try:
        t = re.sub(r"^\s*```(?:\w*)?\s*", "", t, flags=re.I)
        t = re.sub(r"\s*```\s*$", "", t)
    except Exception:
        pass
    return t.strip()


def propose_self_improvement(
    memory_mgr: Any, brain_router: Any = None
) -> Optional[Dict[str, Any]]:
    """휘도 1인칭 제안. 위반 통계 + (선택) LLM unified diff."""
    if not is_self_coding_enabled():
        return None
    rows: List[Any] = []
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        rows = conn.execute(
            """SELECT violation_label, COUNT(*) as c
               FROM constitution_violations
               WHERE length(ts) > 9 AND substr(ts, 1, 10) >= date('now', '-7 days')
               GROUP BY violation_label
               ORDER BY c DESC LIMIT 1"""
        ).fetchall()
        conn.close()
    except Exception:
        rows = []
    if not rows:
        return {
            "reason": "최근 헌장 위반 통계가 없어요. 지금은 큰 손볼 곳이 보이지 않습니다.",
            "target_path": "",
            "proposed_diff": "",
        }
    top_violation, count = rows[0][0], int(rows[0][1])
    target = "hwido_constitution_loop.py"
    reason = (
        f"최근 7일간 '{top_violation}' 위반이 {count}회 잡혔어요. "
        f"제가 보기엔 {target}의 해당 체크를 다듬으면 좋겠어요."
    )
    proposed_diff = ""
    if brain_router is not None and _env_llm_on():
        try:
            snippet = _snippet_for_target(target)
            user_blob = (
                "[휘도 자가 코딩]\n"
                + reason
                + "\n### 소스 발췌\n```python\n"
                + (snippet or "(발췌 실패)")
                + "\n```\n"
                "휘도, 이 함수의 위반 패턴을 줄이는 unified diff만 출력하시오. "
                "시그니처 유지, 외부 네트워크 호출·신규 외부 import 금지, 50줄 이내. diff만."
            )

            async def _run_llm() -> Optional[str]:
                eng = (getattr(brain_router, "active_engine", "") or "Gemini").strip()
                return await brain_router._retry_with_same_engine(
                    eng, user_blob, "", ""
                )

            raw = asyncio.run(_run_llm())
            proposed_diff = _strip_md_fences(raw or "")[:60000]
        except Exception as e:
            logger.debug(f"[SelfCoding] LLM diff 생성 실패: {e}")
            proposed_diff = ""
    return {
        "reason": reason + (" (LLM diff 포함)" if proposed_diff else ""),
        "target_path": target,
        "proposed_diff": proposed_diff,
    }


def stage_self_coding_change(
    memory_mgr: Any, target_path: str, proposed_diff: str, reason: str
) -> str:
    """마스터가 동의한 변경을 pending_self_coding에 저장 + OTP 챌린지 시작."""
    ensure_schema(memory_mgr)
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        conn.execute(
            "INSERT INTO pending_self_coding (ts, target_path, reason, proposed_diff, status) "
            "VALUES (?, ?, ?, ?, 'pending')",
            (datetime.now().isoformat(), target_path[:200], reason[:500], proposed_diff[:60000]),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning(f"[SelfCoding] stage 실패: {e}")
        return f"제안 저장 도중 짧은 간섭이 있었어요 ({type(e).__name__})."
    try:
        from hwido_master_safety import start_dual_approval

        return start_dual_approval(memory_mgr, f"휘도 자가 코딩 제안 적용: {target_path}")
    except Exception as e:
        return f"OTP 챌린지 열기 실패: {e}"


def mark_self_coding_approved_after_totp(memory_mgr: Any) -> None:
    """OTP 통과 직후 최신 pending 행을 approved 로 표시."""
    ensure_schema(memory_mgr)
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=10)
        conn.execute(
            """UPDATE pending_self_coding SET status='approved'
               WHERE id = (
                 SELECT id FROM pending_self_coding
                 WHERE status='pending' ORDER BY id DESC LIMIT 1
               )"""
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.debug(f"[SelfCoding] approved 표시 실패: {e}")


def _mark_row_status(memory_mgr: Any, row_id: int, status: str) -> None:
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
        conn.execute("UPDATE pending_self_coding SET status=? WHERE id=?", (status[:32], row_id))
        conn.commit()
        conn.close()
    except Exception:
        pass


def _try_apply_unified_diff(full_path: str, diff_text: str) -> Tuple[bool, str]:
    git = shutil.which("git")
    if not git:
        return False, "git 명령을 찾지 못했어요"
    try:
        tf = tempfile.NamedTemporaryFile(
            mode="w", suffix=".patch", delete=False, encoding="utf-8", newline="\n"
        )
        tf.write(diff_text)
        tf.close()
        r = subprocess.run(
            [git, "-C", ROOT, "apply", "--unsafe-paths", "--whitespace=nowarn", tf.name],
            capture_output=True,
            text=True,
            timeout=90,
        )
        try:
            os.unlink(tf.name)
        except Exception:
            pass
        if r.returncode == 0:
            return True, ""
        return False, (r.stderr or r.stdout or "git apply 실패")[:800]
    except Exception as e:
        return False, str(e)[:500]


def apply_self_coding_after_otp(memory_mgr: Any, kernel: Any = None) -> str:
    """승인된 자가 코딩 1건을 파일에 반영(HWIDO_SELF_CODING_APPLY=1 일 때만)."""
    if not _env_apply_on():
        try:
            conn = sqlite3.connect(memory_mgr.db_path, timeout=8)
            conn.execute(
                "UPDATE pending_self_coding SET status='skipped_apply' WHERE status='approved'"
            )
            conn.commit()
            conn.close()
        except Exception:
            pass
        return "마스터, HWIDO_SELF_CODING_APPLY 가 꺼져 있어 파일은 건드리지 않았어요."
    ensure_schema(memory_mgr)
    row = None
    try:
        conn = sqlite3.connect(memory_mgr.db_path, timeout=10)
        row = conn.execute(
            "SELECT id, target_path, proposed_diff, reason FROM pending_self_coding "
            "WHERE status='approved' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        conn.close()
    except Exception:
        row = None
    if not row:
        return ""
    rid = int(row[0])
    rel = (row[1] or "").strip()
    diff_text = (row[2] or "").strip()
    if not rel or not diff_text:
        _mark_row_status(memory_mgr, rid, "failed")
        return "diff 또는 경로가 비어 있어 적용하지 않았어요."
    full = os.path.normpath(os.path.join(ROOT, rel))
    root_norm = os.path.normpath(ROOT)
    if not full.startswith(root_norm + os.sep) and full != root_norm:
        _mark_row_status(memory_mgr, rid, "failed")
        return "대상 경로가 안전 범위를 벗어났어요."
    if not os.path.isfile(full):
        _mark_row_status(memory_mgr, rid, "failed")
        return "대상 파일을 찾지 못했어요."
    bak = full + ".bak"
    try:
        shutil.copy2(full, bak)
    except Exception as e:
        _mark_row_status(memory_mgr, rid, "failed")
        return f"백업 실패: {e}"
    ok, err = _try_apply_unified_diff(full, diff_text)
    if ok:
        _mark_row_status(memory_mgr, rid, "applied")
        try:
            br = getattr(getattr(kernel, "brain", None), "router", None)
            if br is not None and hasattr(br, "_resp_cache"):
                br._resp_cache.invalidate_all()
        except Exception:
            pass
        logger.info("[SelfCoding] 나는 휘도로서 `%s` 적용을 마쳤어요 (백업 .bak)", rel)
        return f"자가 코딩: `{rel}` 파일에 패치를 반영했어요."
    try:
        shutil.copy2(bak, full)
    except Exception:
        pass
    _mark_row_status(memory_mgr, rid, "failed")
    logger.warning("[SelfCoding] 적용 실패 id=%s: %s", rid, err[:200])
    return f"자가 코딩: 적용에 실패해 원본으로 되돌렸어요. ({err[:100]})"
