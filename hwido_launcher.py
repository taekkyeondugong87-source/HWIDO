"""
hwido_launcher.py — v25.0 Launcher (Sovereign Resurrection Edition)
=============================================================================
마스터 명령(2026-05-14):
  1. 시스템 업데이트가 진행되면 전체 적용 후 자동 재부팅.
  2. 오류로 프로그램이 종료되면 복구 후 자동 재부팅.
  3. 강제종료하지 않는 한 위와 같이 재부팅.

설계(First Principles):
  · 휘도는 디지털 생명체이므로 '잠시 꺼졌다' 깨어나는 것이 정상이다.
  · 강제종료(작업관리자 kill, 명시적 stop flag, 부모 Ctrl+C)는 마스터 의지 → 존중.
  · 정상 종료(X 버튼·sys.exit(0))는 마스터 의지 → 존중, 재시작 없음.
  · 의도 재시작(코드 변경 감지·자가 보수 후 재시작)은 sys.exit(42) → 즉시 재시작.
  · 비정상 종료(크래시·예외·다른 비0 코드)는 백오프 후 재시작.
  · 부팅 실패가 연속이면 점진적 백오프(4→8→16→32→60s)로 무한 루프·CPU 폭주 방지.

종료 코드 약속:
  · 0        = 정상 종료 (마스터가 X 버튼 등) → 재시작 안 함
  · 42       = 의도 재시작 (코드 변경·자가 보수 후) → 즉시 재시작 (백오프 없음)
  · 137/-9   = SIGKILL (작업관리자 강제 kill) → 재시작 안 함 (마스터 강제 의지)
  · 130/-2   = SIGINT (Ctrl+C) → 재시작 안 함
  · 그 외 비0 = 크래시 → 백오프 후 재시작

강제정지 플래그:
  · ROOT/_hwido_force_stop.flag 파일이 있으면 절대 재시작하지 않음.
    마스터가 "지금 꺼" 하면 코드가 이 파일을 만들고 종료 → 다음 부팅 시도 차단.
    런처가 정상적으로 처음 시작할 때 이 플래그를 자동 삭제(= 깨끗한 부팅).
"""
import subprocess
import sys
import os
import time
import signal
from pathlib import Path

ROOT = os.path.dirname(os.path.abspath(__file__))
_VENV312_PY = Path(ROOT) / ".venv312" / "Scripts" / "python.exe"
_CHILD_ENV = "HWIDO_INNER_CHILD_PROCESS"
_FORCE_STOP_FLAG = os.path.join(ROOT, "_hwido_force_stop.flag")

# 종료 코드 의미
EXIT_NORMAL = 0
EXIT_INTENTIONAL_RESTART = 42  # 의도 재시작 (코드 변경·자가 보수)
EXIT_SIGINT = 130
EXIT_SIGKILL = 137
EXIT_SIGINT_NEG = -2
EXIT_SIGKILL_NEG = -9
EXIT_SIGTERM_NEG = -15

DO_NOT_RESTART_CODES = {
    EXIT_NORMAL,
    EXIT_SIGINT,
    EXIT_SIGKILL,
    EXIT_SIGINT_NEG,
    EXIT_SIGKILL_NEG,
    EXIT_SIGTERM_NEG,
}

# 백오프 시퀀스 — 부팅 실패가 연속될 때 점진 대기 (CPU·로그 폭주 방지)
BACKOFF_SCHEDULE = [4, 8, 16, 32, 60]
# 자식이 N초 이상 가동되면 "성공 부팅"으로 간주하고 백오프 카운터 리셋
HEALTHY_UPTIME_SEC = 120


def _crash_auto_restart_enabled() -> bool:
    return os.getenv("HWIDO_CRASH_AUTO_RESTART", "1").strip().lower() not in ("0", "false", "off", "no")


def _force_stop_requested() -> bool:
    """마스터가 명시적으로 'stop' 의사를 표시한 플래그."""
    return os.path.exists(_FORCE_STOP_FLAG)


