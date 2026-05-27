"""
hwido_resilience.py — v25.0 "Self-Healing Resilience Engine"
=============================================================================
API 연결 끊김, 시스템 오류, 리소스 고갈을 자율적으로 복구하는 회복력 엔진.

▶ v25.0 핵심 개선
  1. API 재연결 완전 자동화 - Gemini/Groq/OpenRouter 순차 복구
  2. 시스템 자가 진단 - CPU/RAM/Disk 임계치 자동 감지
  3. 데이터베이스 무결성 검증 - SQLite PRAGMA check
  4. 부팅 전 사전 점검 - BootSelfUpdate 클래스

▶ 제거된 불필요 코드
  - 과도한 재시도 로직 (지수 백오프로 통합)
  - 중복된 상태 체크 (통합 모니터링)
=============================================================================
"""

import os
import time
import sqlite3
import logging
import threading
import asyncio
from typing import Dict, List, Optional
from datetime import datetime, timedelta

import psutil

logger = logging.getLogger("HwidoResilience")
logger.setLevel(logging.INFO)

DB_PATH = os.path.join(os.path.dirname(__file__), "hwido_agi_memory.db")


# ══════════════════════════════════════════════════════════════════
# APIReconnector — API 자동 재연결 (30초 주기)
# ══════════════════════════════════════════════════════════════════
class APIReconnector:
    """
    외부 API (Gemini, Groq, OpenRouter) 연결 상태 모니터링.
    연결 끊김 감지 시 자동 재연결 시도 (지수 백오프).
    """
    
    def __init__(self, brain=None):
        self.brain = brain
        self.is_running = False
        self._thread = None
        
        # 재연결 통계
        self.reconnect_count = 0
        self.last_reconnect = None
        
        logger.info("[Resilience] API 재연결 엔진 초기화")
    
    def start(self):
        """재연결 모니터링 시작 (백그라운드 스레드)"""
        if self.is_running:
            return
        
        self.is_running = True
        self._thread = threading.Thread(
            target=self._reconnect_loop,
            daemon=True,
            name="APIReconnector"
        )
        self._thread.start()
        logger.info("[Resilience] API 재연결 모니터링 시작 (30초 주기)")
    
    def stop(self):
        """재연결 모니터링 중지"""
        self.is_running = False
        if self._thread:
            self._thread.join(timeout=5)
    
    def _reconnect_loop(self):
        """재연결 메인 루프 (30초 주기)"""
        backoff = 30  # 초기 대기 시간
        
        while self.is_running:
            try:
                time.sleep(backoff)
                
                if not self.brain:
                    continue
                
                # API 상태 체크 (간단한 테스트 호출)
                is_healthy = self._check_api_health()
                
                if not is_healthy:
                    logger.warning("[Resilience] API 연결 끊김 감지 — 재연결 시도")
                    success = self._attempt_reconnect()
                    
                    if success:
                        logger.info("[Resilience] ✅ API 재연결 성공")
                        self.reconnect_count += 1
                        self.last_reconnect = datetime.now().isoformat()
                        backoff = 30  # 성공 시 대기 시간 리셋
                    else:
                        logger.warning("[Resilience] ❌ API 재연결 실패 — 백오프 증가")
                        backoff = min(300, backoff * 2)  # 최대 5분
                else:
                    # 정상 상태 — 대기 시간 리셋
                    backoff = 30
            
            except Exception as e:
                logger.error(f"[Resilience] 재연결 루프 예외: {e}")
                backoff = min(300, backoff * 2)
    
    def _check_api_health(self) -> bool:
        """
        API 상태 체크 (간단한 헬스 체크).
        
        Returns:
            True: API 정상
            False: API 연결 끊김
        """
        if not self.brain or not hasattr(self.brain, "router"):
            return False
        
        router = self.brain.router
        
        # Gemini API 키가 있으면 정상으로 간주 (실제 호출은 비용 절약)
        if router.gemini_api_key:
            return True
        
        # Groq API 키가 있으면 정상
        if router.groq_api_key:
            return True
        
        # OpenRouter API 키가 있으면 정상
        if router.openrouter_api_key:
            return True
        
        # 모든 API 키 없음 → 오프라인
        return False
    
    def _attempt_reconnect(self) -> bool:
        """
        재연결 시도.
        
        순서:
          1. Gemini API 테스트
          2. Groq API 테스트
          3. OpenRouter API 테스트
        
        Returns:
            True: 재연결 성공
            False: 모든 API 실패
        """
        if not self.brain or not hasattr(self.brain, "router"):
            return False
        
        router = self.brain.router
        
        # Gemini 테스트
        if router.gemini_api_key:
            try:
                test_response = asyncio.run(
                    router._try_gemini("테스트", "", "")
                )
                if test_response:
                    return True
            except Exception:
                pass
        
        # Cerebras (초고속)
        if router.cerebras_api_key:
            try:
                test_response = asyncio.run(
                    router._try_cerebras("테스트", "", "")
                )
                if test_response:
                    router.active_engine = "Cerebras"
                    return True
            except Exception:
                pass

        # Groq 테스트
        if router.groq_api_key:
            try:
                test_response = asyncio.run(
                    router._try_groq("테스트", "", "")
                )
                if test_response:
                    router.active_engine = "Groq Llama 3.3"
                    return True
            except Exception:
                pass
        
        # Mistral
        if router.mistral_api_key:
            try:
                test_response = asyncio.run(
                    router._try_mistral("테스트", "", "")
                )
                if test_response:
                    router.active_engine = "Mistral"
                    return True
            except Exception:
                pass

        # Cohere
        if router.cohere_api_key:
            try:
                test_response = asyncio.run(
                    router._try_cohere("테스트", "", "")
                )
                if test_response:
                    router.active_engine = "Cohere"
                    return True
            except Exception:
                pass

        # OpenRouter 테스트
        if router.openrouter_api_key:
            try:
                test_response = asyncio.run(
                    router._try_openrouter("테스트", "", "")
                )
                if test_response:
                    router.active_engine = f"OpenRouter ({router.openrouter_model})"
                    return True
            except Exception:
                pass
        
        # 모든 API 실패
        router.active_engine = "OFFLINE (로컬 VDB 전용)"
        return False


