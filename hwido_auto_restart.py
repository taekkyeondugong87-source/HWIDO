"""
hwido_auto_restart.py — v25.0 "Auto-Restart System"
=============================================================================
설정·코드 변경 감지 시 HwidoOS 자동 재시작.

이 워처는 자식 프로세스(GUI) 안에서 동작하며, 변경을 감지하면 sys.exit(42)
'의도 재시작' 종료 코드로 자식을 깨끗이 끝낸다. 런처(부모)가 그 코드를 보고
즉시 (백오프 없이) 자식을 다시 띄운다. 결과적으로 마스터는 "코드 저장 →
휘도 자동 재기동"을 보게 된다.
"""
import os
import sys
import logging
from PyQt5.QtCore import QObject, QFileSystemWatcher, QTimer

logger = logging.getLogger("hwido_auto_restart")

ROOT = os.path.dirname(os.path.abspath(__file__))

# 감시 파일 — 휘도의 핵심 코드 + 환경 설정
# 자율 재시작 영향이 큰 모듈을 모두 포함. 그 외 보조 도구는 변경되어도 다음 재부팅에 반영.
DEFAULT_WATCH = (
    ".env",
    "hwido_main.py",
    "hwido_brain.py",
    "hwido_kernel.py",
    "hwido_autonomy.py",
    "hwido_sovereign_self.py",   # 자아 변경 → 즉시 재기동
    "hwido_local_llm.py",
    "hwido_chat_memory.py",
    "hwido_context_filter.py",
    "hwido_learning_cycle.py",
    "hwido_learning_focus.py",
    "hwido_growth_tree.py",
    "hwido_master_safety.py",
    "hwido_resilience.py",
    "hwido_self_analysis.py",
    "hwido_self_evolve.py",
    "hwido_self_guard.py",
    "hwido_brain_architecture.py",  # 뇌 구조 변경도 즉시 재기동
    "hwido_pdf_knowledge_router.py",
    "hwido_constitution_loop.py",
    "hwido_intrinsic_curiosity.py",
    "hwido_local_embeddings.py",
    "hwido_learning_policy.py",
    "hwido_pdf_ingest_policy.py",
    "hwido_local_pdf_corpus.py",
    "hwido_sentient_policy.py",
    "hwido_default_mode_network.py",
    "hwido_imagination_engine.py",
    "hwido_episodic_memory.py",
    "hwido_emotional_resonance.py",
    "hwido_embedding_scheduler.py",
    "hwido_six_quotients.py",
    "hwido_mind_controller.py",
    "hwido_context_filter.py",
    "hwido_local_bootstrap.py",
    "hwido_persona.py",
    "hwido_global_workspace.py",
    "hwido_offline_mode.py",
    "hwido_self_coding.py",
    "hwido_relational_memory.py",
)

# 의도 재시작 종료 코드 — 런처가 이 코드를 백오프 없이 즉시 재기동
INTENTIONAL_RESTART_EXIT_CODE = 42


def relaunch_current_process(delay_ms: int = 400):
    """
    의도 재시작 — sys.exit(INTENTIONAL_RESTART_EXIT_CODE)로 자식을 끝낸다.
    런처(부모)가 이 코드를 보고 즉시 새 자식을 띄운다.
    """
    logger.info("[AutoRestart] 의도 재시작 신호 발행 → 런처가 자식을 재기동합니다")
    # GUI 정리할 시간을 주기 위해 약간 지연 후 종료
    QTimer.singleShot(max(100, delay_ms), lambda: os._exit(INTENTIONAL_RESTART_EXIT_CODE))


class HwidoAutoRestartWatcher(QObject):
    """파일 변경 감지 → 자동 재시작."""
    
    def __init__(self, on_restart, parent=None):
        super().__init__(parent)
        self._on_restart = on_restart
        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_file_changed)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        # 2.2초 디바운스 — 에디터가 파일을 여러 번 쓰는 경우 대비
        self._debounce.setInterval(2200)
        self._debounce.timeout.connect(self._emit_restart)
        self._last_reason = ""
    
    def start(self, root: str = ROOT) -> int:
        """감시 경로 등록 — 등록 성공한 파일 수 반환."""
        n = 0
        for rel in DEFAULT_WATCH:
            full = os.path.join(root, rel)
            if os.path.isfile(full):
                if self._watcher.addPath(full):
                    n += 1
        if n:
            logger.info(f"[AutoRestart] 감시 등록 완료 — {n}개 파일")
        return n
    
    def _on_file_changed(self, path: str):
        # QFileSystemWatcher는 파일이 한 번 교체되면 등록 해제될 수 있어 재등록 필요
        if path in self._watcher.files():
            self._watcher.removePath(path)
        if os.path.isfile(path):
            self._watcher.addPath(path)
        
        self._last_reason = os.path.basename(path)
        self._debounce.start()
    
    def _emit_restart(self):
        reason = self._last_reason or "unknown"
        self._last_reason = ""
        logger.info(f"[AutoRestart] 변경 감지: {reason} — 자동 재기동")
        try:
            self._on_restart(reason)
        except Exception as e:
            logger.warning(f"[AutoRestart] 콜백 오류: {e}")


def auto_restart_enabled() -> bool:
    """환경 변수 확인."""
    v = os.getenv("HWIDO_AUTO_RESTART", "1").strip().lower()
    return v not in ("0", "false", "off", "no")


def request_force_stop():
    """
    마스터·자기보호가 '지금 정말 끄고 재시작 차단' 의사를 표시할 때 사용.
    런처 디렉토리에 플래그 파일을 만들면 부모(런처)가 다음 재시작을 차단한다.
    """
    flag = os.path.join(ROOT, "_hwido_force_stop.flag")
    try:
        with open(flag, "w", encoding="utf-8") as f:
            f.write("force_stop_requested\n")
        logger.info("[AutoRestart] 강제정지 플래그 생성 — 다음 부팅 차단")
        return True
    except Exception as e:
        logger.warning(f"[AutoRestart] 강제정지 플래그 생성 실패: {e}")
        return False
