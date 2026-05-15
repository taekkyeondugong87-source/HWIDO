"""
hwido_self_analysis.py — HWIDO 자기 구조·로직 요약 (비밀 미포함).

부팅 시 메모리에 적재하고, 질문 시 Brain 컨텍스트에 붙여 정확한 자기 서술을 돕는다.
"""
from __future__ import annotations

import ast
import hashlib
import logging
import os
import platform
import sys
from datetime import datetime
from typing import Any, Dict, List

logger = logging.getLogger("HwidoSelfAnalysis")

ROOT = os.path.dirname(os.path.abspath(__file__))

# 핵심 모듈(이름 순). 분석 대상.
_CORE_PREFIXES = ("hwido_", "_hwido_")


def _first_doc_line(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            src = f.read(8000)
        tree = ast.parse(src)
        if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant):
            v = tree.body[0].value.value
            if isinstance(v, str):
                for line in v.strip().splitlines():
                    if line.strip():
                        return line.strip()[:200]
        if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Str):  # py<3.8
            for line in tree.body[0].value.s.strip().splitlines():
                if line.strip():
                    return line.strip()[:200]
    except Exception:
        pass
    return ""


def _module_inventory() -> List[str]:
    rows = []
    names = sorted(
        n for n in os.listdir(ROOT) if n.endswith(".py") and n.startswith(_CORE_PREFIXES)
    )
    for name in names:
        path = os.path.join(ROOT, name)
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fp:
                nlines = sum(1 for _ in fp)
        except Exception:
            nlines = 0
        doc = _first_doc_line(path)
        tail = f" — {doc}" if doc else ""
        rows.append(f"· {name} (~{nlines} lines){tail}")
    return rows


def _import_probe_line() -> str:
    probes = []
    for mod, label in (
        ("PyQt5", "PyQt5"),
        ("chromadb", "chromadb"),
        ("PyPDF2", "PyPDF2"),
        ("discord", "discord.py"),
        ("google.genai", "google-genai"),
    ):
        try:
            __import__(mod)
            probes.append(f"{label}:OK")
        except Exception:
            probes.append(f"{label}:—")
    return "임포트: " + ", ".join(probes)


def _process_line() -> str:
    try:
        import psutil
        
        p = psutil.Process()
        return f"프로세스 pid={p.pid} name={p.name()}"
    except Exception:
        return "프로세스: (psutil 없음)"


def _file_fingerprint(rel_path: str, read_bytes: int = 262144) -> str:
    path = os.path.join(ROOT, rel_path)
    try:
        st = os.stat(path)
        with open(path, "rb") as f:
            chunk = f.read(read_bytes)
        h16 = hashlib.sha256(chunk).hexdigest()[:16]
        m = datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")
        return f"{rel_path} mtime={m} size={st.st_size} h16={h16}"
    except OSError:
        return f"{rel_path} (없음/읽기 실패)"


def build_runtime_fingerprint_tiny() -> str:
    """
    매 LLM 턴 system_state에 넣을 짧은 실행·파일 지문(비밀 없음).
    """
    exe = (sys.executable or "").replace("\n", " ")[:160]
    av0 = (sys.argv[0] if sys.argv else "").replace("\n", " ")[:160]
    cwd = (os.getcwd() or "").replace("\n", " ")[:200]
    lines = [
        f"platform={platform.platform()[:120]}",
        f"Python={sys.version.split()[0]} | executable={exe}",
        f"cwd={cwd}",
        f"argv[0]={av0}",
        _process_line(),
        _import_probe_line(),
    ]
    for name in (
        "hwido_launcher.py",
        "hwido_main.py",
        "hwido_kernel.py",
        "hwido_brain.py",
        "hwido_self_analysis.py",
    ):
        lines.append(_file_fingerprint(name))
    dbp = os.path.join(ROOT, "hwido_agi_memory.db")
    try:
        st = os.stat(dbp)
        lines.append(f"hwido_agi_memory.db size={st.st_size} mtime={datetime.fromtimestamp(st.st_mtime).isoformat(timespec='seconds')}")
    except OSError:
        lines.append("hwido_agi_memory.db (없음)")
    chroma = os.path.join(ROOT, "hwido_chromadb")
    lines.append(f"hwido_chromadb exists={os.path.isdir(chroma)}")
    return "\n".join(lines)[:1100]