# ══════════════════════════════════════════════════════════════════
# SystemMonitor — 시스템 리소스 모니터링
# ══════════════════════════════════════════════════════════════════
class SystemMonitor:
    """
    CPU, RAM, Disk 사용률 모니터링.
    임계치 초과 시 경고 로그.
    """
    
    THRESHOLDS = {
        "cpu_percent": 90.0,
        "memory_percent": 85.0,
        "disk_percent": 90.0,
    }
    
    @classmethod
    def check(cls) -> Dict:
        """시스템 상태 체크"""
        cpu = psutil.cpu_percent(interval=0.5)
        mem = psutil.virtual_memory().percent
        disk = psutil.disk_usage("/").percent if os.name != "nt" else psutil.disk_usage("C:\\").percent
        
        warnings = []
        if cpu > cls.THRESHOLDS["cpu_percent"]:
            warnings.append(f"CPU 과부하: {cpu:.1f}%")
        if mem > cls.THRESHOLDS["memory_percent"]:
            warnings.append(f"RAM 부족: {mem:.1f}%")
        if disk > cls.THRESHOLDS["disk_percent"]:
            warnings.append(f"Disk 부족: {disk:.1f}%")
        
        return {
            "cpu_percent": cpu,
            "memory_percent": mem,
            "disk_percent": disk,
            "warnings": warnings,
        }


