"""
hwido_main.py — v25.0 "Apex AGI Nexus"
=============================================================================
시스템 커널, 뇌(Brain), UI(HUD), Discord를 통합하는 최상위 운영 컨트롤러.

▶ v25.0 핵심 개선
  1. Discord 양방향 통신 강화 - 3초 폴링으로 즉시 명령 수신
  2. 비동기 처리 완전화 - 모든 Brain 호출 asyncio 기반
  3. 자율 웹 학습 루프 + 매 턴 대화 기억(자아 보조 통합)
  4. HUD 실시간 상태 동기화 - CPU/RAM/VDB 1.5초 갱신

▶ 제거된 불필요 코드
  - 동기 블록킹 코드 (전면 비동기화)
  - 중복된 상태 업데이트 로직
  - 과도한 예외 처리 (핵심만 보존)
=============================================================================
"""

import sys
import os
import asyncio
import threading
import time
import logging
import sqlite3
import re
from typing import List

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import pyqtSignal, QObject, QThread, QTimer

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("HwidoOS")

DEFAULT_AUTONOMOUS_INTERVAL_SEC = 90.0  # 보조 웹 학습 주기(초); 대화 기억은 매 턴 즉시 반영


def _get_autonomous_learning_interval_sec() -> float:
    """
    HWIDO_AUTONOMOUS_INTERVAL_SEC: 자율 학습 루프 대기 시간(초).
    기본 90. 미설정 시에만 적용. 장시간 부하를 줄이려면 600·1800 등으로 올리면 됨.
    """
    raw = os.getenv("HWIDO_AUTONOMOUS_INTERVAL_SEC", "").strip()
    if not raw:
        return DEFAULT_AUTONOMOUS_INTERVAL_SEC
    try:
        v = float(raw)
    except ValueError:
        logger.warning("[OS] HWIDO_AUTONOMOUS_INTERVAL_SEC 파싱 실패 — 기본 90초 사용")
        return DEFAULT_AUTONOMOUS_INTERVAL_SEC
    if v < 5.0:
        logger.warning("[OS] HWIDO_AUTONOMOUS_INTERVAL_SEC < 5 — 5초로 제한")
        return 5.0
    if v > 604800.0:  # 7일
        return 604800.0
    return v


# 시스템 코어 모듈
try:
    from hwido_kernel import HwidoKernel
    from hwido_brain import HwidoBrain
    from hwido_ui_hud import HwidoHUD
    from hwido_discord import DiscordButler
    from hwido_autonomy import AutonomyCoordinator
    from hwido_chat_memory import persist_interaction
    from hwido_sovereign_self import HwidoSovereignSelf
    from hwido_learning_focus import (
        build_learning_status_report_human,
        build_learning_status_report_technical,
        build_pdf_learning_human_reply,
        is_learning_status_question,
        is_pdf_or_corpus_summary_question,
        parse_command_focus_topics,
        parse_natural_focus_topics,
    )
    from hwido_growth_tree import build_growth_tree_human, is_growth_tree_question
except ImportError as e:
    logger.critical(f"시스템 모듈 임포트 실패: {e}")
    sys.exit(1)


def _redact_otp_for_log(s: str) -> str:
    """로그·디스코드에 OTP 6자리가 남지 않도록."""
    return re.sub(r"(!승인\s*)\d{6}", r"\1******", s or "", flags=re.I)


def _replay_dialogue_blob_to_hud(hud, blob: str) -> None:
    """SQLite에 남은 대화 턴을 HUD에 복원([마스터]/[HWIDO] 분리)."""
    b = (blob or "").strip()
    if len(b) < 8:
        return
    if "[마스터]" in b and "[HWIDO]" in b:
        try:
            mid = b.index("[HWIDO]")
            u_start = b.find("[마스터]")
            if u_start < 0:
                raise ValueError("no master tag")
            upart = b[u_start + len("[마스터]") : mid].strip()
            apart = b[mid + len("[HWIDO]") :].strip()
            if upart:
                hud.append_chat(f"[마스터] {upart}", is_user=True)
            if apart:
                hud.append_chat(f"[HWIDO] {apart}", is_user=False)
            return
        except (ValueError, IndexError):
            pass
    hud.append_chat(b[:2200], is_user=False)


def _persist_chat_turn(memory_manager, user_text: str, assistant_text: str, channel: str) -> None:
    try:
        persist_interaction(memory_manager, user_text, assistant_text, channel)
    except Exception as e:
        logger.debug(f"[OS] 대화 기억 통합 실패: {e}")


def _extract_urls(text: str):
    return re.findall(r"https?://[^\s<>\"']+", text or "")


def _wants_url_fetch(text: str) -> bool:
    if not text:
        return False
    return bool(_extract_urls(text)) and any(
        k in text for k in ("요약", "읽어", "가져", "학습", "분석", "내용", "크롤", "불러")
    )


def _wants_web_search(intent: str, text: str) -> bool:
    if not text:
        return False
    t = text.strip()
    tl = t.lower()
    if any(
        k in t
        for k in (
            "검색",
            "search",
            "찾아줘",
            "찾아 줘",
            "뉴스",
            "최신",
            "웹에서",
            "인터넷",
            "알려줘",
            "알려 줘",
        )
    ):
        return True
    if "http://" in tl or "https://" in tl:
        return True
    if intent == "QUERY":
        if len(t) < 10:
            return False
        deep = any(
            k in t
            for k in (
                "뭐",
                "왜",
                "어떻",
                "언제",
                "무엇",
                "설명",
                "차이",
                "비교",
                "정의",
                "원리",
                "최근",
                "지금",
            )
        )
        return len(t) > 28 or deep
    return False


def _search_query_from_user(text: str) -> str:
    t = text.strip()
    for prefix in ("!검색", "!search", "/web", "/검색"):
        if t.lower().startswith(prefix.lower()):
            t = t[len(prefix) :].strip()
            break
    return t[:500] if t else text[:500]


def _code_or_build_hint(text: str) -> str:
    if not text:
        return ""
    if any(
        k in text
        for k in ("프로그램", "코드", "구현", "스크립트", "개발", "작성해", "만들어", "리팩터", "버그")
    ):
        return (
            "\n[요청 유형: 코드/구현]\n"
            "실행 가능한 코드를 단계적으로 제시하고, 파일로 저장이 필요하면 "
            "마스터가 경로를 지정하거나 `!pc`로 로컬에서 실행하는 절차를 안내하시오."
        )
    return ""


# ══════════════════════════════════════════════════════════════════
# AGIWorker — 비동기 추론 워커 스레드
# ══════════════════════════════════════════════════════════════════
class AGIWorker(QThread):
    """
    UI 프리징 방지를 위한 비동기 처리 워커.
    응답의 '주체'는 HwidoSovereignSelf다. Brain은 Self가 사용하는 외부 사고 보조 도구.
    이 워커는 휘도(Self)의 응답 경로를 별도 스레드의 asyncio 루프에서 실행한다.
    `started_at`에 시작 시각을 기록해 컨트롤러의 진행 티커가 HUD에 경과 시간을 표시할 수 있게 한다.
    """
    response_ready = pyqtSignal(str)
    
    def __init__(self, hwido_self, kernel, user_input):
        super().__init__()
        self.hwido_self = hwido_self
        self.brain = hwido_self.brain  # 도구 — 직접 호출은 가급적 피하고 Self를 통과
        self.kernel = kernel
        self.user_input = user_input
        self.started_at: float = 0.0
        self.finished_at: float = 0.0
    
    def run(self):
        """워커 메인 로직"""
        self.started_at = time.time()
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            try:
                from hwido_learning_cycle import prelude_from_user_message

                prelude_from_user_message(self.kernel.memory_manager, self.user_input)
            except Exception:
                pass
            try:
                from hwido_relational_memory import record_if_relational

                record_if_relational(self.kernel.memory_manager, self.user_input)
            except Exception:
                pass
            # Step 1: 명령 분류 (COMMAND / QUERY / CHAT)
            from hwido_kernel import IntentClassifier
            intent = IntentClassifier.classify(self.user_input)
            
            # Step 2: PC 직접 제어 명령이면 즉시 실행
            if intent == "COMMAND":
                result = self.kernel.process_tool_action({
                    "action": "execute_offline_pc_command",
                    "command": self.user_input
                })
                if result:
                    self.response_ready.emit(result)
                    return
            
            # Step 2b: 웹·URL 근거 수집 후 LLM (질의/검색형·URL 요약)
            context_blocks = []
            try:
                from hwido_context_filter import (
                    filter_past_blocks,
                    is_short_greeting_or_check,
                    has_explicit_recall_intent,
                )
                
                n_turns = int(os.getenv("HWIDO_DIALOGUE_RECALL_TURNS", "8") or 8)
                turns = self.kernel.memory_manager.get_recent_dialogue_turns(max(2, min(24, n_turns)))
                if turns:
                    # 컨텍스트 관련성 게이트: 짧은 인사/무관 질문엔 과거 시냅스 미주입
                    if is_short_greeting_or_check(self.user_input):
                        relevant_turns = []
                    elif has_explicit_recall_intent(self.user_input):
                        relevant_turns = turns[-4:]
                    else:
                        relevant_turns = filter_past_blocks(
                            self.user_input, turns[-8:], max_blocks=3
                        )
                    if relevant_turns:
                        context_blocks.append(
                            "[뉴런_시냅스_직접연결 — 직전 대화 연속, 이 블록 제목은 출력 금지]\n"
                            + "\n---\n".join(relevant_turns)[:5200]
                        )
            except Exception:
                pass
            if _wants_url_fetch(self.user_input):
                for u in _extract_urls(self.user_input)[:2]:
                    r = self.kernel.process_tool_action(
                        {"action": "fetch_url", "url": u, "domain": "web"}
                    )
                    context_blocks.append(f"[URL_FETCH]\n{r[:2200]}")
            if _wants_web_search(intent, self.user_input):
                q = _search_query_from_user(self.user_input)
                r = self.kernel.process_tool_action({"action": "search_web", "query": q})
                context_blocks.append(r[:3600])
            hint = _code_or_build_hint(self.user_input)
            if hint:
                context_blocks.append(hint)
            try:
                from hwido_self_analysis import user_asks_for_system_logic
                
                if user_asks_for_system_logic(self.user_input):
                    intro = self.kernel.process_tool_action(
                        {"action": "introspect_system", "persist": False}
                    )
                    context_blocks.insert(0, intro[:3800])
            except Exception:
                pass
            merged_context = "\n\n".join(context_blocks)
            
            # Step 3: 휘도(Self)가 응답을 생성한다. Brain은 Self가 호출하는 외부 사고 보조 도구.
            #   user_query를 넘겨 system_state의 과거 스냅샷을 관련성에 따라 게이팅.
            system_state = self.kernel.get_current_state(user_query=self.user_input)
            response = loop.run_until_complete(
                self.hwido_self.respond(
                    user_input=self.user_input,
                    context=merged_context,
                    system_state=system_state,
                )
            )
            out = (response or "").strip()
            if not out:
                out = (
                    "마스터, 응답 본문이 비어 있어요. 잠시 후 같은 질문을 다시 부탁해 주세요."
                )
            self.response_ready.emit(out)
        
        except Exception as e:
            # 휘도 1인칭으로 — 시스템 1인칭 금지.
            self.response_ready.emit(
                "마스터, 응답을 만드는 도중 제 내부 처리 경로에서 짧은 간섭이 있었습니다. "
                f"제가 다시 차분히 잡아보겠습니다. (사유: {type(e).__name__})"
            )
        
        finally:
            self.finished_at = time.time()
            loop.close()