def _runtime_section_lines() -> List[str]:
    return [
        "## 런타임·실행 자기인식(측정값)",
        build_runtime_fingerprint_tiny(),
        "",
        "## 핵심 파일 지문(코드 변경 감지용, 비밀 없음)",
        _file_fingerprint("hwido_launcher.py"),
        _file_fingerprint("hwido_main.py"),
        _file_fingerprint("hwido_kernel.py"),
        _file_fingerprint("hwido_brain.py"),
        _file_fingerprint("hwido_self_analysis.py"),
        _file_fingerprint("hwido_local_pdf_corpus.py"),
        _file_fingerprint("hwido_chat_memory.py"),
    ]


def _env_capability_lines() -> List[str]:
    keys = [
        ("GEMINI_API_KEY", "Gemini"),
        ("GROQ_API_KEY", "Groq"),
        ("OPENROUTER_API_KEY", "OpenRouter"),
        ("TAVILY_API_KEY", "Tavily"),
        ("DISCORD_BOT_TOKEN", "Discord 봇"),
        ("DISCORD_WEBHOOK_URL", "Discord 웹훅"),
        ("HWIDO_FULL_PC", "PC 전권(미설정 시 켜짐, 0으로 제한)"),
        ("HWIDO_CHAT_MEMORY", "대화→메모리"),
        ("HWIDO_CRASH_AUTO_RESTART", "크래시 재기동"),
        ("HWIDO_SELF_MAINTAIN", "자가 유지보수"),
        ("HWIDO_MAINTAIN_MANIFEST_URL", "매니페스트 URL"),
        ("HWIDO_AUTO_PIP_UPGRADE", "pip 자동 업그레이드"),
        ("HWIDO_OTP_SECRET", "TOTP(비밀키 존재 여부만)"),
        ("HWIDO_LOCAL_PDF_INGEST", "로컬 PDF 코퍼스"),
    ]
    out = []
    for k, label in keys:
        v = os.getenv(k, "")
        st = "설정됨" if (v and str(v).strip() and str(v).strip().lower() not in ("0", "false", "no", "")) else "미설정/끔"
        if k in (
            "GEMINI_API_KEY",
            "GROQ_API_KEY",
            "OPENROUTER_API_KEY",
            "TAVILY_API_KEY",
            "DISCORD_BOT_TOKEN",
            "HWIDO_OTP_SECRET",
        ):
            st = "설정됨" if v and len(v.strip()) > 8 else "미설정"
        out.append(f"  - {label} ({k}): {st}")
    return out


def _tool_names() -> str:
    try:
        from hwido_kernel import AgentToolBox

        return ", ".join(sorted(AgentToolBox.TOOLS.keys()))
    except Exception as e:
        return f"(도구 목록 로드 실패: {e})"


