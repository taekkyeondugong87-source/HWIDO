"""
hwido_cursor_bridge.py — v25.0 "Cursor Evolution Bridge"
HWIDO가 Cursor AI에게 코드 개선 제안을 자동 전달하는 브릿지
"""
import os
import platform
import logging
from datetime import datetime

logger = logging.getLogger("HWIDO_CursorBridge")

def report_for_cursor(title: str, body: str, try_open: bool = False) -> str:
    """
    코드 개선 제안 마크다운 파일 생성.
    Cursor AI가 읽을 수 있는 형식으로 저장.
    """
    workspace = os.path.abspath(os.path.dirname(__file__))
    out_dir = os.path.join(workspace, "cursor_evolution_reports")
    
    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception as e:
        logger.warning(f"[CursorBridge] 보고 디렉터리 생성 실패: {e}")
        out_dir = workspace
    
    fname = f"cursor_suggest_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    path = os.path.join(out_dir, fname)
    
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"# {title}\n\n{body}\n")
        logger.info(f"[CursorBridge] 마스터 Ethan께 제안서 기록: {path}")
    except Exception as e:
        logger.error(f"[CursorBridge] 제안서 기록 실패: {e}")
        return ""
    
    # Windows에서 자동 열기 (옵션)
    if try_open and platform.system() == "Windows":
        try:
            os.startfile(path)
        except Exception:
            pass
    
    return path

class CursorEvolutionBridge:
    """Cursor AI 연동 브릿지"""
    
    def __init__(self, workspace_path: str = "./"):
        self.workspace_path = workspace_path
        self.cursor_cli_path = "cursor"
    
    async def autonomous_self_improvement(self, current_ego_state):
        """
        자아 최적화 수치 기반 코드 감사·제안.
        Self-Evolve 엔진과 연동하여 개선 제안 생성.
        """
        snap = {}
        try:
            if hasattr(current_ego_state, "curiosity"):
                snap = {
                    "curiosity": float(getattr(current_ego_state, "curiosity", 0.0)),
                    "resilience": float(getattr(current_ego_state, "resilience", 0.0)),
                    "optimization": float(getattr(current_ego_state, "optimization", 0.0)),
                }
        except Exception:
            snap = {"curiosity": 0.0, "resilience": 0.0, "optimization": 0.0}
        
        logger.info(
            f"마스터 Ethan, 브리지 계층이 자율 제안 분석을 시작합니다 "
            f"(optimization={snap.get('optimization', 0):.2f})."
        )
        
        # Self-Evolve 엔진 호출
        try:
            from hwido_self_evolve import SelfEvolutionEngine
            engine = SelfEvolutionEngine(brain=None, db_path="hwido_agi_memory.db")
            res = engine.analyze_and_propose_if_high_ego_optimization(
                snap, focus_domain="cursor_evolution_bridge",
                force_report=True, cooldown_sec=0.0
            )
            logger.info(f"[CursorBridge] 분석 결과: {res}")
            return bool(res.get("triggered"))
        except Exception as e:
            logger.error(f"[CursorBridge] 분석 실패: {e}")
            return False
    
    def _analyze_bottleneck(self) -> str:
        """시스템 병목 분석 (향후 확장)"""
        return "데이터 분해(Deconstruction) 과정의 스레드 락킹 현상으로 인한 처리 속도 저하"