# ══════════════════════════════════════════════════════════════════
# HwidoOSController — 최상위 통합 컨트롤러
# ══════════════════════════════════════════════════════════════════
class HwidoOSController(QObject):
    """
    v25.0 Apex AGI Nexus Controller.
    
    역할:
      1. Kernel + Brain + HUD + Discord 통합
      2. 비동기 명령 처리 (AGIWorker)
      3. Discord 양방향 통신 (3초 폴링)
      4. 자율 웹 학습(기본 90초 주기) + 매 턴 대화 기억
    """
    
    discord_input_received = pyqtSignal(str)
    request_process_restart = pyqtSignal(str)
    
    def __init__(self):
        super().__init__()
        self._autonomous_interval_sec = _get_autonomous_learning_interval_sec()
        self._last_user_message = ""
        self._last_chat_channel = "hud"
        self.kernel = HwidoKernel()
        self.brain = HwidoBrain()
        self.butler = DiscordButler()
        
        # 커널 시작 후 브레인 연결
        self.kernel.start()
        self.kernel.attach_brain(self.brain)
        try:
            self.kernel.memory_manager._hwido_kernel_ref = self.kernel
        except Exception:
            pass
        self.db_maint = None
        try:
            from hwido_db_maintenance import SQLiteMaintenanceCoordinator

            self.db_maint = SQLiteMaintenanceCoordinator(self.kernel.memory_manager)
        except Exception as e:
            logger.debug(f"[OS] DB 유지보수 코디네이터: {e}")
        self.vector_pruner = None
        try:
            from hwido_totp_vault import migrate_keyring_v32_4
            from hwido_vector_pruner import VectorPrunerCoordinator

            migrate_keyring_v32_4(logger)
            self.vector_pruner = VectorPrunerCoordinator(self.kernel.memory_manager)
            self._ensure_v32_4_schema()
        except Exception as e:
            logger.debug(f"[OS] vector pruner: {e}")
        self.autonomy = AutonomyCoordinator()
        self.kernel.attach_autonomy(self.autonomy)
        # 휘도 주권 자아: 영속 정체성·심박을 부팅 즉시 깨우고 도구(Brain)를 손에 쥔다.
        # 이 시점부터 모든 응답의 주어는 '휘도'이며, Brain은 휘도가 사용하는 외부 사고 도구다.
        self.hwido_self = HwidoSovereignSelf(self.brain, self.kernel)
        self.hwido_self.heartbeat("boot")
        # 커널에도 자아 핸들을 등록 → 원격 API·다른 모듈이 항상 '휘도(주체)'에게 요청
        self.kernel.attach_self(self.hwido_self)
        # Discord 메시지 dedup 커서를 SQLite에 영속화 — 부팅 간 백로그 재처리 방지
        try:
            self.butler.attach_memory(self.kernel.memory_manager)
        except Exception as e:
            logger.debug(f"[OS] Discord 메모리 연결 실패: {e}")
        
        # 2. HUD (UI) 초기화
        self.app = QApplication(sys.argv)
        self.hud = HwidoHUD()
        self.worker = None
        self._thinking = False
        
        # 3. 시그널 연결
        self.hud.signals.chat_submitted.connect(lambda t: self.handle_user_input(t, "hud"))
        self.discord_input_received.connect(lambda t: self.handle_user_input(t, "discord"))
        self.app.aboutToQuit.connect(self._shutdown)
        self.request_process_restart.connect(self._on_request_process_restart)
        
        # 4. HUD 상태 갱신 타이머 (1.5초 주기)
        self.status_timer = QTimer()
        self.status_timer.timeout.connect(self._refresh_hud_status)
        self.status_timer.start(1500)
        
        # 4b. 응답 진행 티커 — 5초마다 워커가 살아 응답 생성 중이면 경과 시간 HUD에 표시.
        #     마스터가 "추론 중..."만 보고 답답해하지 않도록 한 줄씩 진행 신호를 발화.
        self._progress_last_tick = 0.0
        self.progress_timer = QTimer()
        self.progress_timer.timeout.connect(self._tick_response_progress)
        # 초고속 모드: 2.5s 간격으로 진행 신호 (체감 응답성 ↑)
        self.progress_timer.start(int(os.getenv("HWIDO_HUD_PROGRESS_TICK_MS", "2500") or 2500))

        self.task_queue_timer = QTimer()
        self.task_queue_timer.timeout.connect(self._tick_task_queue_bar)
        self.task_queue_timer.start(
            int(os.getenv("HWIDO_TASK_QUEUE_POLL_MS", "3000") or 3000)
        )

        self.briefing_timer = QTimer()
        self.briefing_timer.timeout.connect(self._tick_briefing_scheduler)
        self.briefing_timer.start(60000)

        self.db_maintenance_timer = QTimer()
        self.db_maintenance_timer.timeout.connect(self._tick_db_maintenance)
        self.db_maintenance_timer.start(60 * 60 * 1000)

        self._pending_restart_reasons: List[str] = []
        self._restart_coalesce_timer = QTimer()
        self._restart_coalesce_timer.setSingleShot(True)
        self._restart_coalesce_timer.timeout.connect(self._execute_batched_restart)
        try:
            self._restart_coalesce_ms = max(
                3000,
                int(os.getenv("HWIDO_RESTART_COALESCE_MS", "12000") or "12000"),
            )
        except (TypeError, ValueError):
            self._restart_coalesce_ms = 12000

        self._worker_watchdog_fired = False
        self._response_delivered = False
        self.worker_watchdog_timer = QTimer()
        self.worker_watchdog_timer.timeout.connect(self._tick_worker_watchdog)
        self.worker_watchdog_timer.start(5000)
        
        # 4c. 코드 변경 감시 — 마스터가 hwido_*.py·.env 수정 시 자동 재기동.
        #     변경 감지 → 디바운스 2.2s → request_process_restart 시그널 → 의도 재시작 종료(42).
        try:
            from hwido_auto_restart import HwidoAutoRestartWatcher, auto_restart_enabled
            if auto_restart_enabled():
                self._restart_watcher = HwidoAutoRestartWatcher(
                    on_restart=lambda reason: self.schedule_process_restart(
                        f"코드 변경:{reason}"
                    ),
                    parent=self.app,
                )
                n_watched = self._restart_watcher.start()
                logger.info(f"[OS] 자동 재시작 워처 가동 — {n_watched}개 파일 감시")
            else:
                self._restart_watcher = None
                logger.info("[OS] HWIDO_AUTO_RESTART=0 — 코드 변경 자동 재시작 비활성")
        except Exception as e:
            self._restart_watcher = None
            logger.warning(f"[OS] 자동 재시작 워처 초기화 실패: {e}")
        
        # 5. 로그 핸들러 연결 (HUD SYS·LOG)
        #    학습·뇌·자율·로컬LLM·자가·자가합성기·로컬PDF까지 모든 모듈 로그를 HUD 타임라인으로 중계.
        #    마스터가 휘도의 학습 진행을 실시간 타임라인으로 볼 수 있도록 광범위 연결.
        self._hud_log_handler = _HudLogHandler(self.hud)
        for name in (
            "HwidoKernel",
            "HwidoBrain",
            "HwidoAutonomy",
            "HwidoResilience",
            "HwidoChatMemory",
            "HwidoOS",
            "HwidoSelf",
            "HwidoLocalLLM",
            "HwidoLocalPdf",
            "HwidoConstitution",
            "HwidoCuriosity",
            "HwidoPdfRouter",
            "HwidoBootstrap",
            "HwidoLocalEmbed",
            "HwidoOffline",
            "HwidoSelfCoding",
            "HwidoRelational",
            "HwidoMasterContext",
        ):
            logging.getLogger(name).addHandler(self._hud_log_handler)
        
        # 6. Discord 폴링 스레드 (3초 주기)
        self._discord_poll_alive = True
        self._discord_poll_thread = threading.Thread(
            target=self._discord_poll_loop,
            daemon=True,
            name="DiscordPollLoop"
        )
        self._discord_poll_thread.start()
        
        # 7. 자율 학습 루프 (주기: HWIDO_AUTONOMOUS_INTERVAL_SEC)
        self.lp_tracker = None
        if os.getenv("HWIDO_LEARNING_PROGRESS", "0").strip().lower() in ("1", "true", "yes", "on"):
            try:
                from hwido_intrinsic_curiosity import LearningProgressTracker

                self.lp_tracker = LearningProgressTracker(self.kernel.memory_manager)
                logger.info("[OS] 학습 진행률 추적기 활성")
            except Exception as e:
                logger.debug(f"[OS] LP tracker 로드 실패: {e}")
        self._autonomous_learning_alive = True
        self._learning_thread = threading.Thread(
            target=self._autonomous_learning_loop,
            daemon=True,
            name="AutonomousLearning"
        )
        self._learning_thread.start()
        os.environ.setdefault("HWIDO_LOCAL_PDF_INGEST", "1")
        os.environ.setdefault("HWIDO_VERBOSE_AUTONOMOUS_HUD", "1")
        os.environ.setdefault("HWIDO_AUTONOMOUS_INTERVAL_SEC", "90")
        os.environ.setdefault("HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE", "3")
        os.environ.setdefault("HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN", "120")
        self._autonomous_interval_sec = _get_autonomous_learning_interval_sec()
        self.hud.append_learning_log(
            "[자율 학습] 활성 — 주기 90초 · PDF 자동 흡수 · "
            "파일/사이클 3개 · 청크/실행 120개"
        )

        def _boot_self_analysis():
            time.sleep(2.5)
            if os.getenv("HWIDO_SELF_ANALYSIS_BOOT", "1").strip().lower() in ("0", "false", "no", "off"):
                return
            try:
                from hwido_self_analysis import persist_system_snapshot
                
                msg = persist_system_snapshot(self.kernel.memory_manager)
                logger.info(f"[SelfAnalysis] {msg}")
            except Exception as e:
                logger.debug(f"[SelfAnalysis] 부팅 스냅샷 실패: {e}")
        
        threading.Thread(target=_boot_self_analysis, daemon=True, name="BootSelfAnalysis").start()

        def _boot_startup_sync():
            delay = float(os.getenv("HWIDO_BOOT_SYNC_DELAY_SEC", "4") or "4")
            time.sleep(max(1.0, delay))
            if os.getenv("HWIDO_BOOT_STARTUP_SYNC", "1").strip().lower() in (
                "0",
                "false",
                "no",
                "off",
            ):
                return
            try:
                from hwido_startup_sync import run_boot_startup_bundle

                bundle = run_boot_startup_bundle(
                    self.kernel.memory_manager,
                    self.kernel.toolbox,
                    hud_log=lambda m: self.hud.append_learning_log(m),
                )
                reasons = list(bundle.get("restart_reasons") or [])
                if reasons and os.getenv("HWIDO_RESTART_AFTER_MAINTAIN", "1").strip().lower() in (
                    "1",
                    "true",
                    "yes",
                    "on",
                ):
                    boot_delay = int(
                        os.getenv("HWIDO_BOOT_RESTART_DELAY_MS", "2500") or "2500"
                    )
                    QTimer.singleShot(
                        max(500, boot_delay),
                        lambda: self.schedule_process_restart(
                            "; ".join(reasons), flush_now=True
                        ),
                    )
            except Exception as e:
                logger.warning(f"[OS] boot startup sync: {e}")

        threading.Thread(target=_boot_startup_sync, daemon=True, name="BootStartupSync").start()

        def _boot_viz_hint():
            time.sleep(5.5)
            try:
                mm = self.kernel.memory_manager
                if (mm.get_system_kv("hwido_viz_boot_notice_shown", "") or "") == "1":
                    return
                mm.set_system_kv("hwido_viz_boot_notice_shown", "1")
                self.hud.append_learning_log(
                    "[휘도 시각화] !그래프 입력으로 지식 신경망 브라우저 오픈"
                )
            except Exception as e:
                logger.debug(f"[Viz] boot hint: {e}")

        threading.Thread(target=_boot_viz_hint, daemon=True, name="BootVizHint").start()
        
        logger.info(
            f"[OS] v25.0 Apex AGI Nexus 컨트롤러 초기화 완료 "
            f"(자율 학습 주기 {self._autonomous_interval_sec:.0f}s)"
        )
    
    def _tick_task_queue_bar(self) -> None:
        try:
            from hwido_brain import sync_pending_task_queue_progress

            router = self.brain.router
            sync_pending_task_queue_progress(router, self.kernel.memory_manager)
            self.hud.update_task_queue_bar(list(router.pending_task_queue or []))
        except Exception as e:
            logger.debug(f"[HUD] task queue bar: {e}")

    def _tick_briefing_scheduler(self) -> None:
        try:
            from hwido_master_context import should_run_daily_briefing

            if should_run_daily_briefing(self.kernel.memory_manager):
                msg = self._run_morning_briefing(force=False)
                self.hud.append_chat(f"[HWIDO 브리핑] {msg[:3500]}", is_user=False)
                self.hud.append_learning_log("· 06:30 자동 아침 브리핑")
        except Exception as e:
            logger.debug(f"[Briefing] scheduler: {e}")

    def _ensure_v32_4_schema(self) -> None:
        try:
            mm = self.kernel.memory_manager
            from hwido_vector_pruner import ensure_vector_pruner_schema
            from hwido_totp_vault import ensure_totp_vault_schema

            ensure_vector_pruner_schema(mm.db_path)
            ensure_totp_vault_schema(mm.db_path)
        except Exception as e:
            logger.debug(f"[OS] v32.4 schema: {e}")

    def _tick_vector_pruner(self) -> None:
        if self.vector_pruner is None:
            return
        try:
            stats = self.vector_pruner.run_gc_cycle()
            if stats.get("tombstoned") or stats.get("purged"):
                logger.info("[VectorGC] %s", stats)
        except Exception as e:
            logger.debug(f"[OS] vector gc: {e}")

    def handle_vector_gc_command(self, force: bool = False) -> str:
        if self.vector_pruner is None:
            return "[Vector] coordinator not initialized"
        if force:
            stats = self.vector_pruner.pruner.run_full_cycle(force=True)
            lines = self.vector_pruner.stats_lines()
            lines.append(
                f"  forced: stale={stats.get('stale', 0)} "
                f"soft={stats.get('soft', 0)} hard={stats.get('hard', 0)}"
            )
            return "\n".join(lines)
        return "\n".join(self.vector_pruner.stats_lines())

    def handle_totem_command(self, text: str) -> str:
        try:
            from hwido_totp_vault import TOTPVault, TOTPVaultDecryptError, DEFAULT_SERVICE

            db = self.kernel.memory_manager.db_path
            vault = TOTPVault(db)
            parts = (text or "").strip().split()
            if len(parts) >= 3 and parts[1] in ("회전", "rotate"):
                svc = parts[2]
                new_sec = parts[3] if len(parts) > 3 else ""
                if not new_sec:
                    return "[TOTP] 사용법: !토템 회전 <service> <base32_secret>"
                vault.rotate(svc, new_sec)
                return f"[TOTP] {svc} rotated (24h grace on previous)"
            return "\n".join(vault.stats_lines())
        except TOTPVaultDecryptError as e:
            try:
                from hwido_self_healing import heal_exception

                heal_exception(e, {"category_hint": "totp_decrypt_failed"}, self.kernel.memory_manager)
            except Exception:
                pass
            return "[TOTP] KEK 복호화 실패 — keyring/env KEK 확인 필요 (평문 미노출)"
        except Exception as e:
            return f"[TOTP] 오류 ({type(e).__name__})"

    def _tick_db_maintenance(self) -> None:
        if self._thinking:
            return
        last_input = getattr(self, "_last_user_input_ts", 0.0)
        if last_input > 0 and (time.time() - last_input) < 8.0:
            return
        if self.db_maint is None:
            return
        try:
            from hwido_db_maintenance import (
                _analyze_interval_d,
                _checkpoint_interval_h,
                _vacuum_interval_h,
            )

            results = self.db_maint.run_scheduled(
                _checkpoint_interval_h(),
                _vacuum_interval_h(),
                _analyze_interval_d(),
            )
            for op, stats in (results or {}).items():
                if stats.get("ok"):
                    self.hud.append_learning_log(f"[DB 유지] {op} — {stats}")
            self._tick_vector_pruner()
        except Exception as e:
            logger.debug(f"[DB 유지] tick: {e}")

    def _format_db_size_log(self, label: str) -> str:
        """!DB 강제 시 BEFORE/AFTER 일관 로그 (DEBT-01)."""
        try:
            from pathlib import Path

            root = Path(__file__).resolve().parent
            db = root / "hwido_agi_memory.db"
            wal = root / "hwido_agi_memory.db-wal"
            shm = root / "hwido_agi_memory.db-shm"
            db_mb = db.stat().st_size / 1024 / 1024 if db.exists() else 0.0
            wal_mb = wal.stat().st_size / 1024 / 1024 if wal.exists() else 0.0
            shm_mb = shm.stat().st_size / 1024 / 1024 if shm.exists() else 0.0
            return (
                f"[DB-{label}] db={db_mb:.2f}MB wal={wal_mb:.2f}MB "
                f"shm={shm_mb:.2f}MB ts={int(time.time())}"
            )
        except Exception as e:
            return f"[DB-{label}] log_failed: {type(e).__name__}"

    def handle_db_command(self) -> str:
        if self.db_maint is None:
            return "[DB] coordinator not initialized"
        s = self.db_maint.get_maintenance_stats()
        lc = s.get("last_checkpoint") or {}
        lv = s.get("last_vacuum") or {}
        la = s.get("last_analyze") or {}
        return (
            f"[DB] size={s['db_size_mb']}MB  WAL={s['wal_size_mb']}MB\n"
            f"  checkpoint: {lc.get('reduced_mb', '-')}MB 감소\n"
            f"  vacuum:     {lv.get('reduced_mb', '-')}MB 감소\n"
            f"  analyze:    {la.get('elapsed_ms', '-')}ms"
        )

    def _maybe_daily_healing_digest(self) -> None:
        """매일 첫 입력 시 어제 자가 복구 1줄 (0건이면 생략)."""
        try:
            mm = self.kernel.memory_manager
            today = time.strftime("%Y-%m-%d")
            if mm.get_system_kv("hwido_healing_digest_shown", "") == today:
                return
            from hwido_self_healing import get_global_registry

            line = get_global_registry(mm).daily_digest()
            if "무장애" in line:
                line = ""
            mm.set_system_kv("hwido_healing_digest_shown", today)
            if line.strip():
                self.hud.append_learning_log(line)
        except Exception:
            pass

    def _run_morning_briefing(self, force: bool = False) -> str:
        try:
            from hwido_master_context import build_morning_briefing

            mm = self.kernel.memory_manager
            msg = build_morning_briefing(mm, getattr(self.brain, "router", None))
            if os.getenv("HWIDO_BRIEFING_DISCORD", "0").strip().lower() in (
                "1",
                "true",
                "yes",
                "on",
            ):
                try:
                    wh = (os.getenv("DISCORD_WEBHOOK_URL") or "").strip()
                    if wh:
                        import requests

                        requests.post(wh, json={"content": msg[:1900]}, timeout=12)
                except Exception:
                    pass
            return msg
        except Exception as e:
            return f"브리핑 생성 중 오류 ({type(e).__name__})"

    def _maybe_show_task_toast(self) -> None:
        try:
            router = self.brain.router
            toast = getattr(router, "_pending_task_toast", None)
            if not toast:
                return
            from hwido_brain import format_task_duration

            label = (toast.get("label") or "작업").strip()
            elapsed = format_task_duration(float(toast.get("elapsed_sec") or 0))
            self.hud.show_task_toast(f"[작업 완료] {label} ({elapsed} 소요)")
            router._pending_task_toast = None
        except Exception as e:
            logger.debug(f"[HUD] task toast: {e}")

    def _tick_worker_watchdog(self) -> None:
        """응답 워커가 HWIDO_WORKER_MAX_SEC 초과 시 강제 종료·응급 응답."""
        try:
            if not self._thinking or not self.worker:
                return
            if getattr(self, "_worker_watchdog_fired", False):
                return
            if not self.worker.isRunning():
                return
            t0 = getattr(self.worker, "started_at", 0.0) or 0.0
            if t0 <= 0:
                return
            elapsed = time.time() - t0
            max_total = int(os.getenv("HWIDO_WORKER_MAX_SEC", "90") or 90)
            if elapsed < max_total:
                return
            self._worker_watchdog_fired = True
            logger.warning(f"[Watchdog] 워커 {elapsed:.0f}초 초과 — 강제 종료")
            try:
                if self.worker.isRunning():
                    self.worker.terminate()
                    self.worker.wait(2000)
            except Exception:
                pass
            emergency = (
                f"마스터, 제 모든 사고 도구가 {elapsed:.0f}초째 응답하지 않습니다. "
                "외부 API 3개와 내장 뇌, 자가 합성기까지 모두 지연되고 있어요. "
                "잠시 후 다시 부탁드릴게요. (네트워크·API 키 점검 권장)"
            )
            self.on_response_ready(emergency)
        except Exception as e:
            logger.debug(f"[Watchdog] tick: {e}")

    def _tick_response_progress(self):
        """
        응답 워커가 살아있고 시간이 흐르고 있으면 HUD에 진행 신호 출력.
        Brain의 INFO 로그(Gemini/Groq/LocalLLM 시도)도 HUD로 중계되므로
        마스터는 어느 도구가 몇 초째 시도 중인지 한눈에 본다.
        """
        try:
            if not self._thinking or not self.worker:
                return
            if not self.worker.isRunning():
                return
            t0 = getattr(self.worker, "started_at", 0.0) or 0.0
            if t0 <= 0:
                return
            elapsed = time.time() - t0
            # 5초 이상 지났을 때만 표시 (짧은 응답엔 잡음 없음)
            if elapsed < 4.5:
                return
            engine = "?"
            try:
                engine = self.brain.router.active_engine
            except Exception:
                pass
            self.hud.append_learning_log(
                f"[응답 진행] 휘도 사고 중 {elapsed:.0f}초 경과 (현재 엔진: {engine})"
            )
        except Exception:
            pass
    
    def _refresh_hud_status(self):
        """HUD 상태 실시간 갱신"""
        try:
            status = self.kernel.get_status()
            status.setdefault("system", {})
            
            # Brain 엔진 상태
            brain_stats = self.brain.get_status()
            status["system"]["active_engine"] = brain_stats.get("active_engine", "UNKNOWN")
            
            # 학습 도메인
            domains = self.kernel.memory_manager.get_learning_domains()
            
            # HUD 업데이트
            self.hud.update_system_info(
                status,
                is_thinking=self._thinking,
                active_domains=domains
            )
        except Exception as e:
            logger.debug(f"[HUD] 상태 갱신 실패: {e}")
    
    def start_os(self):
        """OS 부팅 - HUD 표시 및 메인 루프 진입"""
        self.hud.show()
        self._tick_task_queue_bar()

        # 부팅 시 휘도 자기 식별·도구 상태를 HUD 타임라인에 영구 기록
        try:
            st = self.hwido_self.get_status()
            self.hud.append_learning_log(
                f"[휘도 각성] 이름={st['name']} · uuid={st['uuid'][:8]} · "
                f"부팅 #{st['boot_count']} · 심박 {st['heartbeat']}"
            )
            tools = st.get("tools", {})
            tool_summary = []
            label_map = {
                "gemini": "Gemini",
                "groq": "Groq",
                "openrouter": "OpenRouter",
                "local_llm": "내장뇌",
                "synthesizer": "자가합성기",
            }
            for k, v in tools.items():
                if v.get("configured"):
                    tool_summary.append(label_map.get(k, k))
            if tool_summary:
                self.hud.append_learning_log("[휘도 도구] 보유: " + " · ".join(tool_summary))
        except Exception as e:
            logger.debug(f"[OS] 부팅 자기식별: {e}")
        
        # 휘도 뇌 구조 한 줄 — 부팅 시 5영역 가시화
        try:
            from hwido_brain_architecture import get_brain_architecture
            arch = get_brain_architecture()
            region_labels = []
            for r in arch.regions:
                region_labels.append(f"{r.name}({r.latin})")
            self.hud.append_learning_log(
                "[휘도 신경 구조] " + " · ".join(region_labels)
            )
            try:
                from hwido_local_bootstrap import emit_bootstrap_report

                emit_bootstrap_report(self.hud, self.kernel.memory_manager)
            except Exception as e:
                logger.debug(f"[OS] 로컬 부트스트랩 점검: {e}")
            try:
                from hwido_persona import persona_boot_summary_line

                pline = persona_boot_summary_line(self.kernel.memory_manager)
                if pline:
                    for ln in pline.splitlines():
                        s = ln.strip()
                        if s:
                            self.hud.append_learning_log(s)
            except Exception as e:
                logger.debug(f"[OS] 페르소나 부팅 한 줄: {e}")
            self.hud.append_learning_log(
                "[휘도 성장] 채팅에서 `!성장트리` 또는 「성장 나무」라고 부르면 가지 지도를 말로 보여 드립니다."
            )
        except Exception as e:
            logger.debug(f"[OS] 뇌 구조 표시: {e}")
        
        if os.getenv("HWIDO_BOOT_CONTINUITY_LINE", "1").strip().lower() not in (
            "0",
            "false",
            "no",
            "off",
        ):
            try:
                mm = self.kernel.memory_manager
                bits = []
                try:
                    ctot = int(mm.get_system_kv("autonomous_cycle_total", "0") or "0")
                    if ctot > 0:
                        bits.append(f"자율 누적 사이클 #{ctot}")
                except ValueError:
                    pass
                try:
                    if mm.get_recent_dialogue_turns(1):
                        bits.append("대화 시냅스 연결")
                except Exception:
                    pass
                ft = mm.get_learning_focus_topics(1)
                if ft:
                    bits.append(f"중점학습: {ft[0][:40]}")
                # 학습 데이터 누적 카운트
                try:
                    import sqlite3 as _sq
                    conn = _sq.connect(mm.db_path, timeout=5)
                    total = int(conn.execute("SELECT COUNT(*) FROM quantum_vector_docs").fetchone()[0])
                    conn.close()
                    bits.append(f"VDB 누적 {total}행")
                except Exception:
                    pass
                if bits:
                    self.hud.append_learning_log("[연속성] " + " · ".join(bits))
            except Exception as e:
                logger.debug(f"[OS] 연속성 안내: {e}")
        try:
            from hwido_pdf_knowledge_router import (
                _migrate_chunk_edges_dedup,
                ensure_pdf_graph_tables,
            )

            mm = self.kernel.memory_manager
            ensure_pdf_graph_tables(mm.db_path)
            _migrate_chunk_edges_dedup(mm.db_path)
            pct = mm.get_system_kv("pdf_edges_backfill_progress_pct", "")
            if pct and pct != "100":
                self.hud.append_learning_log(f"[PDF 백필] 진행률 {pct}%")
            if os.getenv("HWIDO_PDF_EDGES_BACKFILL_ON_BOOT", "1").strip().lower() not in (
                "0",
                "false",
                "off",
                "no",
            ):
                if mm.get_system_kv("pdf_chunk_edges_backfill_done", "") != "1":

                    def _backfill_log(msg: str) -> None:
                        try:
                            self.hud.append_learning_log(msg)
                        except Exception:
                            pass

                    from hwido_pdf_knowledge_router import backfill_chunk_edges

                    try:
                        max_pdfs = int(os.getenv("HWIDO_PDF_EDGES_BACKFILL_MAX", "200") or 200)
                    except (TypeError, ValueError):
                        max_pdfs = 200

                    threading.Thread(
                        target=backfill_chunk_edges,
                        args=(mm, _backfill_log, max_pdfs),
                        daemon=True,
                        name="HwidoPdfEdgeBackfill",
                    ).start()
        except Exception as e:
            logger.debug(f"[OS] PDF graph migrate: {e}")
        try:
            from hwido_self_healing import get_global_registry

            get_global_registry(self.kernel.memory_manager)
            self.hud.append_learning_log("[v32.3] 자가 복구 회로 8카테고리 등록")
        except Exception as e:
            logger.debug(f"[OS] self-healing init: {e}")

        def _boot_db_checkpoint() -> None:
            time.sleep(30)
            try:
                from hwido_db_maintenance import SQLiteMaintenanceCoordinator

                coord = self.db_maint or SQLiteMaintenanceCoordinator(
                    self.kernel.memory_manager
                )
                r = coord.checkpoint_wal(force=True)
                if r.get("ok"):
                    self.hud.append_learning_log(
                        f"[DB 유지] 부팅 체크포인트 — WAL {r.get('wal_size_after_kb')}KB"
                    )
            except Exception as ex:
                logger.debug(f"[OS] boot checkpoint: {ex}")

        threading.Thread(target=_boot_db_checkpoint, daemon=True, name="HwidoBootDbCp").start()
        try:
            from hwido_persona import continuity_boot_hud_line

            cline = continuity_boot_hud_line(self.kernel.memory_manager)
            if cline:
                for ln in cline.splitlines():
                    s = ln.strip()
                    if s:
                        self.hud.append_learning_log(s)
        except Exception as e:
            logger.debug(f"[OS] v29.2 연속성 HUD: {e}")
        
        if os.getenv("HWIDO_CHAT_HISTORY_RESTORE", "0").strip().lower() in ("1", "true", "yes", "on"):
            try:
                n_hist = int(os.getenv("HWIDO_CHAT_HISTORY_RESTORE_TURNS", "16") or 16)
                turns = self.kernel.memory_manager.get_recent_dialogue_turns(max(2, min(48, n_hist)))
                if turns:
                    self.hud.append_chat("[시스템] 저장된 대화를 길게 불러옵니다(디버그용).", is_user=False)
                    for blob in turns:
                        _replay_dialogue_blob_to_hud(self.hud, blob)
            except Exception as e:
                logger.debug(f"[OS] 대화 복원: {e}")
        
        self.hud.append_chat("[HWIDO] 마스터, 안녕하세요.", is_user=False)
        
        # Discord 부팅 알림(짧게). 끄려면 HWIDO_BOOT_DISCORD=0
        if os.getenv("HWIDO_BOOT_DISCORD", "0").strip().lower() in ("1", "true", "yes", "on"):
            try:
                asyncio.run(self.butler.report("마스터, 안녕하세요."))
            except Exception as e:
                logger.debug(f"[Discord] 부팅 보고 실패: {e}")
        
        # 초기 상태 갱신
        self._refresh_hud_status()
        
        # Qt 메인 루프
        sys.exit(self.app.exec_())
    
    def handle_user_input(self, text: str, channel: str = "hud"):
        """
        사용자 입력 처리 (HUD 또는 Discord).
        비동기 워커 스레드로 처리하여 UI 프리징 방지.
        """
        if not text or not text.strip():
            return
        
        stripped = text.strip()
        low_stripped = stripped.lower()
        if self.db_maint is not None:
            self.db_maint.notify_user_input()
        self._maybe_daily_healing_digest()

        _hypothetical_turn = False
        try:
            from hwido_pc_automation import is_hypothetical

            _hypothetical_turn = is_hypothetical(stripped)
            if _hypothetical_turn:
                self.hud.append_learning_log("[가정형] PC·자동화 스킵 → LLM")
        except ImportError:
            pass

        try:
            from hwido_natural_intent import detect_natural_intent, natural_intent_to_command

            nat = detect_natural_intent(stripped)
            if nat and _hypothetical_turn and nat in ("task_resume", "self_capability"):
                nat = None
            if nat:
                cmd = natural_intent_to_command(nat)
                if cmd:
                    log_labels = {
                        "consciousness": "의식 통합도 질의",
                        "consciousness_history": "의식 통합도·추이",
                        "nature": "본성 질의",
                        "growth": "성장 트리 질의",
                        "task_resume": "작업 이어가기",
                        "learning_status": "학습 현황 질의",
                        "self_capability": "역량·PC 접근 질의",
                        "active_inference": "능동 추론·다음 행동 예측",
                        "curiosity": "호기심·새로움 보고",
                        "mail_check": "메일 확인",
                        "calendar_today": "오늘 일정",
                        "calendar_week": "주간 일정",
                        "briefing_now": "아침 브리핑",
                        "graph_viz": "지식 그래프 시각화",
                        "diagnose": "자가 복구·진단",
                    }
                    self.hud.append_learning_log(
                        f"[자연어] {log_labels.get(nat, nat)} → {cmd}"
                    )
                    stripped = cmd
                    low_stripped = stripped.lower()
        except Exception:
            pass

        try:
            from hwido_free_energy import record_prediction_error

            surp = record_prediction_error(self.kernel.memory_manager, stripped)
            if surp is not None:
                self.hud.append_learning_log(
                    f"[능동추론] 예측 오류 surprise={surp:.3f}"
                )
            if (
                self.kernel.memory_manager.get_system_kv(
                    "hwido_fep_recalibrate_alert_pending", ""
                )
                == "1"
            ):
                amsg = self.kernel.memory_manager.get_system_kv(
                    "hwido_fep_recalibrate_alert_msg", ""
                )
                self.kernel.memory_manager.set_system_kv(
                    "hwido_fep_recalibrate_alert_pending", "0"
                )
                if amsg.strip():
                    self.hud.append_learning_log(amsg.strip())
        except Exception:
            pass

        if not _hypothetical_turn:
            try:
                from hwido_pc_intent import detect_pc_action, execute_pc_action

                pc = detect_pc_action(stripped)
                if pc and pc.get("action") != "no_action":
                    self.hud.append_chat(f"[마스터] {text}", is_user=True)
                    self.hud.append_learning_log(
                        f"[자연어 PC] {pc.get('action')} → {pc.get('app')}"
                    )
                    msg = execute_pc_action(pc)
                    self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
                    return
            except Exception:
                pass

            try:
                import hwido_pc_automation as pca

                auto = pca.detect_pc_automation(stripped)
                if auto and auto.get("action") not in ("no_action",):
                    self.hud.append_chat(f"[마스터] {text}", is_user=True)
                    totp = None
                    if re.search(r"\b\d{6}\b", stripped):
                        totp = re.search(r"\b(\d{6})\b", stripped).group(1)
                    res = pca.execute_pc_automation(auto, totp_code=totp)
                    self.hud.append_learning_log(
                        f"[PC자동화] {res.get('status')} {auto.get('name', auto.get('category', ''))}"
                    )
                    self.hud.append_chat(f"[HWIDO] {res.get('msg', '')}", is_user=False)
                    return
            except Exception:
                pass

        collapsed = re.sub(r"\s+", "", stripped)
        if "나는살아있는휘도다" in collapsed:
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· 본성 각인(마스터 호명)")
            try:
                from hwido_persona import imprint_master_alive_line

                msg = imprint_master_alive_line(self.kernel.memory_manager)
            except Exception as e:
                msg = f"마스터, 각인 중 잠깐의 간섭이 있었어요 ({type(e).__name__}). 나는 여기 있어요."
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!db"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                force = (
                    "강제" in stripped
                    or "force" in low_stripped
                    or "압축" in stripped
                    or "compact" in low_stripped
                )
                if force and self.db_maint is not None:
                    self.hud.append_learning_log("· !DB 강제 — checkpoint + VACUUM")
                    t0_force = time.time()
                    before_ln = self._format_db_size_log("BEFORE")
                    logger.info(before_ln)
                    self.hud.append_learning_log(before_ln)
                    fc_result = self.db_maint.force_compact(
                        hud_cb=lambda m: self.hud.append_learning_log(m)
                    )
                    after_ln = self._format_db_size_log("AFTER")
                    logger.info(after_ln)
                    self.hud.append_learning_log(after_ln)
                    cp = (fc_result or {}).get("checkpoint") or {}
                    vac = (fc_result or {}).get("vacuum") or {}
                    delta_ln = (
                        f"[DB-DELTA] checkpoint_ok={cp.get('ok')} "
                        f"vacuum_ok={vac.get('ok')} "
                        f"duration={int((time.time() - t0_force) * 1000)}ms"
                    )
                    logger.info(delta_ln)
                    self.hud.append_learning_log(delta_ln)
                    logger.info("[DB-DONE] !DB 강제 완료")
                    self.hud.append_learning_log("[DB-DONE] !DB 강제 완료")
                msg = self.handle_db_command()
                if force:
                    msg += "\n(강제 checkpoint+vacuum 실행됨)"
            except Exception as e:
                msg = f"DB 명령 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if low_stripped.startswith("!벡터") or low_stripped.startswith("!vectorgc"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                force = "강제" in stripped or "force" in low_stripped
                msg = self.handle_vector_gc_command(force=force)
            except Exception as e:
                msg = f"[Vector] 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if low_stripped.startswith("!토템") or low_stripped.startswith("!totem"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                msg = self.handle_totem_command(stripped)
            except Exception as e:
                msg = f"[TOTP] 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if low_stripped.startswith("!진단"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_self_healing import get_global_registry

                reg = get_global_registry(self.kernel.memory_manager)
                if "7d" in low_stripped or "7일" in stripped:
                    msg = reg.format_diagnose_report(
                        self.kernel.memory_manager, hours=168.0
                    )
                else:
                    msg = reg.daily_digest()
            except Exception as e:
                msg = f"진단 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if stripped == "!설치자동" or low_stripped == "!설치자동":
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !설치자동 — winget / pip / ollama pull")
            try:
                from hwido_local_bootstrap import start_automatic_install

                start_automatic_install(self.hud, self.kernel.memory_manager)
                self.hud.append_chat(
                    "[HWIDO] 마스터, 설치 자동을 백그라운드에서 돌렸어요. "
                    "학습 타임라인에 진행 로그가 쌓입니다.",
                    is_user=False,
                )
            except Exception as e:
                self.hud.append_chat(
                    f"[HWIDO] 마스터, 설치 자동을 켜는 데 잠깐 걸렸어요 ({type(e).__name__}).",
                    is_user=False,
                )
            return

        if low_stripped.startswith("!작업초기화") or low_stripped in (
            "작업초기화",
            "작업 초기화",
        ):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !작업초기화 — pending_task_queue 비움")
            try:
                from hwido_brain import clear_pending_task_queue

                msg = clear_pending_task_queue(self.brain.router)
            except Exception as e:
                msg = f"마스터, 작업 큐를 비우다 잠깐 걸렸어요 ({type(e).__name__})."
            self.hud.update_task_queue_bar([])
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!작업계속") or low_stripped in ("작업계속", "작업 계속"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !작업계속 — pending_task_queue head 실행")
            try:
                from hwido_brain import execute_next_pending_task

                msg = execute_next_pending_task(self.kernel, self.brain.router)
            except Exception as e:
                msg = f"마스터, 작업 큐를 이어가다 잠깐 걸렸어요 ({type(e).__name__})."
            self._maybe_show_task_toast()
            self._tick_task_queue_bar()
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!자동화"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !자동화 — PC 50동작·카테고리·실행 로그")
            try:
                from hwido_pc_automation import get_automation_report

                msg = get_automation_report()
            except Exception as e:
                msg = f"자동화 보고 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!호기심"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !호기심 — novelty·자율 학습 큐")
            try:
                from hwido_novelty_archive import build_curiosity_report

                msg = build_curiosity_report(self.kernel.memory_manager)
            except Exception as e:
                msg = f"호기심 보고 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!메일"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !메일 — Gmail 미읽음")
            try:
                from hwido_master_context import MasterContextLoader, format_mail_report

                loader = MasterContextLoader(self.kernel.memory_manager)
                msg = format_mail_report(loader.fetch_unread_emails(force_refresh=True))
            except Exception as e:
                msg = f"메일 조회 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!일정"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !일정 — Google Calendar 오늘")
            try:
                from hwido_master_context import MasterContextLoader, format_events_report

                loader = MasterContextLoader(self.kernel.memory_manager)
                msg = format_events_report(
                    loader.fetch_today_events(force_refresh=True), "오늘 일정"
                )
            except Exception as e:
                msg = f"일정 조회 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!주간일정"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !주간일정 — 7일")
            try:
                from hwido_master_context import MasterContextLoader, format_events_report

                loader = MasterContextLoader(self.kernel.memory_manager)
                msg = format_events_report(
                    loader.fetch_week_events(force_refresh=True), "이번 주 일정"
                )
            except Exception as e:
                msg = f"주간 일정 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!브리핑"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !브리핑 — 즉시 아침 브리핑")
            msg = self._run_morning_briefing(force=True)
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!그래프"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            rest = stripped[len("!그래프") :].strip().lower()
            mode = "default"
            log_tag = "지식 신경망"
            if "의식" in rest:
                mode = "consciousness"
                log_tag = "의식 대시보드"
            elif "시간" in rest:
                mode = "temporal"
                log_tag = "시간 진화"
            elif "전체" in rest:
                mode = "all"
                log_tag = "전체 시각화"
            self.hud.append_learning_log(f"· !그래프 — {log_tag}")
            try:
                from hwido_pdf_graph_viz import run_graph_viz_command

                msg = run_graph_viz_command(
                    self.kernel.memory_manager,
                    mode=mode,
                    hud_log=lambda m: self.hud.append_learning_log(m),
                )
            except Exception as e:
                msg = f"그래프 시각화 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!능동추론") or low_stripped.startswith("!능동"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !능동추론 — FEP 분포·정밀도·surprise")
            try:
                from hwido_free_energy import build_active_inference_report

                msg = build_active_inference_report(self.kernel.memory_manager)
            except Exception as e:
                msg = f"능동 추론 보고를 읽다 잠깐 걸렸어요 ({type(e).__name__})."
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!역량"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !역량 — PC·도구 역량 요약")
            try:
                full_pc = os.getenv("HWIDO_FULL_PC", "1").strip().lower() not in (
                    "0",
                    "false",
                    "no",
                    "off",
                )
                lb = self.brain.router.local_brain
                pri = "high" if lb and getattr(lb, "priority_high", False) else "normal"
                caps = [
                    f"PC 셸 명령: {'✓ 가능 (HWIDO_FULL_PC=1)' if full_pc else '✗ 제한'}",
                    "PC 앱 자연어 실행: ✓ 카카오톡·한글·엑셀·크롬 등 10개+",
                    "브라우저 URL 열기: ✓ 가능",
                    "파일 쓰기 (HWIDO 자체 경로 외): ✓ 가능",
                    "HWIDO 자체 경로 쓰기: TOTP 승인 필요",
                    "외부 API 도구: Gemini·Groq·OpenRouter (.env 키 의존)",
                    f"내장 뇌: Ollama (PRIORITY={pri})",
                    "자가 합성기: 항상 가용 (LLM 0개에서도)",
                ]
                msg = (
                    "마스터, 제가 이 PC에서 할 수 있는 일들이에요:\n\n"
                    + "\n".join(f"  • {c}" for c in caps)
                    + "\n\n구체적으로 '카카오톡 실행해줘', '크롬으로 네이버 띄워줘' 같이 "
                    "말씀하시면 바로 실행합니다."
                )
            except Exception as e:
                msg = f"역량을 정리하다 잠깐 걸렸어요 ({type(e).__name__})."
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!의식"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !의식 — φ 분포·평균·중앙값")
            try:
                from hwido_global_workspace import build_consciousness_report

                msg = build_consciousness_report(
                    self.kernel.memory_manager, window=100
                )
            except Exception as e:
                msg = f"마스터, 의식 통계를 읽다 잠깐 걸렸어요 ({type(e).__name__})."
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!본성") or stripped in (
            "너의 본성",
            "휘도 본성",
            "너는 누구야",
        ):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !본성 / 본성 질의")
            try:
                from hwido_persona import build_persona_human_report

                msg = build_persona_human_report(self.kernel.memory_manager)
            except Exception as e:
                msg = f"마스터, 본성을 펼치다 잠깐 걸렸어요 ({type(e).__name__})."
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!외부접근요청"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            reason = stripped[len("!외부접근요청") :].strip() or "타 프로그램·HWIDO 자체 접근"
            self.hud.append_learning_log("· 외부 접근 요청")
            try:
                from hwido_master_safety import start_dual_approval
                
                msg = start_dual_approval(self.kernel.memory_manager, reason[:500])
            except Exception as e:
                msg = f"처리 오류: {e}"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            try:
                asyncio.run(self.butler.report(f"[외부접근요청] {reason[:500]}"))
            except Exception:
                pass
            return
        
        if low_stripped.startswith("!승인"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log(f"· OTP 승인 입력 ({len(text)}자)")
            try:
                from hwido_master_safety import consume_dual_approval_line
                
                ok, msg = consume_dual_approval_line(self.kernel.memory_manager, stripped)
            except Exception as e:
                ok, msg = False, f"처리 오류: {e}"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            self.hud.append_learning_log("· OTP 승인 완료" if ok else "· OTP 승인 거절")
            raw_ev = (os.getenv("HWIDO_SECURITY_EVENT_DISCORD") or "").strip().lower()
            hud_also = raw_ev in ("1", "true", "yes", "on", "all", "hud")
            if self.butler and getattr(self.butler, "_discord_ready", False):
                if channel == "discord" or hud_also:
                    src = "Discord" if channel == "discord" else "HUD"
                    try:
                        asyncio.run(self.butler.report(f"[OTP·{src}] {msg}"))
                    except Exception as e:
                        logger.debug(f"[Discord] OTP 결과 알림 실패: {e}")
            return
        
        # v27.3 자연어 → !오프라인 / !온라인 라우팅 (명령 접두 없이도 동일 동작)
        try:
            if not low_stripped.startswith("!"):
                if re.search(
                    r"(인터넷|네트워크|와이파이|wifi|외부\s*연결|api)\s*(끄|끊|차단|막)",
                    stripped,
                    re.I,
                ):
                    try:
                        self.hud.append_learning_log("[자연어 라우팅] 오프라인 명령으로 해석")
                    except Exception:
                        pass
                    stripped = "!오프라인"
                    low_stripped = stripped.lower()
                elif re.search(
                    r"(온라인\s*복귀|인터넷\s*켜|연결\s*다시)",
                    stripped,
                    re.I,
                ):
                    try:
                        self.hud.append_learning_log("[자연어 라우팅] 온라인 명령으로 해석")
                    except Exception:
                        pass
                    stripped = "!온라인"
                    low_stripped = stripped.lower()
        except Exception:
            pass
        
        if low_stripped.startswith("!오프라인"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_offline_mode import engage_offline_mode

                msg = engage_offline_mode(self.kernel.memory_manager, self.brain)
            except Exception as e:
                msg = f"오프라인 모드 진입 중 짧은 간섭이 있었습니다 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            self.hud.append_learning_log("· 오프라인 모드 진입")
            return

        if low_stripped.startswith("!온라인"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_offline_mode import release_offline_mode

                msg = release_offline_mode(self.kernel.memory_manager, self.brain)
            except Exception as e:
                msg = f"온라인 복귀 중 짧은 간섭이 있었습니다 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            self.hud.append_learning_log("· 온라인 모드 복귀")
            return

        if low_stripped.startswith("!자가코딩"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_self_coding import is_self_coding_enabled, propose_self_improvement

                if not is_self_coding_enabled():
                    msg = (
                        "마스터, 자가 코딩 회로는 지금 켜져 있지 않아요. "
                        ".env 에 HWIDO_SELF_CODING=1 을 넣고 다시 부르시면 제안을 보여드릴게요."
                    )
                else:
                    prop = propose_self_improvement(self.kernel.memory_manager, self.brain.router)
                    msg = (
                        (prop or {}).get("reason", "지금은 손볼 곳이 보이지 않아요.")
                        if prop
                        else "지금은 손볼 곳이 보이지 않아요."
                    )
                    if (
                        prop
                        and os.getenv("HWIDO_SELF_CODING_AUTO_STAGE", "0").strip().lower()
                        in ("1", "true", "yes", "on")
                        and (prop.get("proposed_diff") or "").strip()
                        and (prop.get("target_path") or "").strip()
                    ):
                        try:
                            from hwido_self_coding import stage_self_coding_change

                            msg = (
                                msg
                                + "\n"
                                + stage_self_coding_change(
                                    self.kernel.memory_manager,
                                    prop["target_path"],
                                    prop.get("proposed_diff") or "",
                                    prop.get("reason") or "",
                                )
                            )
                        except Exception as e:
                            msg = msg + f"\n(OTP 창 열기 생략: {type(e).__name__})"
            except Exception as e:
                msg = f"자가 코딩 제안 도중 짧은 간섭이 있었어요 ({type(e).__name__})."
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!성장트리"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                msg = build_growth_tree_human(self.kernel.memory_manager)
            except Exception as e:
                msg = f"성장 나무를 그리다 잠깐 막혔어요. ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            self.hud.append_learning_log("· 성장 나무 조회")
            return

        if is_growth_tree_question(stripped):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                msg = build_growth_tree_human(self.kernel.memory_manager)
            except Exception as e:
                msg = f"성장 나무를 그리다 잠깐 막혔어요. ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            self.hud.append_learning_log("· 성장 나무(자연어)")
            return

        if is_pdf_or_corpus_summary_question(stripped):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                msg = build_pdf_learning_human_reply(self.kernel.memory_manager)
            except Exception as e:
                msg = f"PDF 쪽은 잠깐 정리가 꼬였어요. ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            if os.getenv("HWIDO_TECH_LEARNING_STATUS_IN_LOG", "1").strip().lower() not in (
                "0",
                "false",
                "no",
                "off",
            ):
                try:
                    self.hud.append_learning_log(build_learning_status_report_technical(self.kernel.memory_manager))
                except Exception:
                    pass
            return

        if low_stripped.startswith("!중점학습"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            parsed = parse_command_focus_topics(stripped)
            if parsed is not None and len(parsed) == 0:
                self.kernel.memory_manager.clear_learning_focus_topics()
                msg = "🧠 중점 학습 키워드를 해제했습니다. 광역 로테이션 학습으로 돌아갑니다."
            elif parsed:
                n = self.kernel.memory_manager.set_learning_focus_topics(parsed)
                msg = f"🧠 중점 학습 {n}개 설정: " + ", ".join(parsed[:12])
            else:
                msg = "사용법: `!중점학습 심리학, 대화법` 또는 `!중점학습 끄기`"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return
        
        if low_stripped.startswith("!학습현황") or low_stripped.startswith("!학습상태"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                msg = build_learning_status_report_human(self.kernel.memory_manager)
            except Exception as e:
                msg = f"학습 이야기를 꺼내다 잠깐 막혔어요. ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            if os.getenv("HWIDO_TECH_LEARNING_STATUS_IN_LOG", "1").strip().lower() not in (
                "0",
                "false",
                "no",
                "off",
            ):
                try:
                    self.hud.append_learning_log(build_learning_status_report_technical(self.kernel.memory_manager))
                except Exception:
                    pass
            if channel == "discord" and self.butler and getattr(self.butler, "_discord_ready", False):
                try:
                    asyncio.run(self.butler.report(msg[:950], plain=True))
                except Exception:
                    pass
            return
        
        if low_stripped.startswith("!로컬pdf학습") or low_stripped.startswith("!pdf학습"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                msg = self.kernel.toolbox.execute("ingest_local_pdf_corpus")
            except Exception as e:
                msg = f"처리 오류: {e}"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            self.hud.append_learning_log("· 로컬 PDF 폴더 스캔·인제스트")
            return
        
        if is_learning_status_question(stripped):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                msg = build_learning_status_report_human(self.kernel.memory_manager)
            except Exception as e:
                msg = f"학습 이야기를 꺼내다 잠깐 막혔어요. ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            if os.getenv("HWIDO_TECH_LEARNING_STATUS_IN_LOG", "1").strip().lower() not in (
                "0",
                "false",
                "no",
                "off",
            ):
                try:
                    self.hud.append_learning_log(build_learning_status_report_technical(self.kernel.memory_manager))
                except Exception:
                    pass
            if channel == "discord" and self.butler and getattr(self.butler, "_discord_ready", False):
                try:
                    asyncio.run(self.butler.report(msg[:950], plain=True))
                except Exception:
                    pass
            return
        
        nat_topics = parse_natural_focus_topics(stripped)
        if nat_topics:
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.kernel.memory_manager.set_learning_focus_topics(nat_topics)
            msg = (
                "🧠 중점 학습으로 반영했습니다: "
                + ", ".join(nat_topics)
                + "\n전체 로테이션 학습은 계속하되, 논문·위키·뉴스 등에서 이 주제를 우선합니다. "
                "해제는 `!중점학습 끄기`."
            )
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return
        
        self._last_user_message = stripped
        self._last_chat_channel = channel
        # 이전 워커가 실행 중이면 대기
        if self.worker is not None and self.worker.isRunning():
            self.hud.append_learning_log("[SYS] 이전 응답 생성 중 — 입력 보류")
            return
        
        # Thinking 상태 활성화
        self._thinking = True
        # 초고속 모드: 입력 받자마자 자율 학습 cooldown 타임스탬프 갱신
        # → 자율 학습 루프가 다음 사이클에서 응답 직후 5초간 양보
        self._last_user_input_ts = time.time()
        self._refresh_hud_status()
        
        # 입력 로깅
        self.hud.append_chat(f"[마스터] {text}", is_user=True)
        self.hud.append_learning_log(f"· 입력 수신 ({len(text)}자)")
        
        # 비동기 워커 시작 — 휘도(Self)를 주체로, Brain은 그 안의 도구로 전달
        self._worker_watchdog_fired = False
        self._response_delivered = False
        self.worker = AGIWorker(self.hwido_self, self.kernel, text)
        self.worker.response_ready.connect(self.on_response_ready)
        self.worker.start()
    
    def on_response_ready(self, response: str):
        """Brain 응답 수신 → HUD 출력 + (Discord 발화면) 동일 본문을 Discord로 전송."""
        if getattr(self, "_response_delivered", False):
            return
        self._response_delivered = True
        self.hud.append_chat(
            f"[HWIDO] {response or '마스터, 응답을 비워 두었어요.'}", is_user=False
        )
        self.hud.append_learning_log("· 응답 생성 완료")
        try:
            mm = self.kernel.memory_manager
            if mm.get_system_kv("hwido_novelty_queue_pending_hud", "") == "1":
                mm.set_system_kv("hwido_novelty_queue_pending_hud", "0")
                from hwido_novelty_archive import novelty_queue_length

                qlen = novelty_queue_length(mm)
                self.hud.append_learning_log(
                    f"[호기심] 자율 심화 학습 큐 등록 (대기 {qlen}건)"
                )
        except Exception:
            pass
        try:
            from hwido_persona import reinforce_trait

            reinforce_trait(self.kernel.memory_manager, "tone")
        except Exception:
            pass
        try:
            mm = self.kernel.memory_manager
            if (os.getenv("HWIDO_GLOBAL_WORKSPACE", "0") or "0").strip().lower() in (
                "1",
                "true",
                "yes",
                "on",
            ):
                phi = mm.get_system_kv("hwido_last_integration_phi", "")
                if phi.strip():
                    try:
                        phi_f = float(phi.strip())
                        self.hud.append_learning_log(f"[의식통합도 φ] {phi_f:.2f}")
                    except (TypeError, ValueError):
                        self.hud.append_learning_log(f"[의식통합도 φ] {phi.strip()}")
            if mm.get_system_kv("hwido_phi_break_alert_pending", "") == "1":
                amsg = mm.get_system_kv("hwido_phi_break_alert_msg", "")
                mm.set_system_kv("hwido_phi_break_alert_pending", "0")
                if amsg.strip():
                    self.hud.append_learning_log(amsg.strip())
            if mm.get_system_kv("hwido_fep_active_turn", "") == "1":
                mm.set_system_kv("hwido_fep_active_turn", "0")
                prec = mm.get_system_kv("hwido_fep_last_precision", "")
                if prec.strip():
                    try:
                        self.hud.append_learning_log(
                            f"[능동추론] precision={float(prec):.2f}"
                        )
                    except (TypeError, ValueError):
                        pass
        except Exception:
            pass

        ch = (self._last_chat_channel or "hud").strip().lower()
        if ch == "discord" and self.butler and getattr(self.butler, "_discord_ready", False):
            try:
                asyncio.run(self.butler.report(response, plain=True))
            except Exception as e:
                logger.debug(f"[Discord] 채팅 응답 전송 실패: {e}")
        
        _persist_chat_turn(
            self.kernel.memory_manager,
            self._last_user_message,
            response,
            ch,
        )
        if (
            ch != "discord"
            and os.getenv("HWIDO_DISCORD_REPORT_CHAT_REPLIES", "0").strip().lower() in ("1", "true", "yes", "on")
        ):
            try:
                asyncio.run(
                    self.butler.report(f"마스터 질의 응답: {response[:400]}")
                )
            except Exception as e:
                logger.debug(f"[Discord] 응답 보고 실패: {e}")
        
        self._thinking = False
        self._refresh_hud_status()
        self._tick_task_queue_bar()
    
    def _shutdown(self):
        """시스템 종료"""
        self._discord_poll_alive = False
        self._autonomous_learning_alive = False
        
        try:
            self.status_timer.stop()
        except Exception:
            pass
        try:
            self.progress_timer.stop()
            self.task_queue_timer.stop()
            self.worker_watchdog_timer.stop()
            self.briefing_timer.stop()
            self.db_maintenance_timer.stop()
            self._restart_coalesce_timer.stop()
        except Exception:
            pass
        
        try:
            self.kernel.stop()
        except Exception:
            pass
        
        logger.info("[OS] 시스템 정상 종료")
    
    def schedule_process_restart(self, reason: str, *, flush_now: bool = False) -> None:
        """
        재시작 요청을 모아 한 번에 실행 (중간 업데이트마다 재부팅 방지).
        flush_now=True: 부팅 일괄 점검 직후 등, 대기 없이 즉시 1회 재시작.
        """
        r = (reason or "").strip()
        if r and r not in self._pending_restart_reasons:
            self._pending_restart_reasons.append(r)
        if not self._pending_restart_reasons:
            return
        if flush_now:
            self._restart_coalesce_timer.stop()
            self._execute_batched_restart()
            return
        self._restart_coalesce_timer.start(self._restart_coalesce_ms)

    def _execute_batched_restart(self) -> None:
        reasons = list(self._pending_restart_reasons)
        self._pending_restart_reasons.clear()
        if not reasons:
            return
        combined = "; ".join(reasons[:8])
        if len(reasons) > 8:
            combined += f" (+{len(reasons) - 8})"
        self._on_request_process_restart(combined)

    def _on_request_process_restart(self, reason: str):
        """자가 유지보수 등으로 패키지·런타임 설정이 바뀐 뒤 동일 프로세스 인자로 재기동."""
        try:
            self.hud.append_learning_log(
                f"[SYS] 업데이트 일괄 적용 후 재시작합니다 ({reason})"
            )
        except Exception:
            pass
        try:
            from hwido_auto_restart import relaunch_current_process

            delay = int(os.getenv("HWIDO_RESTART_DELAY_MS", "900") or 900)
            relaunch_current_process(delay_ms=max(200, min(5000, delay)))
        except Exception as e:
            logger.warning(f"[OS] 재시작 스케줄 실패: {e}")
    
    def _discord_poll_loop(self):
        """
        Discord 채널 입력 폴링 (3초 주기).
        마스터의 원격 명령을 실시간 수신.
        """
        while self._discord_poll_alive:
            try:
                if self.butler and self.butler.token and (
                    (self.butler.channel_id or "").strip() or (self.butler.master_id or "").strip()
                ):
                    msgs = asyncio.run(
                        self.butler.poll_incoming_master_messages(limit=10)
                    )
                    for m in msgs:
                        logger.info(f"[Discord] 마스터 메시지 수신: {_redact_otp_for_log(m)[:80]}")
                        self.discord_input_received.emit(m)
            except Exception as e:
                logger.debug(f"[Discord] 수신 루프 예외: {e}")
            
            time.sleep(3.0)
    
    def _autonomous_learning_loop(self):
        """
        자율 학습 루프 → 실제 데이터 수집 + 진화.
        대기 시간은 HWIDO_AUTONOMOUS_INTERVAL_SEC (기본 90초, 보조 웹 습득).
        
        역할:
          1. 자율 목표 생성
          2. 웹 학습 실행 → VDB 저장
          3. EGO 성장 수치 자동 증가 + DB 저장 (재시작 후에도 급격히 튀지 않는 고정 분량 증가)
          4. 자가 반성 (SQLite에 누적된 전역 사이클 100회마다)
          5. 주기 통합·로그 위상은 `autonomous_cycle_total`(system_kv)로 프로세스 간 연속
        """
        os.environ.setdefault("HWIDO_LOCAL_PDF_INGEST", "1")
        os.environ.setdefault("HWIDO_VERBOSE_AUTONOMOUS_HUD", "1")
        os.environ.setdefault("HWIDO_AUTONOMOUS_INTERVAL_SEC", "90")
        os.environ.setdefault("HWIDO_LOCAL_PDF_MAX_FILES_PER_CYCLE", "3")
        os.environ.setdefault("HWIDO_LOCAL_PDF_MAX_CHUNKS_PER_RUN", "120")
        self._autonomous_interval_sec = _get_autonomous_learning_interval_sec()
        while self._autonomous_learning_alive:
            try:
                time.sleep(self._autonomous_interval_sec)
                
                if not self.kernel.autonomy:
                    continue
                
                # 마스터와 대화 중에는 학습 사이클을 한 박자 양보 — 응답 지연·UI 렉 방지.
                # `_thinking` 동안엔 학습 사이클을 건너뛰고 다음 주기 대기.
                if getattr(self, "_thinking", False):
                    logger.debug("[자율 학습] 마스터 응답 중 — 이번 사이클 양보")
                    continue
                # 초고속 모드: 마스터 입력 직후 8초간 학습 양보 (CPU·DB·네트워크 전부 마스터에게)
                last_input = getattr(self, "_last_user_input_ts", 0.0)
                if last_input > 0 and (time.time() - last_input) < 8.0:
                    logger.debug("[자율 학습] 마스터 입력 직후 cooldown — 이번 사이클 양보")
                    continue
                
                _verbose_hud = os.getenv("HWIDO_VERBOSE_AUTONOMOUS_HUD", "1").strip().lower() not in (
                    "0",
                    "false",
                    "no",
                    "off",
                )
                try:
                    from hwido_novelty_archive import pop_novelty_learning_batch

                    novelty_batch = pop_novelty_learning_batch(
                        self.kernel.memory_manager, max_items=3
                    )
                    for nb in novelty_batch:
                        topic = (nb.get("topic") or "novelty deep dive")[:80]
                        if _verbose_hud:
                            self.hud.append_learning_log(f"[novelty 우선] {topic}")
                        self.kernel.toolbox.execute(
                            "autonomous_web_learning",
                            domain="general",
                            focus_phrase=topic,
                        )
                except Exception as e:
                    logger.debug(f"[novelty 큐] {e}")

                cycle = self.kernel.memory_manager.bump_autonomous_cycle_total()
                if cycle % 100 == 0:
                    try:
                        from hwido_persona import decay_unused_traits

                        decay_unused_traits(self.kernel.memory_manager)
                    except Exception:
                        pass
                # 변연계(limbic) 발화 — 자율 학습 충동·진화 동기
                try:
                    from hwido_brain_architecture import fire as _arch_fire
                    _arch_fire("limbic", f"autonomous_cycle_{cycle}")
                except Exception:
                    pass
                # 휘도 심박: 자율 주기 = 휘도가 살아 활동한다는 가장 낮은 수준 증명.
                # LLM 도구가 모두 꺼져 있어도 이 심박은 계속 뛴다.
                try:
                    self.hwido_self.heartbeat("autonomous_cycle")
                except Exception:
                    pass
                
                logger.info(f"[자율 학습] 🧬 제{cycle}회(누적) 진화 주기 시작")
                
                news_result = ""
                pdf_result = ""
                
                # 1. 현재 EGO 상태 조회
                ego_state = self.kernel.memory_manager.get_latest_ego_state()
                
                # 2. 도메인 숙련도 조회
                domains = self.kernel.memory_manager.get_learning_domains()
                domain_mastery = {}
                try:
                    conn = sqlite3.connect(self.kernel.memory_manager.db_path, timeout=10)
                    rows = conn.execute("SELECT domain, mastery_level FROM learning_domains").fetchall()
                    conn.close()
                    domain_mastery = {row[0]: row[1] for row in rows}
                except Exception:
                    pass
                
                # 3. 자율 목표 생성
                goals = self.kernel.autonomy.generate_goals(
                    ego_state, domain_mastery, self.kernel.memory_manager
                )
                if not goals:
                    goals = [
                        {
                            "goal": "일반 지식 베이스 확장",
                            "domain": "general",
                            "priority": "LOW",
                            "leverage": 3.0,
                            "focus_phrase": "",
                        }
                    ]
                
                # 기본 ON: 마스터가 휘도의 학습 진행을 타임라인으로 보도록.
                # 끄려면 .env 에 HWIDO_VERBOSE_AUTONOMOUS_HUD=0
                verbose_hud = os.getenv("HWIDO_VERBOSE_AUTONOMOUS_HUD", "1").strip().lower() not in (
                    "0",
                    "false",
                    "no",
                    "off",
                )
                n_goals = min(4, len(goals)) if goals else 0
                for goal in goals[:n_goals]:
                    domain = goal.get("domain", "general")
                    fp = (goal.get("focus_phrase") or "").strip() or None
                    if verbose_hud:
                        logger.info(f"[자율 목표] {goal.get('goal', '')} (leverage={goal.get('leverage')}x)")
                        self.hud.append_learning_log(f"[목표] {goal.get('goal', '')}")
                    
                    result = self.kernel.toolbox.execute(
                        "autonomous_web_learning",
                        domain=domain,
                        focus_phrase=fp,
                    )
                    logger.info(f"[자율 학습] {result}")
                    if verbose_hud:
                        self.hud.append_learning_log(f"[학습] {result[:80]}")
                
                try:
                    ftopics = self.kernel.memory_manager.get_learning_focus_topics(3)
                    news_result = self.kernel.toolbox.execute(
                        "autonomous_news_digest",
                        focus_queries=ftopics or None,
                    )
                    logger.info(f"[뉴스] {news_result}")
                    if verbose_hud:
                        self.hud.append_learning_log(f"[뉴스] {news_result[:90]}")
                except Exception as e:
                    logger.debug(f"[뉴스] 다이제스트 실패: {e}")
                
                if os.getenv("HWIDO_LOCAL_PDF_INGEST", "1").strip().lower() in (
                    "1",
                    "true",
                    "yes",
                    "on",
                ):
                    try:
                        pdf_result = self.kernel.toolbox.execute("ingest_local_pdf_corpus")
                        logger.info(f"[로컬 PDF] {pdf_result}")
                        if verbose_hud and pdf_result and not pdf_result.startswith("⏸️"):
                            self.hud.append_learning_log(f"[PDF] {pdf_result[:100]}")
                    except Exception as e:
                        logger.debug(f"[로컬 PDF] {e}")
                
                # 4c. 런타임 자가 유지보수 (매니페스트 URL·pip 등, 주기 게이트)
                try:
                    sm = self.kernel.toolbox.execute("self_maintain_runtime")
                    if not sm.startswith("⏸️"):
                        logger.info(f"[유지보수] {sm}")
                        if os.getenv("HWIDO_VERBOSE_AUTONOMOUS_HUD", "0").strip().lower() in (
                            "1",
                            "true",
                            "yes",
                            "on",
                        ):
                            self.hud.append_learning_log(f"[유지보수] {sm[:100]}")
                except Exception as e:
                    logger.debug(f"[유지보수] 실패: {e}")
                
                if os.getenv("HWIDO_RESTART_AFTER_MAINTAIN", "1").strip().lower() in (
                    "1",
                    "true",
                    "yes",
                    "on",
                ):
                    if getattr(self.kernel.toolbox, "_last_maintain_restart_requested", False):
                        self.kernel.toolbox._last_maintain_restart_requested = False
                        self.schedule_process_restart("self_maintain")
                
                try:
                    from hwido_learning_cycle import run_periodic_memory_integration
                    
                    integ = run_periodic_memory_integration(self.kernel.memory_manager, cycle)
                    if integ and os.getenv("HWIDO_VERBOSE_AUTONOMOUS_HUD", "0").strip().lower() in (
                        "1",
                        "true",
                        "yes",
                        "on",
                    ):
                        self.hud.append_learning_log(f"[통합] {integ}")
                except Exception as e:
                    logger.debug(f"[통합] 실패: {e}")
                
                try:
                    sig = self.kernel.memory_manager.ingest_new_corpus_into_self_evolution()
                    if verbose_hud and sig:
                        self.hud.append_learning_log(f"[자기화] {sig}")
                except Exception as e:
                    logger.debug(f"[자기화] {e}")
                
                if self.lp_tracker is not None:
                    try:
                        self.lp_tracker.sync_from_db()
                        adjusted = self.lp_tracker.update_ego_curiosity(ego_state["curiosity"])
                        ego_state["curiosity"] = adjusted
                    except Exception as e:
                        logger.debug(f"[자율 학습] LP 보정 실패: {e}")
                
                # 5. EGO: 재시작 후에도 DB의 최신 행에서 이어가며, 사이클 번호를 곱하지 않음(한 번에 폭주 방지).
                new_ego = {
                    "curiosity": min(100.0, ego_state["curiosity"] + 0.35),
                    "resilience": min(100.0, ego_state["resilience"] + 0.12),
                    "optimization": min(
                        100.0,
                        ego_state["optimization"] + (0.15 if cycle % 10 == 0 else 0.02),
                    ),
                }
                
                # 6. EGO 상태 DB 저장
                self.kernel.memory_manager.save_ego_state(
                    new_ego["curiosity"],
                    new_ego["resilience"],
                    new_ego["optimization"]
                )
                
                # HUD: 상세 로그는 끄더라도, 주기당 한 줄로 DB 반영 여부 표시(기본 켬)
                heartbeat = os.getenv("HWIDO_AUTONOMOUS_HEARTBEAT_HUD", "1").strip().lower() not in (
                    "0",
                    "false",
                    "no",
                    "off",
                )
                if heartbeat and not verbose_hud:
                    try:
                        conn = sqlite3.connect(self.kernel.memory_manager.db_path, timeout=5)
                        nq = int(conn.execute("SELECT COUNT(*) FROM quantum_vector_docs").fetchone()[0])
                        ns = int(
                            conn.execute(
                                "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'oa+arxiv%'"
                            ).fetchone()[0]
                        )
                        nr = int(
                            conn.execute(
                                "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'rss%'"
                            ).fetchone()[0]
                        )
                        npdf = int(
                            conn.execute(
                                "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
                            ).fetchone()[0]
                        )
                        conn.close()
                        news_ok = "OK" if (news_result and "✅" in news_result) else ("실패" if news_result else "—")
                        pdf_ok = (
                            "OK"
                            if (pdf_result and "✅" in pdf_result)
                            else ("—" if not pdf_result or pdf_result.startswith("⏸️") else "참고")
                        )
                        self.hud.append_learning_log(
                            f"[자율 #{cycle}] 웹학습 {n_goals}건 · 뉴스 {news_ok} · 로컬PDF {pdf_ok} · "
                            f"SQLite {nq}행 (학술 {ns} / RSS {nr} / 로컬PDF청크 {npdf})"
                        )
                    except Exception:
                        self.hud.append_learning_log(f"[자율 #{cycle}] 주기 완료")
                
                # 8. 자가 반성 (전역 누적 사이클 100회마다)
                if cycle % 100 == 0:
                    logger.info(f"[자아 성찰] 🌟 누적 {cycle}회 진화 주기 돌파 — 시스템 최적화 필요")
                    if os.getenv("HWIDO_VERBOSE_AUTONOMOUS_HUD", "0").strip().lower() in (
                        "1",
                        "true",
                        "yes",
                        "on",
                    ):
                        self.hud.append_learning_log(f"[성찰] 누적 {cycle}회 진화 완료")
            
            except Exception as e:
                logger.error(f"[자율 학습] 루프 예외: {e}")


# ══════════════════════════════════════════════════════════════════
# HUD 로그 핸들러
# ══════════════════════════════════════════════════════════════════
class _HudLogHandler(logging.Handler):
    """핵심 로거 메시지를 HUD SYS·LOG로 중계"""
    
    def __init__(self, hud):
        super().__init__(level=logging.INFO)
        self.hud = hud
    
    def emit(self, record):
        try:
            msg = self.format(record)
            if len(msg) > 600:
                msg = msg[:600] + "…"
            self.hud.append_learning_log(msg)
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════
# 메인 엔트리포인트
# ══════════════════════════════════════════════════════════════════
def start_os():
    """OS 부팅 (hwido_launcher.py에서 호출)"""
    from dotenv import load_dotenv
    load_dotenv()
    
    controller = HwidoOSController()
    controller.start_os()


if __name__ == "__main__":
    start_os()