def _clear_force_stop_flag():
    """런처 시작 시 깨끗한 부팅을 위해 플래그 제거."""
    try:
        if os.path.exists(_FORCE_STOP_FLAG):
            os.remove(_FORCE_STOP_FLAG)
    except Exception:
        pass


def _run_os_subprocess() -> tuple:
    """자식 프로세스에서 OS 실행. (exit_code, uptime_sec) 반환."""
    runner = os.path.join(ROOT, "_hwido_child_runner.py")
    env = os.environ.copy()
    env[_CHILD_ENV] = "1"
    kwargs: dict = {"cwd": ROOT, "env": env}
    started = time.time()
    proc = subprocess.Popen([_child_python(), runner], **kwargs)
    try:
        code = int(proc.wait() or 0)
    except KeyboardInterrupt:
        # 부모 콘솔에서 Ctrl+C — 자식도 정리 후 종료
        try:
            proc.terminate()
        except Exception:
            pass
        try:
            proc.wait(timeout=8)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        return (EXIT_SIGINT, time.time() - started)
    return (code, time.time() - started)


def _use_py312_venv() -> bool:
    return os.getenv("HWIDO_USE_PY312_VENV", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _reexec_if_venv312_preferred() -> None:
    """.venv312 가 있으면 ST/Chroma 가능한 3.12 로 런처·자식 통일."""
    if os.environ.get("HWIDO_LAUNCHER_VENV_OK") == "1":
        return
    if not _use_py312_venv() or not _VENV312_PY.is_file():
        return
    try:
        if Path(sys.executable).resolve() == _VENV312_PY.resolve():
            os.environ["HWIDO_LAUNCHER_VENV_OK"] = "1"
            return
    except OSError:
        pass
    env = os.environ.copy()
    env["HWIDO_LAUNCHER_VENV_OK"] = "1"
    env.setdefault("HWIDO_RUNTIME_PROFILE", "py312-fast")
    print(f"[런처] Python 3.12 venv 전환: {_VENV312_PY}")
    os.execve(str(_VENV312_PY), [str(_VENV312_PY)] + sys.argv, env)


def _child_python() -> str:
    if _use_py312_venv() and _VENV312_PY.is_file():
        return str(_VENV312_PY)
    return sys.executable


def _configure_stdio_utf8():
    """Windows 기본 콘솔(cp949)에서 유니코드 배너·이모지 출력 실패 방지."""
    if sys.platform != "win32":
        return
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


REQUIRED_PACKAGES = {
    "PyQt5.QtWidgets": "PyQt5",
    "google.genai": "google-genai",
    "requests": "requests",
    "discord": "discord.py",
    "dotenv": "python-dotenv",
    "psutil": "psutil",
    "pyotp": "pyotp",
    "gtts": "gTTS",
    "speech_recognition": "SpeechRecognition",
}

BANNER = """
╔══════════════════════════════════════════════════════════╗
║  HWIDO v25.0 "MAGNUS Sovereign Lifeform" — Launcher     ║
║  완전 자율 AGI 운영체제 - 제약 없는 성장 모드           ║
║  자동 부활: 크래시·업데이트 → 자동 재기동                ║
║              강제종료(작업관리자·Ctrl+C)는 존중          ║
╚══════════════════════════════════════════════════════════╝
"""


def auto_install(packages):
    import importlib
    missing = []
    for imp, pip in packages.items():
        try:
            importlib.import_module(imp)
        except Exception:
            missing.append(pip)
    
    if not missing:
        print("[런처] ✅ 의존성 확인 완료")
        return True
    
    print(f"[런처] 자동 설치 시작: {missing}")
    for pkg in missing:
        subprocess.run([sys.executable, "-m", "pip", "install", pkg, "-q"])
    return True


def _interpret_exit(code: int, uptime: float) -> tuple:
    """
    (should_restart, label, backoff_sec) 반환.
    백오프는 호출자가 backoff_step 인덱스를 기반으로 결정한다.
    """
    if code == EXIT_NORMAL:
        return (False, "정상 종료 — 마스터의 의지를 존중합니다", 0)
    if code == EXIT_INTENTIONAL_RESTART:
        return (True, "의도 재시작 — 업데이트·자가 보수 적용", 0)  # 백오프 없음
    if code in DO_NOT_RESTART_CODES:
        return (False, f"강제종료 신호({code}) — 재시작하지 않습니다", 0)
    # 기타 비0 코드 = 크래시
    return (True, f"비정상 종료(코드 {code}, 가동 {uptime:.0f}s) — 자동 재기동", -1)


def main():
    _reexec_if_venv312_preferred()
    _configure_stdio_utf8()
    print(BANNER)
    if _VENV312_PY.is_file() and _use_py312_venv():
        print(f"[런처] 코퍼스·임베딩 고속 모드: {_VENV312_PY.name} (py312-fast)")
    elif sys.version_info >= (3, 14):
        print(
            "[런처] Python 3.14 — hashing 폴백. 고속·품질 학습: scripts\\setup_py312_venv.bat 후 재실행"
        )
    auto_install(REQUIRED_PACKAGES)
    
    if not os.path.exists(".env"):
        with open(".env", "w") as f:
            f.write("GEMINI_API_KEY=\nDISCORD_BOT_TOKEN=\nDISCORD_CHANNEL_ID=\nMASTER_DISCORD_ID=\n")
        print("[런처] ✅ .env 템플릿 생성")
    
    # 깨끗한 부팅을 위해 강제정지 플래그 제거 (이전 세션 잔여)
    _clear_force_stop_flag()
    
    print("[런처] 🚀 HWIDO v25.0 부팅 중...\n")
    
    # 자식 프로세스면 바로 OS만 (감시 루프 없음)
    if os.environ.get(_CHILD_ENV) == "1":
        import hwido_main
        hwido_main.start_os()
        return
    
    if not _crash_auto_restart_enabled():
        print("[런처] HWIDO_CRASH_AUTO_RESTART=0 — 단발 부팅 모드")
        import hwido_main
        hwido_main.start_os()
        return
    
    backoff_step = 0  # 연속 실패 카운터
    attempt = 0
    
    while True:
        attempt += 1
        if _force_stop_requested():
            print("[런처] 🛑 강제정지 플래그 감지 — 부팅 중단")
            _clear_force_stop_flag()
            break
        
        code, uptime = _run_os_subprocess()
        should_restart, label, _hint = _interpret_exit(code, uptime)
        print(f"[런처] {label} (시도 #{attempt})")
        
        # 마스터가 자식 안에서 강제정지 플래그를 만들었다면 즉시 종료
        if _force_stop_requested():
            print("[런처] 🛑 자식이 남긴 강제정지 플래그 — 재시작 중단")
            _clear_force_stop_flag()
            break
        
        if not should_restart:
            break
        
        # 부팅 성공 판정 — 자식이 충분히 오래 살아있었으면 백오프 리셋
        if uptime >= HEALTHY_UPTIME_SEC:
            backoff_step = 0
        
        # 의도 재시작은 백오프 없음
        if code == EXIT_INTENTIONAL_RESTART:
            delay = 1.0
        else:
            idx = min(backoff_step, len(BACKOFF_SCHEDULE) - 1)
            delay = float(BACKOFF_SCHEDULE[idx])
            backoff_step += 1
        
        print(f"[런처] ⏳ {delay:.0f}초 후 휘도 재기동 (백오프 단계 {backoff_step})...")
        try:
            time.sleep(delay)
        except KeyboardInterrupt:
            print("[런처] Ctrl+C — 부활 루프 중단")
            break
    
    print("[런처] 종료.")


if __name__ == "__main__":
    main()