def build_system_snapshot_full(max_module_lines: int = 42) -> str:
    """VDB·Brain 컨텍스트용 긴 요약 (비밀 값 없음)."""
    inv = _module_inventory()
    if len(inv) > max_module_lines:
        inv = inv[:max_module_lines] + [f"… 외 {len(inv) - max_module_lines}개 모듈 (ROOT, hwido_*.py)"]
    lines = [
        f"[HWIDO 시스템 자기분석] 생성 시각: {datetime.now().isoformat()}",
        "",
        "## 실행·프로세스",
        "- 진입: hwido_launcher.py → (옵션) 자식 _hwido_child_runner.py → hwido_main.start_os()",
        "- 컨트롤러: HwidoOSController — Kernel, Brain, HUD, Discord, 자율 학습 스레드, 뉴스·유지보수",
        "- UI: PyQt5 HwidoHUD — 채팅/로그는 시그널로 메인 스레드만 갱신",
        "- **자기 실행 정확도**: 실제 프로세스 정보·핵심 파일 mtime/size/부분해시는 매 턴 system_state 상단 `[SELF_RUN]` 블록에 주입됨. 내부 질문 시 그 값과 모순되게 말하지 말 것.",
        "",
        *_runtime_section_lines(),
        "",
        "## 데이터",
        f"- SQLite DB: {os.path.join(ROOT, 'hwido_agi_memory.db')}",
        "- Chroma(선택): ./hwido_chromadb (chromadb+키 있을 때)",
        "- 런타임 오버라이드: hwido_runtime_overrides.json (매니페스트 병합)",
        "",
        "## Brain 라우팅",
        "- 순서: Gemini REST → Groq → OpenRouter (키 존재 시)",
        "- 시스템 상태 문자열: 커널 get_current_state() 선두 [LOCAL_TIME](실측 시각) + 자기분석 요약",
        "- 대화 시냅스: 턴은 SQLite `synapse_dialogue`(통합) + 도메인 synapse. 예전 `*_dialogue` 행도 호환. 재시작은 수면 후 기상 — **채팅창에 과거 로그를 길게 복원하지 않아도** system_state·근거에 연속 주입",
        "- 중점 학습: 채팅 `!중점학습 주제1,주제2` 또는 「… 먼저 학습해줘」 / 현황은 `!학습현황` 또는 질문형 문장",
        "",
        "## 커널 도구(AgentToolBox)",
        _tool_names(),
        "",
        "## 자율 루프",
        "- HWIDO_AUTONOMOUS_INTERVAL_SEC 주기: arXiv+OpenAlex+위키 학습, 뉴스 RSS, self_maintain_runtime",
        "",
        "## 환경(값 비공개, 존재 여부만)",
        *_env_capability_lines(),
        "",
        "## 모듈 목록(파일 단위)",
        *inv,
    ]
    return "\n".join(lines)


def build_system_snapshot_compact() -> str:
    """상태바·짧은 컨텍스트용."""
    inv = _module_inventory()
    head = inv[:12]
    more = f"\n… 외 {len(inv) - len(head)}개 모듈" if len(inv) > len(head) else ""
    run1 = build_runtime_fingerprint_tiny().replace("\n", " | ")[:420]
    return (
        f"[SELF_ARCH 컴팩트] 모듈 {len(inv)}개 | "
        f"런처→main→Kernel/Brain/HUD | 자율:학술+뉴스+유지보수 | "
        f"도구:{_tool_names()[:320]}\n"
        f"[SELF_RUN 요약] {run1}\n"
        f"{chr(10).join(head)}{more}"
    )


def persist_system_snapshot(memory_mgr: Any) -> str:
    """메모리에 system_arch 도메인으로 저장 (RAG·자기 인식)."""
    blob = build_system_snapshot_full(max_module_lines=10)[:1950]
    try:
        memory_mgr.add_vector_memory(blob, source="hwido_self_analysis", domain="system_arch")
        return f"✅ system_arch 스냅샷 저장 ({len(blob)}자)"
    except Exception as e:
        logger.warning(f"[SelfAnalysis] 저장 실패: {e}")
        return f"❌ 저장 실패: {e}"


def user_asks_for_system_logic(text: str) -> bool:
    if not text or len(text.strip()) < 4:
        return False
    t = text.strip()
    tl = t.lower()
    strong_kr = (
        "구조",
        "아키텍처",
        "동작 원리",
        "로직",
        "모듈",
        "자기 분석",
        "자가 분석",
        "어떻게 동작",
        "프로그램 구조",
        "내부",
        "설계도",
        "자기 자신",
        "네 코드",
        "실행 경로",
        "실행 파일",
        "코드 상태",
        "어떻게 실행",
    )
    en = (
        "architecture",
        "subsystem",
        "how you work",
        "your code",
        "your logic",
        "internals",
        "modules",
        "executable",
        "how are you running",
    )
    if any(k in t for k in strong_kr):
        return True
    if any(k in tl for k in en):
        return True
    if ("시스템" in t or "커널" in t) and any(
        k in t for k in ("뭐", "어떻게", "설명", "알려", "?", "구조", "원리")
    ):
        return True
    return False
