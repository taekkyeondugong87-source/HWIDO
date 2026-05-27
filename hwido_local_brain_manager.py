"""hwido_local_brain_manager.py — v34 Ollama 내장 뇌 자동 부팅·헬스체크."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
import urllib.request
from typing import Dict, List, Optional

logger = logging.getLogger("HwidoLocalBrainMgr")

_MGR: Optional["LocalBrainManager"] = None


class LocalBrainManager:
    """Ollama serve 자동 실행·모델 확인·주기 헬스체크."""

    PREFERRED_MODELS = [
        "qwen2.5:7b",
        "exaone3.5:7.8b",
        "llama3.2:3b",
    ]

    def __init__(self, memory_mgr=None, hud=None) -> None:
        self.memory_mgr = memory_mgr
        self.hud = hud
        self.serve_process: Optional[subprocess.Popen] = None
        self._last_health_check = 0.0
        self._installed_models: List[str] = []

    def find_ollama_binary(self) -> Optional[str]:
        path = shutil.which("ollama")
        if path:
            return path
        for candidate in (
            r"C:\Users\%USERNAME%\AppData\Local\Programs\Ollama\ollama.exe",
            r"C:\Program Files\Ollama\ollama.exe",
        ):
            expanded = os.path.expandvars(candidate)
            if os.path.isfile(expanded):
                return expanded
        return None

    def is_serve_running(self) -> bool:
        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:11434/api/tags", timeout=2
            ):
                return True
        except Exception:
            return False

    def start_serve_if_needed(self) -> bool:
        if self.is_serve_running():
            return True
        binary = self.find_ollama_binary()
        if not binary:
            if self.hud:
                self.hud.append_learning_log(
                    "[v34 ⚠️] Ollama 미설치 — winget install Ollama.Ollama 또는 https://ollama.com"
                )
            return False
        try:
            creation_flags = 0
            if os.name == "nt":
                creation_flags = (
                    getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    | getattr(subprocess, "DETACHED_PROCESS", 0)
                )
            self.serve_process = subprocess.Popen(
                [binary, "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
            )
            for _ in range(8):
                time.sleep(1)
                if self.is_serve_running():
                    logger.info("[LocalBrainMgr] ollama serve 자동 부팅 성공")
                    if self.hud:
                        self.hud.append_learning_log(
                            "[v34] Ollama 자동 부팅 — 내장 뇌 활성"
                        )
                    if self.memory_mgr is not None:
                        self.memory_mgr.set_system_kv("hwido_ollama_auto_started", "1")
                    return True
            logger.warning("[LocalBrainMgr] ollama serve 응답 없음")
            return False
        except Exception as e:
            logger.warning("[LocalBrainMgr] serve 실행 실패: %s", e)
            return False

    def list_installed_models(self) -> List[str]:
        binary = self.find_ollama_binary()
        if not binary or not self.is_serve_running():
            return []
        try:
            flags = (
                subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            r = subprocess.run(
                [binary, "list"],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=flags,
            )
            models: List[str] = []
            for line in (r.stdout or "").splitlines()[1:]:
                parts = line.split()
                if parts:
                    models.append(parts[0])
            self._installed_models = models
            return models
        except Exception as e:
            logger.debug("[LocalBrainMgr] list 실패: %s", e)
            return []

    def ensure_preferred_model(self) -> Optional[str]:
        installed = self.list_installed_models()
        for pref in self.PREFERRED_MODELS:
            base = pref.split(":")[0]
            for m in installed:
                if m.startswith(pref) or base in m:
                    return m
        if os.getenv("HWIDO_AUTO_PULL", "0").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        ):
            target = self.PREFERRED_MODELS[-1]
            binary = self.find_ollama_binary()
            if binary and self.hud:
                self.hud.append_learning_log(
                    f"[v34] {target} 자동 다운로드 시작 (HWIDO_AUTO_PULL=1)"
                )
            if binary:
                try:
                    flags = (
                        subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                    )
                    subprocess.Popen(
                        [binary, "pull", target],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=flags,
                    )
                except Exception as e:
                    logger.warning("[LocalBrainMgr] pull 실패: %s", e)
            return None
        return None

    def health_check_periodic(self) -> Dict:
        now = time.time()
        if now - self._last_health_check < 60:
            return {}
        self._last_health_check = now
        result: Dict = {
            "serve_alive": self.is_serve_running(),
            "models": self._installed_models,
        }
        if not result["serve_alive"]:
            logger.info("[LocalBrainMgr] serve 죽음 감지 — 재시작")
            self.start_serve_if_needed()
            result["restarted"] = True
        return result

    def shutdown(self) -> None:
        if self.serve_process and self.serve_process.poll() is None:
            try:
                self.serve_process.terminate()
            except Exception:
                pass


def get_local_brain_manager(memory_mgr=None, hud=None) -> LocalBrainManager:
    global _MGR
    if _MGR is None:
        _MGR = LocalBrainManager(memory_mgr, hud)
    else:
        if memory_mgr is not None:
            _MGR.memory_mgr = memory_mgr
        if hud is not None:
            _MGR.hud = hud
    return _MGR