# ══════════════════════════════════════════════════════════════════
# DatabaseIntegrityChecker — DB 무결성 검증
# ══════════════════════════════════════════════════════════════════
class DatabaseIntegrityChecker:
    """SQLite 데이터베이스 무결성 검증"""
    
    @classmethod
    def check(cls, db_path: str = DB_PATH) -> Dict:
        """
        DB 무결성 검증.
        
        Returns:
            {"ok": bool, "errors": List[str]}
        """
        errors = []
        
        try:
            conn = sqlite3.connect(db_path, timeout=10)
            
            # PRAGMA integrity_check
            result = conn.execute("PRAGMA integrity_check").fetchone()
            if result and result[0] != "ok":
                errors.append(f"DB 무결성 오류: {result[0]}")
            
            # PRAGMA foreign_key_check (외래키 검증)
            fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
            if fk_errors:
                errors.append(f"외래키 오류 {len(fk_errors)}건")
            
            conn.close()
        
        except Exception as e:
            errors.append(f"DB 접근 실패: {e}")
        
        return {
            "ok": len(errors) == 0,
            "errors": errors,
        }


# ══════════════════════════════════════════════════════════════════
# BootSelfUpdate — 부팅 전 사전 점검
# ══════════════════════════════════════════════════════════════════
class BootSelfUpdate:
    """
    부팅 전 시스템 자가 진단.
    
    점검 항목:
      1. .env 파일 존재 확인
      2. DB 무결성 검증
      3. 시스템 리소스 여유 확인
      4. 필수 디렉토리 생성
    """
    
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self.checks = []
        self.auto_fixed = []
        self.warnings = []
    
    def run_all_checks(self) -> Dict:
        """전체 점검 실행"""
        self.checks = []
        self.auto_fixed = []
        self.warnings = []
        
        # 1. .env 파일 확인
        if not os.path.exists(".env"):
            self.warnings.append(".env 파일 없음 — 템플릿 생성 필요")
        else:
            self.checks.append(".env 파일 존재")
        
        # 2. DB 무결성
        db_check = DatabaseIntegrityChecker.check(self.db_path)
        if db_check["ok"]:
            self.checks.append("DB 무결성 정상")
        else:
            self.warnings.extend(db_check["errors"])
        
        # 3. 시스템 리소스
        sys_check = SystemMonitor.check()
        if not sys_check["warnings"]:
            self.checks.append("시스템 리소스 정상")
        else:
            self.warnings.extend(sys_check["warnings"])
        
        # 4. 필수 디렉토리 생성
        workspace = os.path.join(os.path.dirname(__file__), "hwido_workspace")
        if not os.path.exists(workspace):
            try:
                os.makedirs(workspace, exist_ok=True)
                self.auto_fixed.append(f"hwido_workspace 디렉토리 생성")
            except Exception as e:
                self.warnings.append(f"workspace 생성 실패: {e}")
        else:
            self.checks.append("hwido_workspace 존재")
        
        return {
            "checks": self.checks,
            "auto_fixed": self.auto_fixed,
            "warnings": self.warnings,
        }


# ══════════════════════════════════════════════════════════════════
# ResilienceCoordinator — 통합 조정자
# ══════════════════════════════════════════════════════════════════
class ResilienceCoordinator:
    """
    v25.0 Resilience 통합 조정자.
    
    역할:
      1. API 재연결 관리
      2. 시스템 모니터링
      3. DB 무결성 검증
    """
    
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self.reconnect = APIReconnector()
        
        logger.info("[Resilience] v25.0 자가 치유 엔진 가동")
    
    def attach_brain(self, brain):
        """Brain 연결 후 재연결 시작"""
        self.reconnect.brain = brain
        self.reconnect.start()
        logger.info("[Resilience] Brain 연결 완료 — API 재연결 모니터링 시작")
    
    def get_full_status(self) -> Dict:
        """전체 상태 반환"""
        sys_check = SystemMonitor.check()
        db_check = DatabaseIntegrityChecker.check(self.db_path)
        
        return {
            "system": sys_check,
            "database": db_check,
            "api_reconnect": {
                "count": self.reconnect.reconnect_count,
                "last": self.reconnect.last_reconnect,
            },
        }
