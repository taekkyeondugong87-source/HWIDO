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
from typing import Any, List, Optional

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import pyqtSignal, QObject, QThread, QTimer

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("HwidoOS")

DEFAULT_AUTONOMOUS_INTERVAL_SEC = 90.0  # 보조 웹 학습 주기(초); 대화 기억은 매 턴 즉시 반영


def _hud_log_mirror_enabled() -> bool:
    """전 모듈 INFO를 HUD 학습 로그로 미러 — UI 렉 유발. 기본 끔."""
    return os.getenv("HWIDO_HUD_LOG_MIRROR", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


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
            ui = (self.user_input or "").strip()
            try:
                from hwido_dialogue_router import try_dialogue_fast_path

                fast = try_dialogue_fast_path(
                    ui,
                    self.kernel.memory_manager,
                    getattr(self.hwido_self, "lp_tracker", None),
                )
                if fast:
                    self.response_ready.emit(fast)
                    return
            except Exception:
                pass
            try:
                from hwido_free_energy import record_prediction_error

                record_prediction_error(self.kernel.memory_manager, ui)
            except Exception:
                pass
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
            try:
                from hwido_master_directive import (
                    autonomy_directive_reply,
                    is_autonomy_learning_directive,
                    register_master_away_learning,
                )

                if is_autonomy_learning_directive(self.user_input):
                    register_master_away_learning(self.kernel.memory_manager)
                    self.response_ready.emit(autonomy_directive_reply())
                    return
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
            try:
                from hwido_operational_queries import build_operational_context_block

                op_block = build_operational_context_block(
                    self.user_input, self.kernel.memory_manager
                )
                if op_block:
                    context_blocks.insert(0, op_block)
            except Exception:
                pass
            try:
                from hwido_corpus_leverage import build_corpus_leverage_block

                lev = build_corpus_leverage_block(
                    self.kernel.memory_manager, self.user_input
                )
                if lev:
                    context_blocks.append(lev)
            except Exception:
                pass
            merged_context = "\n\n".join(context_blocks)
            
            # Step 3: 휘도(Self)가 응답을 생성한다. Brain은 Self가 호출하는 외부 사고 보조 도구.
            #   user_query를 넘겨 system_state의 과거 스냅샷을 관련성에 따라 게이팅.
            system_state = self.kernel.get_current_state(user_query=self.user_input)
            hard = float(os.getenv("HWIDO_LLM_HARD_TIMEOUT_SEC", "45") or 45)
            response = loop.run_until_complete(
                asyncio.wait_for(
                    self.hwido_self.respond(
                        user_input=self.user_input,
                        context=merged_context,
                        system_state=system_state,
                    ),
                    timeout=hard,
                )
            )
            out = (response or "").strip()
            if not out:
                out = (
                    "마스터, 응답 본문이 비어 있어요. 잠시 후 같은 질문을 다시 부탁해 주세요."
                )
            self.response_ready.emit(out)
        
        except asyncio.TimeoutError:
            self.response_ready.emit(
                "마스터, 사고 도구가 응답 시간을 넘겼어요. 잠시 후 같은 질문을 다시 부탁해 주세요."
            )
        except Exception as e:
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
        self._boot_ts = time.time()
        self._autonomous_interval_sec = _get_autonomous_learning_interval_sec()
        self._last_user_message = ""
        self._last_chat_channel = "hud"
        try:
            from hwido_resource_governor import apply_process_tuning

            apply_process_tuning()
        except Exception:
            pass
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

        # C-4 / DEBT-02: resolve_category 3-streak → Butler DM (v32.4-final wiring)
        try:
            try:
                from hwido_self_healing import get_global_registry
            except Exception as e_imp:
                logger.error("[v32.4-final] self-healing import failed: %s", e_imp, exc_info=True)
            else:
                try:
                    registry = get_global_registry(self.kernel.memory_manager)
                except Exception as e_reg:
                    logger.error("[v32.4-final] get_global_registry failed: %s", e_reg, exc_info=True)
                else:
                    if not hasattr(registry, "set_discord_dm"):
                        logger.warning("[v32.4-final] ResolverRegistry.set_discord_dm missing — C-4 will fail")
                    elif not hasattr(self.butler, "send_dm_to_master"):
                        logger.warning(
                            "[v32.4-final] butler.send_dm_to_master missing — C-4 will fail"
                        )
                    else:
                        try:
                            registry.set_discord_dm(self.butler.send_dm_to_master)
                            logger.info("[v32.4-final] discord_dm_set=True wired")
                        except Exception as e_set:
                            logger.error(
                                "[v32.4-final] set_discord_dm failed: %s",
                                e_set,
                                exc_info=True,
                            )
        except Exception as e_outer:
            logger.error("[v32.4-final] DM wiring failed: %s", e_outer, exc_info=True)
        
        # 2. HUD (UI) 초기화
        self.app = QApplication(sys.argv)
        self.hud = HwidoHUD()
        self._status_cache = None
        self._last_heavy_status_ts = 0.0
        self.worker = None
        self._thinking = False
        self.local_brain_mgr = None
        self._v44_runtime_initialized = False
        self.metrics_collector = None
        self.embed_health_monitor = None
        self.self_evolution_engine = None
        self.db_governor = None

        # 임베딩 초기화는 schedule_boot_embedding_maintenance(init_hook) 한 경로만 사용 (중복 부팅 방지)
        self._initialize_local_brain()
        
        # 3. 시그널 연결
        self.hud.signals.chat_submitted.connect(lambda t: self.handle_user_input(t, "hud"))
        self.discord_input_received.connect(lambda t: self.handle_user_input(t, "discord"))
        self.app.aboutToQuit.connect(self._shutdown)
        self.request_process_restart.connect(self._on_request_process_restart)
        
        # 4. HUD 상태 갱신 타이머 — show() 이후 지연 시작 (부팅 직후 메인 스레드 렉 방지)
        self.status_timer = QTimer()
        self.status_timer.timeout.connect(self._refresh_hud_status)
        self._hud_status_tick_ms = int(os.getenv("HWIDO_HUD_STATUS_TICK_MS", "3000") or 3000)
        self.hud.bind_status_timer(
            self.status_timer,
            slow_interval_ms=int(os.getenv("HWIDO_HUD_STATUS_SLOW_MS", "2000") or 2000),
        )
        
        # 4b. 응답 진행 티커 — 5초마다 워커가 살아 응답 생성 중이면 경과 시간 HUD에 표시.
        #     마스터가 "추론 중..."만 보고 답답해하지 않도록 한 줄씩 진행 신호를 발화.
        self._progress_last_tick = 0.0
        self._progress_last_thinking_log = 0.0
        self.progress_timer = QTimer()
        self.progress_timer.timeout.connect(self._tick_response_progress)
        # 초고속 모드: 2.5s 간격으로 진행 신호 (체감 응답성 ↑)
        self.progress_timer.start(int(os.getenv("HWIDO_HUD_PROGRESS_TICK_MS", "2500") or 2500))

        self.task_queue_timer = QTimer()
        self.task_queue_timer.timeout.connect(self._tick_task_queue_bar)
        self.task_queue_timer.start(
            int(os.getenv("HWIDO_TASK_QUEUE_POLL_MS", "5000") or 5000)
        )
        self._learning_metrics_busy = False
        self._last_learning_metrics_ts = 0.0
        self._last_main_lag_warn_ts = 0.0

        self.briefing_timer = QTimer()
        self.briefing_timer.timeout.connect(self._tick_briefing_scheduler)
        self.briefing_timer.start(60000)

        self.neural_timer = QTimer()
        self.neural_timer.timeout.connect(self._tick_neural_micro_pulse)
        self._neural_tick_ms = 0
        try:
            from hwido_neural_nexus import heartbeat_sec, nexus_enabled

            if nexus_enabled():
                self._neural_tick_ms = int(heartbeat_sec() * 1000)
        except Exception:
            pass

        self.db_maintenance_timer = QTimer()
        self.db_maintenance_timer.timeout.connect(self._tick_db_maintenance)
        self.db_maintenance_timer.start(60 * 60 * 1000)

        self.local_brain_health_timer = QTimer()
        self.local_brain_health_timer.timeout.connect(self._tick_local_brain_health)
        self.local_brain_health_timer.start(60000)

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

        self._last_main_tick_ts = time.time()
        self._slow_tick_count = 0
        self._main_thread_watchdog = QTimer()
        self._main_thread_watchdog.timeout.connect(self._tick_main_thread_health)
        self._main_thread_watchdog.start(1000)

        self.body_timer = QTimer()
        self.body_timer.timeout.connect(self._tick_body_autonomy)
        self.body_timer.start(5 * 60 * 1000)

        self.embed_maint_timer = QTimer()
        self.embed_maint_timer.timeout.connect(self._tick_embedding_maintenance)
        self._embed_maint_tick_ms = 600 * 1000
        try:
            from hwido_embedding_scheduler import tick_interval_sec

            self._embed_maint_tick_ms = tick_interval_sec() * 1000
        except Exception:
            pass
        try:
            from hwido_resource_governor import ui_performance_mode

            if ui_performance_mode() == "stable":
                self._embed_maint_tick_ms = max(
                    self._embed_maint_tick_ms, 30 * 60 * 1000
                )
        except Exception:
            pass

        self.self_healing_timer = QTimer()
        self.self_healing_timer.timeout.connect(self._tick_self_healing)
        try:
            _heal_ms = max(
                60_000,
                int(os.getenv("HWIDO_SELF_HEALING_TICK_SEC", "180") or 180) * 1000,
            )
        except (TypeError, ValueError):
            _heal_ms = 180_000
        self.self_healing_timer.start(_heal_ms)
        logger.info("[OS] v32.10 자가치유 주기 타이머 %ds", _heal_ms // 1000)

        self.model_freshness_timer = QTimer()
        self.model_freshness_timer.timeout.connect(self._tick_model_freshness)
        self.model_freshness_timer.start(7 * 24 * 60 * 60 * 1000)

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
        self._hud_log_handler = None
        if _hud_log_mirror_enabled():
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
        try:
            from hwido_intrinsic_curiosity import LearningProgressTracker

            self.lp_tracker = LearningProgressTracker(self.kernel.memory_manager)
            logger.info("[OS] 학습 진행률·유기 목표 추적기 활성 (v32.6)")
        except Exception as e:
            logger.debug("[OS] LP tracker 로드 실패: %s", e)
        self._autonomous_learning_alive = True
        self._pdf_ingest_lock = threading.Lock()
        self._learning_thread = threading.Thread(
            target=self._autonomous_learning_loop,
            daemon=True,
            name="AutonomousLearning"
        )
        self._learning_thread.start()
        self._autonomous_interval_sec = _get_autonomous_learning_interval_sec()
        _verbose = os.getenv("HWIDO_VERBOSE_AUTONOMOUS_HUD", "0").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        if _verbose:
            self.hud.append_learning_log(
                f"[자율 학습] 활성 — 주기 {self._autonomous_interval_sec:.0f}초"
            )

        def _boot_self_analysis():
            time.sleep(2.5)
            if os.getenv("HWIDO_SELF_ANALYSIS_BOOT", "0").strip().lower() not in (
                "1",
                "true",
                "yes",
                "on",
            ):
                return
            try:
                from hwido_self_analysis import persist_system_snapshot
                
                msg = persist_system_snapshot(self.kernel.memory_manager)
                logger.info(f"[SelfAnalysis] {msg}")
            except Exception as e:
                logger.debug(f"[SelfAnalysis] 부팅 스냅샷 실패: {e}")
        
        threading.Thread(target=_boot_self_analysis, daemon=True, name="BootSelfAnalysis").start()

        def _boot_refresh_hud_ingest_cache():
            time.sleep(3.0)
            try:
                from tools.v325_refresh_hud_cache import refresh_hud_ingest_cache

                refresh_hud_ingest_cache(self.kernel.memory_manager)
            except Exception as e:
                logger.debug("[OS] HUD ingest 캐시 갱신: %s", e)

        threading.Thread(
            target=_boot_refresh_hud_ingest_cache, daemon=True, name="BootHudIngestCache"
        ).start()

        try:
            from hwido_embedding_scheduler import schedule_boot_embedding_maintenance

            schedule_boot_embedding_maintenance(
                self.kernel.memory_manager,
                hud_log=lambda m: self.hud.append_learning_log(m),
                init_hook=self._force_embed_initialization,
            )
            logger.info("[OS] v38 임베딩 자동 유지(점검·웜업) 스케줄 가동")
        except Exception as e:
            logger.debug("[OS] embed scheduler boot: %s", e)

        try:
            if (os.getenv("HWIDO_PIN_PY312_WARN", "0") or "0").strip().lower() in (
                "1", "true", "yes", "on",
            ):
                if sys.version_info[:2] >= (3, 13):
                    self.hud.append_learning_log(
                        f"[v32.9] Python {sys.version_info[0]}.{sys.version_info[1]} 감지 — "
                        "v32.8 폴백 체인으로 가동 중. 안정성은 scripts/setup_py312_venv.bat 권장."
                    )
        except Exception:
            pass

        def _boot_startup_sync():
            delay = float(os.getenv("HWIDO_BOOT_SYNC_DELAY_SEC", "4") or "4")
            time.sleep(max(1.0, delay))
            if os.getenv("HWIDO_BOOT_STARTUP_SYNC", "0").strip().lower() not in (
                "1",
                "true",
                "yes",
                "on",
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
        if self._thinking:
            return
        last_input = getattr(self, "_last_user_input_ts", 0.0)
        if last_input > 0 and (time.time() - last_input) < self._post_input_cooldown_sec():
            return
        if getattr(self, "_learning_metrics_busy", False):
            return

        try:
            rebuild_sec = max(
                8.0,
                float(os.getenv("HWIDO_LEARNING_METRICS_REBUILD_SEC", "15") or 15),
            )
        except (TypeError, ValueError):
            rebuild_sec = 15.0
        now = time.time()
        full_rebuild = (now - getattr(self, "_last_learning_metrics_ts", 0.0)) >= rebuild_sec

        def _work() -> None:
            self._learning_metrics_busy = True
            try:
                from hwido_brain import sync_pending_task_queue_progress
                from hwido_hud_learning_status import build_learning_pipeline_metrics

                router = self.brain.router
                mm = self.kernel.memory_manager
                sync_pending_task_queue_progress(router, mm)
                if not full_rebuild:
                    return
                q = list(router.pending_task_queue or [])
                metrics = build_learning_pipeline_metrics(mm, task_queue=q)
                self.hud.set_learning_metrics(metrics)
                self._last_learning_metrics_ts = time.time()
                cached = getattr(self, "_status_cache", None)
                if isinstance(cached, dict):
                    cached["learning_metrics"] = metrics
            except Exception as e:
                logger.debug("[HUD] task queue / learning status: %s", e)
            finally:
                self._learning_metrics_busy = False

        threading.Thread(
            target=_work, daemon=True, name="HudLearningMetrics"
        ).start()

    def _tick_neural_micro_pulse(self) -> None:
        if getattr(self, "_thinking", False):
            return
        last_input = getattr(self, "_last_user_input_ts", 0.0)
        if last_input > 0 and (time.time() - last_input) < self._post_input_cooldown_sec():
            return
        try:
            from hwido_neural_nexus import NeuralNexus, nexus_enabled

            if not nexus_enabled():
                return
            cycle = 0
            try:
                cycle = int(
                    self.kernel.memory_manager.get_system_kv(
                        "autonomous_cycle_total", "0"
                    )
                    or 0
                )
            except (TypeError, ValueError):
                pass
            NeuralNexus(
                self.kernel, self.brain, self.hwido_self, self.hud
            ).run_micro_pulse(cycle_id=cycle)
        except Exception as e:
            logger.debug("[뇌격] micro: %s", e)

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

    def _tick_main_thread_health(self) -> None:
        """QTimer 1s 주기 — Qt 지터(1.05s)를 오탐하지 않도록 실제 간격(ms) 기준."""
        now = time.time()
        last = getattr(self, "_last_main_tick_ts", now)
        interval_ms = max(0.0, (now - last) * 1000.0)
        self._last_main_tick_ts = now

        try:
            tick_slack = max(
                200.0,
                float(os.getenv("HWIDO_MAIN_TICK_SLACK_MS", "350") or 350),
            )
        except (TypeError, ValueError):
            tick_slack = 350.0
        try:
            warn_interval = max(
                1500.0,
                float(os.getenv("HWIDO_MAIN_LAG_WARN_MS", "2200") or 2200),
            )
        except (TypeError, ValueError):
            warn_interval = 2200.0
        try:
            defer_interval = max(
                warn_interval,
                float(os.getenv("HWIDO_MAIN_LAG_DEFER_MS", "2800") or 2800),
            )
        except (TypeError, ValueError):
            defer_interval = 2800.0

        mm = self.kernel.memory_manager
        if interval_ms > 1000.0 + tick_slack:
            drift_ms = interval_ms - 1000.0
            try:
                mm.set_system_kv("hwido_last_main_lag_ms", f"{drift_ms:.0f}")
                if interval_ms >= defer_interval:
                    from hwido_system_load import set_defer_heavy_learning

                    set_defer_heavy_learning(
                        mm,
                        reason="main_tick_lag",
                    )
            except Exception:
                pass
            if interval_ms >= warn_interval:
                self._slow_tick_count = getattr(self, "_slow_tick_count", 0) + 1
                warn_cd = max(
                    60.0,
                    float(os.getenv("HWIDO_MAIN_LAG_WARN_COOLDOWN_SEC", "180") or 180),
                )
                last_warn = getattr(self, "_last_main_lag_warn_ts", 0.0)
                if self._slow_tick_count >= 2 and (now - last_warn) >= warn_cd:
                    logger.warning(
                        "[Main스레드] UI 틱 지연 %.0fms (연속 %d회) — 무거운 작업 양보 중",
                        interval_ms,
                        self._slow_tick_count,
                    )
                    self._last_main_lag_warn_ts = now
                    self._slow_tick_count = 0
            else:
                self._slow_tick_count = 0
        else:
            self._slow_tick_count = 0
            try:
                mm.set_system_kv("hwido_last_main_lag_ms", "0")
            except Exception:
                pass

    def _tick_body_autonomy(self) -> None:
        if self._thinking:
            return
        body = getattr(self, "body", None)
        if body is None:
            return
        try:
            heal_msg = body.auto_heal_if_needed()
            if heal_msg:
                self.hud.append_learning_log(f"[신체] {heal_msg}")
            body.auto_acquire_resources()
        except Exception as e:
            logger.debug("[Body] tick: %s", e)

    def _embed_parallel_with_learning(self) -> bool:
        if os.getenv("HWIDO_EMBED_PARALLEL_WITH_LEARNING", "1").strip().lower() not in (
            "1",
            "true",
            "yes",
            "on",
        ):
            return False
        try:
            from hwido_system_load import embed_pulse_allowed

            return embed_pulse_allowed(self.kernel.memory_manager)
        except Exception:
            return True

    def _tick_embedding_maintenance(self, *, during_autonomous: bool = False) -> None:
        """임베딩 런타임 점검·배치 웜업 — 자율 학습과 병행 가능."""
        if self._thinking:
            return
        if not during_autonomous and not self._embed_parallel_with_learning():
            last_input = getattr(self, "_last_user_input_ts", 0.0)
            if last_input > 0 and (time.time() - last_input) < self._post_input_cooldown_sec():
                return
        mm = self.kernel.memory_manager

        def _run() -> None:
            try:
                from hwido_embedding_scheduler import tick_embedding_maintenance

                tick_embedding_maintenance(
                    mm,
                    thinking=False,
                    hud_log=lambda m: self.hud.append_learning_log(m),
                )
            except Exception as e:
                logger.debug("[EmbedSched] tick: %s", e)

        threading.Thread(
            target=_run, daemon=True, name="EmbedMaintTick"
        ).start()

    def _tick_self_healing(self) -> None:
        """주기적 자가 판단·복구 + 인지·임베딩 건강 점검."""
        if self._thinking:
            return

        def _run() -> None:
            try:
                from hwido_self_healing import judge_and_recover

                r = judge_and_recover(
                    self.kernel.memory_manager,
                    hud_log=None,
                    controller=self,
                )
                recovered = list(r.get("recovered") or [])
                noisy = recovered == ["main_thread_lag"] or recovered == []
                if recovered and not noisy:
                    logger.info("[자가치유] 복구: %s", recovered)
                elif recovered:
                    logger.debug("[자가치유] 복구(조용): %s", recovered)
                cog = r.get("cognition") or {}
                if cog.get("stage", 0) > 0:
                    logger.debug(
                        "[자가치유] stage=%s actions=%s",
                        cog.get("stage"),
                        cog.get("actions"),
                    )
            except Exception as e:
                logger.debug("[자가치유] tick: %s", e)

        threading.Thread(target=_run, daemon=True, name="SelfHealingTick").start()

    def _tick_model_freshness(self) -> None:
        if self._thinking:
            return
        try:
            from hwido_model_catalog import autonomous_model_freshness_check

            threading.Thread(
                target=lambda: autonomous_model_freshness_check(
                    self.kernel.memory_manager, self.hud
                ),
                daemon=True,
                name="V401ModelFreshness",
            ).start()
        except Exception as e:
            logger.debug(f"[모델신선] tick: {e}")

    def _tick_db_maintenance(self) -> None:
        if self._thinking:
            return
        last_input = getattr(self, "_last_user_input_ts", 0.0)
        if last_input > 0 and (time.time() - last_input) < self._post_input_cooldown_sec():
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
            try:
                from hwido_self_healing import judge_and_recover

                threading.Thread(
                    target=lambda: judge_and_recover(
                        self.kernel.memory_manager,
                        hud_log=self.hud.append_learning_log,
                        controller=self,
                    ),
                    daemon=True,
                    name="HealWorkerStall",
                ).start()
            except Exception:
                pass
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
            if elapsed < 5.0:
                return
            now = time.time()
            if now - getattr(self, "_progress_last_thinking_log", 0.0) < 5.0:
                return
            self._progress_last_thinking_log = now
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
    
    def _refresh_hud_status(self) -> None:
        """v39 — 메인 스레드는 캐시만 읽음(≤5ms). 무거운 조회는 백그라운드."""
        try:
            try:
                if getattr(self.hud, "is_typing_or_focused", None) and self.hud.is_typing_or_focused():
                    return
            except Exception:
                if getattr(self.hud, "input_field", None) is not None:
                    if self.hud.input_field.hasFocus():
                        return
            if self._thinking:
                return

            cached = getattr(self, "_status_cache", None)
            if cached is None:
                cached = {
                    "system": {
                        "cpu_percent": 0,
                        "memory_percent": 0,
                        "active_engine": "대기",
                    },
                    "vector_db_count": 0,
                    "fep": {"phi": 0, "surprise": 0, "fail_pct": 0},
                    "_domains": [],
                }
                self._status_cache = cached

            self.hud.update_system_info(
                cached,
                is_thinking=self._thinking,
                active_domains=cached.get("_domains", []),
            )

            now = time.time()
            last_heavy = getattr(self, "_last_heavy_status_ts", 0.0)
            heavy_gap = 3.0
            if self._in_boot_grace():
                heavy_gap = max(
                    heavy_gap,
                    float(os.getenv("HWIDO_BOOT_STATUS_HEAVY_SEC", "20") or 20),
                )
            if now - last_heavy >= heavy_gap:
                self._last_heavy_status_ts = now
                threading.Thread(
                    target=self._refresh_status_heavy,
                    daemon=True,
                    name="V39StatusHeavy",
                ).start()
        except Exception as e:
            logger.debug("[HUD v39] status: %s", e)

    def _boot_grace_sec(self) -> float:
        try:
            return max(30.0, float(os.getenv("HWIDO_BOOT_GRACE_SEC", "90") or 90))
        except (TypeError, ValueError):
            return 90.0

    def _in_boot_grace(self) -> bool:
        return (time.time() - getattr(self, "_boot_ts", 0.0)) < self._boot_grace_sec()

    def _start_deferred_timers(self) -> None:
        """HUD 표시 후 백그라운드 폴링·임베딩 유지 타이머를 분산 기동."""
        status_delay = int(os.getenv("HWIDO_HUD_STATUS_BOOT_DELAY_MS", "12000") or 12000)

        def _start_status() -> None:
            if not self.status_timer.isActive():
                self.status_timer.start(self._hud_status_tick_ms)

        QTimer.singleShot(max(2000, status_delay), _start_status)

        embed_delay = int(
            os.getenv("HWIDO_EMBED_MAINT_BOOT_DELAY_MS", "120000") or 120000
        )

        def _start_embed_maint() -> None:
            if not self.embed_maint_timer.isActive():
                self.embed_maint_timer.start(self._embed_maint_tick_ms)

        QTimer.singleShot(max(30_000, embed_delay), _start_embed_maint)

        if self._neural_tick_ms > 0:
            neural_delay = int(os.getenv("HWIDO_NEURAL_BOOT_DELAY_MS", "60000") or 60000)

            def _start_neural() -> None:
                if not self.neural_timer.isActive():
                    self.neural_timer.start(self._neural_tick_ms)

            QTimer.singleShot(max(15_000, neural_delay), _start_neural)

    def _initialize_v44_runtime_layers(self) -> None:
        """v44 runtime layers: observability, embed health, self-evolution, DB governance."""
        if self._v44_runtime_initialized:
            return
        self._v44_runtime_initialized = True
        mm = self.kernel.memory_manager

        try:
            from hwido_observability import get_collector

            collector = get_collector(mm)
            if collector:
                collector.start_flush_loop()
                self.metrics_collector = collector
        except Exception as e:
            logger.debug("[v44 Observability] %s", e)

        try:
            from hwido_embedding_health import get_monitor

            monitor = get_monitor(mm)
            if monitor:
                monitor.start_monitoring(hud=self.hud)
                self.embed_health_monitor = monitor
        except Exception as e:
            logger.debug("[v44 EmbedHealth] %s", e)

        try:
            from hwido_self_evolution_diagnostic import get_engine

            engine = get_engine(mm)
            if engine:
                engine.start_loop(hud=self.hud)
                self.self_evolution_engine = engine
        except Exception as e:
            logger.debug("[v44 SelfEvolution] %s", e)

        try:
            from hwido_db_governance import get_governor

            governor = get_governor(mm)
            if governor:
                governor.start_loop()
                self.db_governor = governor
        except Exception as e:
            logger.debug("[v44 DBGov] %s", e)

    def _refresh_status_heavy(self) -> None:
        """백그라운드 DB·뇌·6Q 조회 후 캐시 갱신."""
        try:
            in_grace = self._in_boot_grace()
            status = self.kernel.get_status()
            status.setdefault("system", {})
            try:
                self.brain.router.tick_engine_restore_recovery()
            except Exception:
                pass
            try:
                self.brain.router.reload_cloud_api_keys()
            except Exception:
                pass
            brain_stats = self.brain.get_status()
            status["system"]["active_engine"] = brain_stats.get(
                "active_engine", "UNKNOWN"
            )
            providers = brain_stats.get("cloud_providers") or []
            if providers:
                status["system"]["cloud_providers"] = providers
                status["system"]["cloud_provider_count"] = brain_stats.get(
                    "cloud_provider_count", len(providers)
                )
            try:
                left = self.brain.router.engine_restore_seconds_left()
                if left is not None:
                    status["system"]["engine_restore_sec_left"] = left
            except Exception:
                pass

            mm = self.kernel.memory_manager
            try:
                surp = float(mm.get_system_kv("hwido_last_fep_surprise", "0") or 0)
                phi = float(mm.get_system_kv("hwido_last_integration_phi", "0") or 0)
            except (TypeError, ValueError):
                surp, phi = 0.0, 0.0
            fail_pct = min(100.0, max(0.0, (surp / 1.658) * 19.0)) if surp > 0 else 0.0
            status["fep"] = {"phi": phi, "surprise": surp, "fail_pct": fail_pct}

            try:
                status["_domains"] = mm.get_learning_domains()
            except Exception:
                status["_domains"] = []

            try:
                from hwido_hud_learning_status import (
                    build_learning_pipeline_metrics,
                    compute_quotient_hud_trends,
                )

                status["learning_metrics"] = build_learning_pipeline_metrics(
                    mm,
                    task_queue=list(self.brain.router.pending_task_queue or []),
                )
            except Exception:
                pass
            try:
                from hwido_six_quotients import compute_current_quotients, six_quotients_enabled

                if six_quotients_enabled():
                    if in_grace:
                        try:
                            status["quotients"] = {
                                "iq": float(mm.get_system_kv("hwido_six_q_iq", "100") or 100),
                                "eq": float(mm.get_system_kv("hwido_six_q_eq", "100") or 100),
                                "aq": float(mm.get_system_kv("hwido_six_q_aq", "100") or 100),
                                "cq": float(mm.get_system_kv("hwido_six_q_cq", "100") or 100),
                                "mq": float(mm.get_system_kv("hwido_six_q_mq", "100") or 100),
                                "fq": float(mm.get_system_kv("hwido_six_q_fq", "100") or 100),
                            }
                        except (TypeError, ValueError):
                            pass
                    else:
                        status["quotients"] = compute_current_quotients(mm).to_dict()
                    if status.get("quotients"):
                        try:
                            from hwido_hud_learning_status import compute_quotient_hud_trends

                            status["quotient_trends"] = compute_quotient_hud_trends(
                                mm, status["quotients"]
                            )
                        except Exception:
                            pass
            except Exception:
                pass

            if not in_grace:
                try:
                    from hwido_neural_nexus import NeuralNexus, nexus_enabled

                    if nexus_enabled():
                        status["neural"] = NeuralNexus(
                            self.kernel, self.brain, self.hwido_self
                        ).get_status_line()
                except Exception:
                    pass

            now_h = time.time()
            last_h = getattr(self, "_hud_health_check_ts", 0.0)
            if not in_grace and now_h - last_h >= 45.0:
                self._hud_health_check_ts = now_h
                try:
                    from hwido_self_healing import judge_and_recover

                    judge_and_recover(
                        mm,
                        hud_log=self.hud.append_learning_log,
                        controller=self,
                    )
                except Exception:
                    pass

            self._status_cache = status
        except Exception as e:
            logger.debug("[HUD heavy] %s", e)

    def _force_embed_initialization(self) -> None:
        """v39 — BGE-M3 강제 로드; py314 프로필은 hashing 즉시 확정(부팅 지연 방지)."""
        try:
            from hwido_runtime_env import is_py314_stable_profile

            os.environ["HWIDO_LOCAL_EMBEDDINGS"] = "1"
            mm = self.kernel.memory_manager

            if is_py314_stable_profile():
                from hwido_local_embeddings import (
                    get_status,
                    persist_embedding_status,
                    probe_local_embed,
                )

                probe_local_embed(mm)
                persist_embedding_status(mm)
                be = get_status().get("backend", "hashing")
                mm.set_system_kv("hwido_v39_embedding_ready", "1")
                mm.set_system_kv("hwido_runtime_profile", "py314")
                self.hud.append_learning_log(
                    f"[py314] 임베딩 hashing 모드 — RAG 동작 ({be})"
                )
                return

            os.environ.setdefault("HWIDO_LOCAL_EMBED_MODEL", "BAAI/bge-m3")
            os.environ.setdefault("HWIDO_BGE_M3_BOOT_PREFETCH", "1")
            os.environ.setdefault("HWIDO_EMBED_REJECT_HASHING", "1")

            from hwido_local_embeddings import (
                _ensure_bge_m3_first_boot,
                force_reload_backend,
                get_status,
                persist_embedding_status,
            )

            ok = _ensure_bge_m3_first_boot(mm)
            if not ok:
                self.hud.append_learning_log("[v39 ⚠] BGE-M3 1차 실패 — 백엔드 재시도")
                force_reload_backend()
                ok = _ensure_bge_m3_first_boot(mm)

            persist_embedding_status(mm)
            status = get_status()
            be = status.get("backend", "")

            if be == "sentence-transformers":
                self.hud.append_learning_log(
                    f"[v39 ✅] 임베딩 정상 — BGE-M3 ({status.get('model', '')[:40]})"
                )
                mm.set_system_kv("hwido_v39_embedding_ready", "1")
            elif be == "onnxruntime":
                self.hud.append_learning_log("[v39] 임베딩 ONNX 폴백 (BGE-M3 미가용)")
                mm.set_system_kv("hwido_v39_embedding_ready", "1")
            else:
                self.hud.append_learning_log(
                    f"[v39 🚨] 임베딩 폴백({be}) — 자동 유지 스케줄이 복구 시도 중"
                )
                mm.set_system_kv("hwido_v39_embedding_ready", "0")
                mm.set_system_kv("hwido_v39_embedding_alert", "1")
            self._record_v34_progress(
                "A-1_embedding", be in ("sentence-transformers", "onnxruntime")
            )
        except Exception as e:
            logger.error("[v39] embed init: %s", e)

    def _initialize_v36_mind(self) -> None:
        """v36/v37 — DMN·일화기억·단일 Mind."""
        try:
            from hwido_default_mode_network import get_dmn
            from hwido_episodic_memory import schedule_daily_consolidation
            from hwido_imagination_engine import get_imagination_engine
            from hwido_mind_controller import get_mind

            mm = self.kernel.memory_manager
            self.dmn = get_dmn(mm, self.brain, self.hud, self)
            try:
                from hwido_resource_governor import subsystem_enabled

                if subsystem_enabled("dmn", mm):
                    try:
                        dmn_delay = float(
                            os.getenv("HWIDO_DMN_BOOT_DELAY_SEC", "0") or 0
                        )
                    except (TypeError, ValueError):
                        dmn_delay = 0.0

                    if dmn_delay > 0:

                        def _deferred_dmn() -> None:
                            time.sleep(max(5.0, dmn_delay))
                            try:
                                self.dmn.start()
                            except Exception:
                                pass

                        threading.Thread(
                            target=_deferred_dmn,
                            daemon=True,
                            name="DeferredDMN",
                        ).start()
                    else:
                        self.dmn.start()
            except Exception:
                self.dmn.start()
            get_imagination_engine(mm)
            schedule_daily_consolidation(mm, self.hud)
            self.mind = get_mind(self.kernel, self.brain, self.hud)
            if self.mind and self.hud:
                st = self.mind.get_status_report()
                self.hud.append_learning_log(
                    f"[v37 Mind] 통합 — DMN:{st['dmn_enabled']} "
                    f"오늘 episode:{st['episode_count_today']}"
                )
            logger.info("[OS] v37 Local Sovereign Mind 가동")
        except Exception as e:
            logger.debug("[OS] v37 mind init: %s", e)

        try:
            from hwido_life_cycle import get_life_cycle

            self.life_cycle = get_life_cycle(self.kernel, self.brain, self.hud)
            if self.life_cycle:
                self.life_cycle.start()
            logger.info("[OS] v38 LifeCycle 가동")
        except Exception as e:
            logger.debug("[OS] LifeCycle init: %s", e)

        try:
            from hwido_body_autonomy import BodyAutonomy

            self.body = BodyAutonomy(
                self.kernel, self.hud, brain=self.brain, db_maint=self.db_maint
            )
            logger.info("[OS] v38 BodyAutonomy 가동")
        except Exception as e:
            logger.debug("[OS] Body init: %s", e)

        try:
            from hwido_evolution_engine import get_evolution_engine

            self.evolution = get_evolution_engine(self.kernel, self.hud)
            if self.evolution and self.evolution.enabled():
                try:
                    from hwido_resource_governor import subsystem_enabled

                    if subsystem_enabled("evolution", mm):
                        self.evolution.start()
                        logger.info("[OS] v40 EvolutionEngine 가동")
                except Exception:
                    self.evolution.start()
                    logger.info("[OS] v40 EvolutionEngine 가동")
        except Exception as e:
            logger.debug("[OS] Evolution init: %s", e)
        try:
            self._initialize_v44_runtime_layers()
        except Exception as e:
            logger.debug("[OS] v44 runtime init: %s", e)

    def _v40_zero_touch_boot_sequence(self) -> None:
        """v40 — 부팅 후 30초 내 임베딩·로컬뇌·진단·6Q 스냅샷·한 줄 안내."""
        if os.getenv("HWIDO_ZERO_TOUCH_BOOT", "1").strip().lower() not in (
            "1",
            "true",
            "yes",
            "on",
        ):
            return

        def _worker() -> None:
            time.sleep(3)
            report_lines: List[str] = []
            try:
                from hwido_local_embeddings import get_status

                st = get_status()
                be = st.get("backend", "")
                if be == "sentence-transformers":
                    report_lines.append("임베딩 OK")
                elif be == "onnxruntime":
                    report_lines.append("임베딩 ONNX")
                else:
                    self._force_embed_initialization()
                    st = get_status()
                    be = st.get("backend", "")
                    if be in ("sentence-transformers", "onnxruntime"):
                        report_lines.append("임베딩 OK (retry)")
                    else:
                        report_lines.append("임베딩 warm in progress")

                if getattr(self, "local_brain_mgr", None) is not None:
                    if self.local_brain_mgr.is_serve_running():
                        report_lines.append("로컬뇌 OK")
                    else:
                        self.local_brain_mgr.start_serve_if_needed()
                        if self.local_brain_mgr.is_serve_running():
                            report_lines.append("로컬뇌 OK (auto)")
                        else:
                            report_lines.append("로컬뇌 external only")

                from hwido_self_healing import judge_and_recover

                judge_and_recover(
                    self.kernel.memory_manager, hud_log=None, controller=self
                )

                try:
                    from hwido_model_catalog import autonomous_model_freshness_check

                    issues = autonomous_model_freshness_check(
                        self.kernel.memory_manager, self.hud
                    )
                    if issues:
                        report_lines.append(
                            f"모델점검 ⚠ {len(issues)}건 자율 전환"
                        )
                    else:
                        report_lines.append("모델점검 ✅")
                except Exception as e:
                    logger.debug(f"[v40.1 모델점검] {e}")

                from hwido_six_quotients import (
                    TranshumanScale,
                    compute_current_quotients,
                    persist_quotient_snapshot,
                )

                q = compute_current_quotients(self.kernel.memory_manager)
                persist_quotient_snapshot(self.kernel.memory_manager)
                scale = TranshumanScale()
                report_lines.append(
                    f"6Q avg {q.average():.0f} ({scale.label(q.average())})"
                )

                self.hud.append_chat(
                    "[HWIDO] 마스터, 휘도 깨어 준비 완료. " + " · ".join(report_lines),
                    is_user=False,
                )
            except Exception as e:
                logger.debug("[v40 zero-touch] %s", e)

        threading.Thread(
            target=_worker, daemon=True, name="V40ZeroTouchBoot"
        ).start()

    def _initialize_local_brain(self) -> None:
        """v34 — Ollama 자동 부팅·모델 확인."""
        try:
            from hwido_local_brain_manager import get_local_brain_manager

            self.local_brain_mgr = get_local_brain_manager(
                self.kernel.memory_manager, self.hud
            )

            def _boot() -> None:
                time.sleep(2.0)
                mgr = self.local_brain_mgr
                if mgr is None:
                    return
                mgr.start_serve_if_needed()
                model = mgr.ensure_preferred_model()
                if model:
                    logger.info("[OS] 내장 뇌 모델: %s", model)
                    self.hud.append_learning_log(f"[v34] 내장 뇌 준비: {model}")
                lb = getattr(self.brain.router, "local_brain", None)
                if lb is not None:
                    try:
                        loop = asyncio.new_event_loop()
                        asyncio.set_event_loop(loop)
                        loop.run_until_complete(lb.probe(force=True))
                        loop.close()
                    except Exception as e:
                        logger.debug("[OS] local_brain probe: %s", e)
                self._record_v34_progress("A-2_ollama", mgr.is_serve_running())

            threading.Thread(target=_boot, daemon=True, name="LocalBrainBoot").start()
        except Exception as e:
            logger.debug("[OS] v34 local brain: %s", e)

    def _tick_local_brain_health(self) -> None:
        if getattr(self, "local_brain_mgr", None) is None:
            return
        try:
            self.local_brain_mgr.health_check_periodic()
        except Exception as e:
            logger.debug("[OS] local brain health: %s", e)

    def _record_v34_progress(self, key: str, ok: bool) -> None:
        try:
            import json
            from pathlib import Path

            path = Path(__file__).resolve().parent / "logs" / "v34_progress.json"
            path.parent.mkdir(exist_ok=True)
            data: dict = {}
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
            data[key] = {"ok": ok, "ts": time.time()}
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _post_input_cooldown_sec(self) -> float:
        """v39 — 입력 직후 백그라운드 양보(기본 30초)."""
        try:
            return max(
                15.0,
                float(os.getenv("HWIDO_POST_INPUT_COOLDOWN_SEC", "30") or 30),
            )
        except (TypeError, ValueError):
            return 30.0

    def _disconnect_worker_signals(self) -> None:
        """이전 워커 시그널 중복 연결 방지."""
        w = self.worker
        if w is None:
            return
        for sig, slot in (
            (getattr(w, "response_ready", None), self.on_response_ready),
            (getattr(w, "action_log", None), self.hud.append_learning_log),
        ):
            if sig is None:
                continue
            try:
                sig.disconnect(slot)
            except Exception:
                pass

    def _start_chat_worker(self, text: str, stripped: str, channel: str) -> None:
        """일반 대화 — Qt 메인 스레드는 최소 UI만, 추론·DB는 AGIWorker."""
        self._last_user_message = stripped
        self._last_chat_channel = channel
        if self.worker is not None and self.worker.isRunning():
            self.hud.append_learning_log("[SYS] 이전 응답 생성 중 — 입력 보류")
            try:
                self.hud.set_input_enabled(True)
            except Exception:
                pass
            return
        self._thinking = True
        self._last_user_input_ts = time.time()
        self.hud.append_chat(f"[마스터] {text}", is_user=True)
        self._worker_watchdog_fired = False
        self._response_delivered = False
        self._disconnect_worker_signals()
        self.worker = AGIWorker(self.hwido_self, self.kernel, text)
        self.worker.response_ready.connect(self.on_response_ready)
        self.worker.start()
    
    def start_os(self):
        """OS 부팅 - HUD 표시 및 메인 루프 진입"""
        self.hud.show()
        try:
            from hwido_version_registry import current_runtime_version

            logger.info(f"[OS] {current_runtime_version()} 가동")
        except Exception:
            pass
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
                "cerebras": "Cerebras",
                "mistral": "Mistral",
                "cohere": "Cohere",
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
            def _deferred_bootstrap():
                time.sleep(0.35)
                try:
                    from hwido_local_bootstrap import emit_bootstrap_report

                    emit_bootstrap_report(self.hud, self.kernel.memory_manager)
                except Exception as e:
                    logger.debug(f"[OS] 로컬 부트스트랩 점검: {e}")

            threading.Thread(
                target=_deferred_bootstrap, daemon=True, name="BootBootstrap"
            ).start()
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
        def _boot_mind_stack() -> None:
            time.sleep(max(0.5, float(os.getenv("HWIDO_MIND_BOOT_DELAY_SEC", "2") or 2)))
            self._initialize_v36_mind()

        threading.Thread(
            target=_boot_mind_stack, daemon=True, name="BootMindV36"
        ).start()
        try:
            threading.Thread(
                target=self._audit_pdf_corpus_at_boot,
                daemon=True,
                name="PdfCorpusBootAudit",
            ).start()
        except Exception:
            pass
        try:
            from hwido_pdf_knowledge_router import (
                _migrate_chunk_edges_dedup,
                ensure_pdf_graph_tables,
            )

            mm = self.kernel.memory_manager

            def _boot_pdf_graph() -> None:
                try:
                    from hwido_pdf_knowledge_router import (
                        _migrate_chunk_edges_dedup,
                        backfill_chunk_edges,
                        ensure_pdf_graph_tables,
                    )
                    from hwido_resource_governor import subsystem_enabled

                    ensure_pdf_graph_tables(mm.db_path)
                    _migrate_chunk_edges_dedup(mm.db_path)
                    if not subsystem_enabled("pdf_edge_backfill", mm):
                        return
                    pct = mm.get_system_kv("pdf_edges_backfill_progress_pct", "")
                    if pct and pct != "100":
                        try:
                            self.hud.append_learning_log(f"[PDF 백필] 진행률 {pct}%")
                        except Exception:
                            pass
                    if os.getenv(
                        "HWIDO_PDF_EDGES_BACKFILL_ON_BOOT", "0"
                    ).strip().lower() in ("0", "false", "off", "no"):
                        return
                    if mm.get_system_kv("pdf_chunk_edges_backfill_done", "") == "1":
                        return

                    def _backfill_log(msg: str) -> None:
                        try:
                            self.hud.append_learning_log(msg)
                        except Exception:
                            pass

                    try:
                        max_pdfs = int(
                            os.getenv("HWIDO_PDF_EDGES_BACKFILL_MAX", "50") or 50
                        )
                    except (TypeError, ValueError):
                        max_pdfs = 50
                    backfill_chunk_edges(mm, _backfill_log, max_pdfs)
                except Exception as e:
                    logger.debug("[OS] boot pdf graph: %s", e)

            try:
                from hwido_resource_governor import run_background

                run_background("BootPdfGraph", _boot_pdf_graph)
            except Exception:
                threading.Thread(
                    target=_boot_pdf_graph,
                    daemon=True,
                    name="BootPdfGraph",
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
        
        if os.getenv("HWIDO_ZERO_TOUCH_BOOT", "1").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        ):
            self._v40_zero_touch_boot_sequence()
        else:
            self.hud.append_chat("[HWIDO] 마스터, 안녕하세요.", is_user=False)

        try:
            from hwido_linguistic_embodiment import embodiment_enabled

            if embodiment_enabled():
                self.hud.append_chat(
                    "[v42 ✨] 언어 체화 엔진 가동 — 학습 자료를 자기 어조로 흡수합니다.\n\n"
                    "📥 권장: HuggingFace Persona Chat · Korean Idioms (즉시)\n"
                    "💡 !학습 — 통합 학습 | !자료취합 — 능동 수집",
                    is_user=False,
                )
        except Exception:
            pass

        try:
            from hwido_reasoning_embodiment import reasoning_embodiment_enabled

            if reasoning_embodiment_enabled():
                self.hud.append_chat(
                    "[v43 ✨] 추론·연산·주식 체화 엔진 가동 — "
                    "학습 자료에서 도메인 패턴 자동 흡수.\n\n"
                    "📥 !학습 — 전체 학습 | !자료취합 — 웹·파일 수집",
                    is_user=False,
                )
        except Exception:
            pass

        try:
            self.hud.append_chat(
                "[HWIDO] v44 자가 진화 엔진 가동 완료.\n\n"
                "[v44 🌱] 자가 진화 엔진 가동 — 6Q 약점 자동 보강, 임베딩 건강 감시, "
                "지식 그래프 통합.\n"
                "📋 상태 점검: !버전 / !임베딩상태 / !DB상태\n"
                "📊 운영 메트릭: !메트릭\n"
                "🌱 자가 진화: !진화궤적 / !즉시진화\n"
                "🕸️ 지식 그래프: !지식그래프 / !그래프\n"
                "🧹 DB 정리: !DB정리",
                is_user=False,
            )
        except Exception:
            pass
        
        # Discord 부팅 알림(짧게). 끄려면 HWIDO_BOOT_DISCORD=0
        if os.getenv("HWIDO_BOOT_DISCORD", "0").strip().lower() in ("1", "true", "yes", "on"):
            try:
                asyncio.run(self.butler.report("마스터, 안녕하세요."))
            except Exception as e:
                logger.debug(f"[Discord] 부팅 보고 실패: {e}")
        
        self._start_deferred_timers()
        # 초기 상태는 가벼운 캐시만 — heavy 조회는 grace 이후 타이머가 담당
        QTimer.singleShot(
            max(1500, int(os.getenv("HWIDO_HUD_STATUS_BOOT_DELAY_MS", "12000") or 12000) // 2),
            self._refresh_hud_status,
        )

        # Qt 메인 루프
        sys.exit(self.app.exec_())
    
    def handle_user_input(self, text: str, channel: str = "hud"):
        """v34 Zero-Lag: HUD 표시 + 의도 분류(≤5ms) + UnifiedActionWorker."""
        if not text or not text.strip():
            return
        stripped = text.strip()
        self.hud.append_chat(f"[마스터] {stripped}", is_user=True)
        if self.worker is not None and self.worker.isRunning():
            self.hud.append_learning_log("[SYS] 이전 작업 진행 중 — 입력 보류")
            try:
                self.hud.set_input_enabled(True)
            except Exception:
                pass
            return
        self._disconnect_worker_signals()
        from hwido_intent_dispatcher import get_dispatcher

        intent = get_dispatcher(self.kernel.memory_manager).classify_with_sub_intent(
            stripped
        )
        self._thinking = True
        self._last_user_message = stripped
        self._last_chat_channel = channel
        self._last_user_input_ts = time.time()
        try:
            self.kernel.memory_manager.set_system_kv(
                "last_user_input_ts", str(self._last_user_input_ts)
            )
        except Exception:
            pass
        self._worker_watchdog_fired = False
        self._response_delivered = False
        from hwido_unified_worker import UnifiedActionWorker

        self.worker = UnifiedActionWorker(
            self, self.hwido_self, self.kernel, intent, stripped, channel
        )
        self.worker.response_ready.connect(self.on_response_ready)
        self.worker.action_log.connect(self.hud.append_learning_log)
        self.worker.start()
        self._record_v34_progress("zero_lag_dispatch", True)

    def _dispatch_v44_bang_command(
        self,
        text: str,
        stripped: str,
        low_stripped: str,
        channel: str = "hud",
    ) -> bool:
        if low_stripped.startswith("!버전"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_version_registry import build_version_report

                msg = build_version_report()
            except Exception as e:
                msg = f"버전 보고 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return True

        if low_stripped.startswith("!임베딩상태"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_embedding_health import get_monitor

                monitor = get_monitor(self.kernel.memory_manager)
                msg = monitor.get_health_report() if monitor else "모니터 미가동"
            except Exception as e:
                msg = f"임베딩 상태 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return True

        if low_stripped.startswith("!진화궤적") or low_stripped.startswith("!궤적"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_self_evolution_diagnostic import get_engine

                engine = get_engine(self.kernel.memory_manager)
                msg = engine.get_trajectory_report() if engine else "엔진 미가동"
            except Exception as e:
                msg = f"궤적 조회 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return True

        if low_stripped.startswith("!즉시진화"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_self_evolution_diagnostic import get_engine

                engine = get_engine(self.kernel.memory_manager)
                diag = engine.diagnose_and_boost() if engine else None
                if diag:
                    msg = (
                        "자가 진단 완료\n"
                        f"  · 평균: {diag.average:.1f}\n"
                        f"  · 약점: {diag.weakest} ({diag.quotients[diag.weakest.lower()]:.0f})\n"
                        f"  · 강점: {diag.strongest} ({diag.quotients[diag.strongest.lower()]:.0f})\n"
                        f"  · 보강: {diag.boost_action}"
                    )
                else:
                    msg = "진단 실패"
            except Exception as e:
                msg = f"진화 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return True

        if low_stripped.startswith("!메트릭") or low_stripped.startswith("!통계"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_observability import get_collector

                collector = get_collector(self.kernel.memory_manager)
                msg = collector.get_metrics_report() if collector else "수집기 미가동"
            except Exception as e:
                msg = f"메트릭 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return True

        graph_rest = ""
        if low_stripped.startswith("!그래프"):
            graph_rest = stripped[len("!그래프") :].strip().lower()
        if (
            low_stripped.startswith("!지식그래프")
            or low_stripped.startswith("!그래프지식")
            or (low_stripped.startswith("!그래프") and graph_rest in ("", "지식", "지식그래프"))
        ):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_knowledge_graph import KnowledgeGraph

                kg = KnowledgeGraph(self.kernel.memory_manager)
                msg = kg.get_report()
                if low_stripped == "!그래프" or stripped == "!그래프":
                    msg += "\n\n  시각화는 !그래프 전체 / !그래프 시간 / !그래프 의식"
            except Exception as e:
                msg = f"그래프 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return True

        if low_stripped.startswith("!db상태") or low_stripped.startswith("!디비"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_db_governance import get_governor

                governor = get_governor(self.kernel.memory_manager)
                msg = governor.get_db_stats() if governor else "거버너 미가동"
            except Exception as e:
                msg = f"DB 상태 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return True

        if low_stripped.startswith("!db정리"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !DB정리 — 아카이브/패턴 정리/메트릭 정리")

            def _cleanup() -> None:
                try:
                    from hwido_db_governance import get_governor

                    governor = get_governor(self.kernel.memory_manager)
                    if governor:
                        results = governor.run_full_cycle()
                        msg = (
                            "DB 정리 완료\n"
                            f"  · 아카이브: {results['archived_notes']}개\n"
                            f"  · 패턴 정리: {results['pruned_patterns']}개\n"
                            f"  · 메트릭 정리: {results['pruned_metrics']}개\n"
                            f"  · VACUUM: {'완료' if results['vacuumed'] else '미실행'}"
                        )
                    else:
                        msg = "거버너 미가동"
                except Exception as e:
                    msg = f"정리 오류 ({type(e).__name__})"
                self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)

            threading.Thread(target=_cleanup, daemon=True, name="V44DBGovCleanup").start()
            return True

        return False

    def _dispatch_legacy_bang_command(self, text: str, channel: str = "hud") -> str:
        """! 명령 — 워커 스레드 전용 (호환·디버그)."""
        stripped = text.strip()
        low_stripped = stripped.lower()
        if self._dispatch_v44_bang_command(text, stripped, low_stripped, channel=channel):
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

        # C-4: 동일 프로세스 registry에서 resolve_category 실패 스트릭 → DM (반드시 HUD/Discord에서 실행)
        if (
            stripped.startswith("!힐 트리거")
            or stripped.startswith("!힐트리거")
            or low_stripped.startswith("!heal trigger")
        ):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_self_healing import get_global_registry

                reg = get_global_registry(self.kernel.memory_manager)
                if stripped.startswith("!힐 트리거"):
                    rest = stripped[len("!힐 트리거") :].strip()
                elif stripped.startswith("!힐트리거"):
                    rest = stripped[len("!힐트리거") :].strip()
                else:
                    rest = stripped[len("!heal trigger") :].strip()
                cat = (rest.split(None, 1)[0] if rest else "vector_pruner_failed").strip()
                if not cat:
                    cat = "vector_pruner_failed"
                ev = reg.resolve_category(cat, {"ok": False, "source": "master_trigger"})
                n = int(reg._fail_streak.get(cat, 0))
                msg = (
                    f"[힐 트리거] {cat} → {ev.get('status', '?')}"
                    f" (fail_streak={n}, discord_dm={'on' if reg.discord_dm else 'off'})"
                )
            except Exception as e:
                msg = f"힐 트리거 오류 ({type(e).__name__}: {e})"
            self.hud.append_learning_log(msg)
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

        if low_stripped.startswith("!복원"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            target_arg = stripped[len("!복원") :].strip() or "balanced"
            self.hud.append_learning_log(f"· 톤 복원 요청 → {target_arg}")
            try:
                from hwido_master_safety import start_tone_recovery_challenge

                msg = start_tone_recovery_challenge(
                    self.kernel.memory_manager, target_arg
                )
            except Exception as e:
                msg = f"처리 오류: {e}"
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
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
        
        if low_stripped.startswith("!한국어자료") or low_stripped == "!한국어":
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !한국어자료 — 무료 한국어 PDF 자료원 안내")
            try:
                from hwido_korean_corpus_downloader import korean_corpus_guide

                msg = korean_corpus_guide()
            except Exception as e:
                msg = f"한국어 자료 가이드 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if low_stripped.startswith("!번역") or low_stripped.startswith("!한국어자기화"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !번역 — 영문 청크 한국어 자기화 1회 실행")
            self._schedule_translation_batch(max_items=10, hud_result=True)
            return

        if low_stripped.startswith("!한국어가속"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !한국어가속 — 번역 100건 배치")
            self._schedule_translation_batch(max_items=100, hud_result=True)
            return

        if low_stripped.startswith("!한국어상태"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_translation_engine import build_korean_translation_status

                msg = build_korean_translation_status(self.kernel.memory_manager)
            except Exception as e:
                msg = f"오류: {e}"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if low_stripped.startswith("!신경") or low_stripped.startswith("!뇌상태"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_brain_architecture import get_brain_architecture
                from hwido_brain_visualization import save_brain_svg_to_logs

                arch = get_brain_architecture()
                report = arch.detailed_report()
                synapse_report = arch.synapse.get_report()
                svg_path = save_brain_svg_to_logs(self.kernel.memory_manager)
                msg = (
                    f"{report}\n\n[시냅스 결합]\n{synapse_report}\n\n"
                    f"[시각화] {svg_path} (브라우저에서 열기)"
                )
            except Exception as e:
                msg = f"신경 상태를 펼치다 잠깐 막혔어요 ({type(e).__name__})."
            self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
            return

        if low_stripped.startswith("!통찰") or low_stripped.startswith("!발견"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_curiosity_engine import CuriosityEngine

                engine = CuriosityEngine(self.kernel.memory_manager)
                discoveries = engine.get_recent_discoveries(days=7)
                if discoveries:
                    msg = "마스터, 최근 7일 동안 제가 발견한 것들이에요:\n\n"
                    msg += "\n\n".join(discoveries[:5])
                else:
                    msg = engine.recent_insights_report()
            except Exception as e:
                msg = f"통찰을 펼치다 잠깐 막혔어요 ({type(e).__name__})."
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if low_stripped == "!학습" or low_stripped.startswith("!학습 "):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !학습 — PDF·번역·체화 통합 학습 시작")
            self.hud.append_chat(
                "[HWIDO] 통합 학습을 백그라운드에서 시작합니다. "
                "PDF → 언어스킬 → 번역 → 언어/추론/연산/주식 체화 순입니다.",
                is_user=False,
            )

            def _unified_learn() -> None:
                try:
                    from hwido_unified_learning import run_unified_learning

                    msg = run_unified_learning(
                        self.kernel,
                        max_harvest=200,
                        translation_items=40,
                        log_fn=lambda s: self.hud.append_learning_log(s[:100]),
                    )
                except Exception as e:
                    msg = f"통합 학습 오류 ({type(e).__name__})"
                try:
                    self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
                    self.hud.append_learning_log("· !학습 완료")
                except Exception:
                    pass
                try:
                    self.hud.set_input_enabled(True)
                except Exception:
                    pass

            try:
                self.hud.set_input_enabled(False)
            except Exception:
                pass
            threading.Thread(
                target=_unified_learn, daemon=True, name="UnifiedLearn"
            ).start()
            return

        if low_stripped.startswith("!자료취합"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !자료취합 — 웹·OA·URL·소형 파일 능동 수집")
            self.hud.append_chat(
                "[HWIDO] 자료 취합을 시작합니다. "
                "웹 학습·URL 수집·공개 소형 파일 다운로드 후 인제스트합니다.",
                is_user=False,
            )

            def _collect_resources() -> None:
                try:
                    from hwido_resource_collector import collect_all_resources

                    msg = collect_all_resources(
                        self.kernel,
                        log_fn=lambda s: self.hud.append_learning_log(s[:100]),
                    )
                except Exception as e:
                    msg = f"자료 취합 오류 ({type(e).__name__})"
                try:
                    self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
                    self.hud.append_learning_log("· !자료취합 완료")
                except Exception:
                    pass
                try:
                    self.hud.set_input_enabled(True)
                except Exception:
                    pass

            try:
                self.hud.set_input_enabled(False)
            except Exception:
                pass
            threading.Thread(
                target=_collect_resources, daemon=True, name="ResourceCollect"
            ).start()
            return

        if low_stripped.startswith("!언어자료") or low_stripped == "!언어":
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !언어자료 — 자연 대화 자료원 가이드")
            try:
                from hwido_language_resource_guide import build_resource_guide

                msg = build_resource_guide()
            except Exception as e:
                msg = f"자료 가이드 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if low_stripped.startswith("!언어학습"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !언어학습 — 언어 패턴 일괄 추출")

            def _cmd_embodiment() -> None:
                try:
                    from hwido_linguistic_embodiment import LinguisticEmbodimentEngine

                    engine = LinguisticEmbodimentEngine(self.kernel.memory_manager)
                    stats = engine.harvest_from_corpus_batch(max_items=200)
                    corpus_stats = engine.get_corpus_stats()
                    msg = (
                        f"언어 체화 완료\n"
                        f"  · 신규 패턴: {stats.get('patterns_new', 0)}개\n"
                        f"  · 처리 소스: {stats.get('sources', 0)}개\n"
                        f"  · 보유 패턴: opener {corpus_stats.get('opener', 0)}, "
                        f"closer {corpus_stats.get('closer', 0)}, "
                        f"connector {corpus_stats.get('connector', 0)}, "
                        f"idiom {corpus_stats.get('idiom', 0)}"
                    )
                except Exception as e:
                    msg = f"체화 오류 ({type(e).__name__})"
                self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)

            threading.Thread(
                target=_cmd_embodiment, daemon=True, name="EmbodimentHarvest"
            ).start()
            return

        if low_stripped.startswith("!추론자료"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_advanced_resource_guide import build_reasoning_guide

                msg = build_reasoning_guide()
            except Exception as e:
                msg = f"추론 자료 가이드 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if low_stripped.startswith("!연산자료"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_advanced_resource_guide import build_computation_guide

                msg = build_computation_guide()
            except Exception as e:
                msg = f"연산 자료 가이드 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if low_stripped.startswith("!주식자료"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            try:
                from hwido_advanced_resource_guide import build_stock_guide

                msg = build_stock_guide()
            except Exception as e:
                msg = f"주식 자료 가이드 오류 ({type(e).__name__})"
            self.hud.append_chat(f"[HWIDO]\n{msg}", is_user=False)
            return

        if low_stripped.startswith("!추론학습"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)

            def _harvest_reasoning() -> None:
                try:
                    from hwido_reasoning_embodiment import ReasoningEmbodimentEngine

                    engine = ReasoningEmbodimentEngine(self.kernel.memory_manager)
                    stats = engine.harvest_from_corpus_batch(max_items=200)
                    corpus_stats = engine.get_corpus_stats()
                    msg = (
                        f"추론 체화 완료\n"
                        f"  · 신규 패턴: {stats.get('patterns_new', 0)}개\n"
                        f"  · 보유: premise {corpus_stats.get('premise', 0)}, "
                        f"evidence {corpus_stats.get('evidence', 0)}, "
                        f"conclusion {corpus_stats.get('conclusion', 0)}, "
                        f"causal {corpus_stats.get('causal', 0)}"
                    )
                except Exception as e:
                    msg = f"추론 학습 오류 ({type(e).__name__})"
                self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)

            threading.Thread(
                target=_harvest_reasoning, daemon=True, name="ReasoningHarvest"
            ).start()
            return

        if low_stripped.startswith("!연산학습"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)

            def _harvest_computation() -> None:
                try:
                    from hwido_computation_embodiment import ComputationEmbodimentEngine

                    engine = ComputationEmbodimentEngine(self.kernel.memory_manager)
                    stats = engine.harvest_from_corpus_batch(max_items=200)
                    corpus_stats = engine.get_corpus_stats()
                    msg = (
                        f"연산 체화 완료\n"
                        f"  · 신규: {stats.get('skills_new', 0)}\n"
                        f"  · 검증된 수식: {corpus_stats.get('verified', 0)}\n"
                        f"  · 산술 {corpus_stats.get('arithmetic', 0)}, "
                        f"백분율 {corpus_stats.get('percentage', 0)}, "
                        f"한화 {corpus_stats.get('currency_krw', 0)}"
                    )
                except Exception as e:
                    msg = f"연산 학습 오류 ({type(e).__name__})"
                self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)

            threading.Thread(
                target=_harvest_computation, daemon=True, name="ComputationHarvest"
            ).start()
            return

        if low_stripped.startswith("!주식학습"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)

            def _harvest_stock() -> None:
                try:
                    from hwido_stock_embodiment import StockEmbodimentEngine

                    engine = StockEmbodimentEngine(self.kernel.memory_manager)
                    stats = engine.harvest_from_corpus_batch(max_items=200)
                    corpus_stats = engine.get_corpus_stats()
                    msg = (
                        f"주식 체화 완료\n"
                        f"  · 신규 용어: {stats.get('terms_new', 0)}\n"
                        f"  · 평가지표 {corpus_stats.get('valuation', 0)}, "
                        f"기술적 {corpus_stats.get('technical', 0)}, "
                        f"기본적 {corpus_stats.get('fundamental', 0)}, "
                        f"시장 {corpus_stats.get('market', 0)}, "
                        f"리스크 {corpus_stats.get('risk', 0)}"
                    )
                except Exception as e:
                    msg = f"주식 학습 오류 ({type(e).__name__})"
                self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)

            threading.Thread(
                target=_harvest_stock, daemon=True, name="StockHarvest"
            ).start()
            return

        if low_stripped.startswith("!pdf정리") or low_stripped.startswith("!pdf삭제"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            self.hud.append_learning_log("· !pdf정리 — 학습 완료 PDF 스윕")

            def _cmd_pdf_sweep() -> None:
                try:
                    from hwido_local_pdf_corpus import sweep_completed_local_pdfs

                    msg = sweep_completed_local_pdfs(self.kernel.memory_manager)
                except Exception as e:
                    msg = f"처리 오류: {e}"
                self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)

            threading.Thread(target=_cmd_pdf_sweep, daemon=True).start()
            return

        if low_stripped.startswith("!로컬pdf학습") or low_stripped.startswith("!pdf학습"):
            self.hud.append_chat(f"[마스터] {text}", is_user=True)
            if not self._pdf_ingest_lock.acquire(blocking=False):
                self.hud.append_chat(
                    "[HWIDO] 로컬 PDF 학습이 이미 진행 중입니다. 잠시 후 다시 시도해 주세요.",
                    is_user=False,
                )
                return

            def _cmd_pdf() -> None:
                try:
                    msg = self.kernel.toolbox.execute("ingest_local_pdf_corpus")
                except Exception as e:
                    msg = f"처리 오류: {e}"
                try:
                    self.hud.append_chat(f"[HWIDO] {msg}", is_user=False)
                    self.hud.append_learning_log("· 로컬 PDF 폴더 스캔·인제스트")
                except Exception:
                    pass
                finally:
                    try:
                        self._pdf_ingest_lock.release()
                    except Exception:
                        pass

            threading.Thread(target=_cmd_pdf, daemon=True, name="LocalPdfCmd").start()
            return "로컬 PDF 학습을 백그라운드에서 시작했어요."

        return self._handle_chat_via_worker_fallback(text, stripped, channel)

    def _handle_chat_via_worker_fallback(
        self, text: str, stripped: str, channel: str
    ) -> str:
        """미매칭 ! 명령 → 일반 대화 (워커 스레드 내 동기)."""
        from hwido_intent_dispatcher import IntentClassification
        from hwido_unified_worker import UnifiedActionWorker

        w = UnifiedActionWorker(
            self,
            self.hwido_self,
            self.kernel,
            IntentClassification(
                "chat", 0.5, "_chat_handler", {"raw": stripped}, False
            ),
            stripped,
            channel,
        )
        return w._handle_chat()

    def on_response_ready(self, response: str):
        """Brain 응답 수신 → HUD 출력 + (Discord 발화면) 동일 본문을 Discord로 전송."""
        if getattr(self, "_response_delivered", False):
            return
        if response == "__LEGACY_UI_HANDLED__":
            self._response_delivered = True
            self._thinking = False
            try:
                self.hud.set_input_enabled(True)
            except Exception:
                pass
            return
        self._response_delivered = True
        try:
            from hwido_output_sanitizer import v38_sanitize_for_master

            response = v38_sanitize_for_master(
                response or "", getattr(self, "_last_user_message", "") or ""
            )
        except Exception:
            pass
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
        try:
            self.hud.set_input_enabled(True)
        except Exception:
            pass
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
            self.local_brain_health_timer.stop()
            self.neural_timer.stop()
            self._restart_coalesce_timer.stop()
        except Exception:
            pass
        if getattr(self, "local_brain_mgr", None) is not None:
            try:
                self.local_brain_mgr.shutdown()
            except Exception:
                pass
        for obj, stop_name in (
            (getattr(self, "embed_health_monitor", None), "stop_monitoring"),
            (getattr(self, "self_evolution_engine", None), "stop_loop"),
            (getattr(self, "metrics_collector", None), "stop_flush_loop"),
            (getattr(self, "db_governor", None), "stop_loop"),
        ):
            if obj is None:
                continue
            try:
                getattr(obj, stop_name)()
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
    
    def _schedule_translation_batch(
        self, max_items: int = 5, hud_result: bool = False
    ) -> None:
        """v32.14 — 영문 청크 한국어 자기화 배치(백그라운드)."""

        def _work() -> None:
            try:
                import asyncio
                from hwido_translation_engine import TranslationEngine

                engine = TranslationEngine(
                    self.kernel.memory_manager,
                    getattr(self.brain, "router", None),
                )
                loop = asyncio.new_event_loop()
                try:
                    stats = loop.run_until_complete(
                        engine.process_batch(max_items=max_items)
                    )
                finally:
                    loop.close()
                if hud_result:
                    self.hud.append_chat(
                        "[HWIDO] 한국어 자기화 완료\n"
                        f"  · 대상 영문 청크: {stats.get('found', 0)}건\n"
                        f"  · LLM 번역: {stats.get('translated_llm', 0)}건\n"
                        f"  · 사전 매핑: {stats.get('translated_glossary', 0)}건\n"
                        f"  · 자기화 저장: {stats.get('imprinted', 0)}건",
                        is_user=False,
                    )
                elif stats.get("imprinted"):
                    self.hud.append_learning_log(
                        f"[번역] 한국어 자기화 +{stats['imprinted']}건"
                    )
            except Exception as e:
                if hud_result:
                    self.hud.append_chat(
                        f"[HWIDO] 번역 배치 오류: {type(e).__name__}: {e}",
                        is_user=False,
                    )
                logger.debug("[번역] 배치: %s", e)

        threading.Thread(
            target=_work, daemon=True, name="TranslateBatch"
        ).start()

    def _audit_pdf_corpus_at_boot(self) -> None:
        """부팅 후 PDF 경로·활성 권수·DB 청크 일관 점검 — '폴더 비어 있음' 오해 방지."""
        try:
            delay = float(os.getenv("HWIDO_PDF_AUDIT_BOOT_DELAY_SEC", "8") or 8)
        except (TypeError, ValueError):
            delay = 8.0
        if self._in_boot_grace():
            delay = max(delay, self._boot_grace_sec() * 0.5)
        time.sleep(max(3.0, delay))
        try:
            from hwido_local_pdf_corpus import (
                describe_pdf_corpus_state,
                format_pdf_status_line,
                publish_ingest_task_progress,
            )

            mm = self.kernel.memory_manager
            publish_ingest_task_progress(mm)
            line = format_pdf_status_line(mm)
            logger.info(line)
            try:
                self.hud.append_learning_log(line)
            except Exception:
                pass
            st = describe_pdf_corpus_state(mm)
            mm.set_system_kv("hwido_pdf_corpus_audit_ts", str(time.time()))
            mm.set_system_kv("hwido_pdf_active_count", str(st["active"]))
            mm.set_system_kv("hwido_pdf_db_chunks", str(st["db_pdf_chunks"]))
            if int(st["active"]) > 0:
                try:
                    from hwido_system_load import defer_heavy_learning

                    if not defer_heavy_learning(mm):
                        self._schedule_local_pdf_ingest(verbose_hud=True)
                except Exception:
                    self._schedule_local_pdf_ingest(verbose_hud=True)
            elif int(st["db_pdf_chunks"]) > 0 and int(st["active"]) == 0:
                try:
                    self.hud.append_learning_log(
                        "[PDF] 활성 파일 0 — DB 청크는 유지 중(학습 완료·폴더 비움). "
                        "신규 PDF 넣으면 이어 받습니다."
                    )
                except Exception:
                    pass
        except Exception as e:
            logger.debug("[OS] PDF corpus audit: %s", e)

    def _schedule_language_skill_ingest(self, verbose_hud: bool = False) -> None:
        """언어 스킬 JSON — PDF와 분리·저부하 백그라운드."""
        try:
            from hwido_language_skill_corpus import language_skill_ingest_enabled

            if not language_skill_ingest_enabled():
                return
        except Exception:
            return
        lock = getattr(self, "_lang_skill_ingest_lock", None)
        if lock is None:
            lock = threading.Lock()
            self._lang_skill_ingest_lock = lock
        if not lock.acquire(blocking=False):
            return

        def _work() -> None:
            try:
                result = self.kernel.toolbox.execute("ingest_language_skill_corpus")
                if result and verbose_hud and not result.startswith("⏸️"):
                    logger.info(f"[언어스킬] {result}")
                    try:
                        self.hud.append_learning_log(f"[언어] {result[:90]}")
                    except Exception:
                        pass
            except Exception as e:
                logger.debug(f"[언어스킬] {e}")
            finally:
                try:
                    lock.release()
                except Exception:
                    pass

        try:
            from hwido_resource_governor import run_background

            run_background("LanguageSkillIngest", _work)
        except Exception:
            threading.Thread(
                target=_work, daemon=True, name="LanguageSkillIngest"
            ).start()

    def _schedule_local_pdf_ingest(self, verbose_hud: bool = False) -> None:
        """로컬 PDF 인제스트를 백그라운드에서 실행 — 자율 루프·HUD 메인 스레드 블로킹 방지."""
        try:
            from hwido_system_load import defer_heavy_learning

            if defer_heavy_learning(self.kernel.memory_manager):
                logger.debug("[로컬 PDF] UI 부하 — 인제스트 스킵")
                return
        except Exception:
            pass
        if not self._pdf_ingest_lock.acquire(blocking=False):
            logger.debug("[로컬 PDF] 이전 인제스트 진행 중 — 이번 주기 스킵")
            return

        def _work() -> None:
            try:
                pdf_result = self.kernel.toolbox.execute("ingest_local_pdf_corpus")
                logger.info(f"[로컬 PDF] {pdf_result}")
                try:
                    from hwido_local_pdf_corpus import (
                        _delete_after_ingest_enabled,
                        sweep_completed_local_pdfs,
                    )

                    if _delete_after_ingest_enabled():
                        sweep_msg = sweep_completed_local_pdfs(
                            self.kernel.memory_manager
                        )
                        if sweep_msg and "0건" not in sweep_msg:
                            logger.info(f"[로컬 PDF sweep] {sweep_msg}")
                except Exception as sweep_e:
                    logger.debug(f"[로컬 PDF sweep] {sweep_e}")
                if verbose_hud and pdf_result and not pdf_result.startswith("⏸️"):
                    try:
                        self.hud.append_learning_log(f"[PDF] {pdf_result[:100]}")
                    except Exception:
                        pass
            except Exception as e:
                logger.debug(f"[로컬 PDF] {e}")
            finally:
                try:
                    self._pdf_ingest_lock.release()
                except Exception:
                    pass

        try:
            from hwido_resource_governor import run_background

            run_background("LocalPdfIngest", _work)
        except Exception:
            threading.Thread(target=_work, daemon=True, name="LocalPdfIngest").start()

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
    
    def _select_organic_goal(self, ego_state: dict, domain_mastery: dict) -> Optional[dict]:
        """LP 기반 정체·신선 도메인 몬테카를로 선택. 실패 시 None → ROT 폴백."""
        if self.lp_tracker is None:
            return None
        try:
            import random

            self.lp_tracker.sync_from_db()
            pri = self.lp_tracker.domain_priority()
            if not pri:
                return None
            stale = [d for d, p in pri.items() if p < 0.05]
            fresh = [d for d, p in pri.items() if p >= 0.15]
            if not stale and not fresh:
                return None
            best_f: Optional[tuple] = None
            best_s: Optional[tuple] = None
            curiosity = float(ego_state.get("curiosity", 50) or 50) / 100.0
            for _ in range(100):
                if fresh:
                    d = random.choice(fresh)
                    ev = pri.get(d, 0.0) * random.uniform(0.85, 1.15)
                    if best_f is None or ev > best_f[0]:
                        best_f = (ev, d)
                if stale:
                    d = random.choice(stale)
                    ev = (1.0 - pri.get(d, 0.0) + curiosity) * random.uniform(0.85, 1.15)
                    if best_s is None or ev > best_s[0]:
                        best_s = (ev, d)
            pick_domain = None
            if best_f and best_s:
                pick_domain = best_f[1] if best_f[0] > best_s[0] * 1.15 else best_s[1]
            elif best_f:
                pick_domain = best_f[1]
            elif best_s:
                pick_domain = best_s[1]
            if not pick_domain:
                return None
            gen = self.kernel.autonomy.goal_generator
            base = gen.rot_goal_for_domain(pick_domain)
            if not base:
                base = {
                    "goal": f"유기 학습: {pick_domain}",
                    "domain": pick_domain,
                    "priority": "MEDIUM",
                    "leverage": 5.5,
                    "focus_phrase": "",
                }
            base = dict(base)
            base["organic"] = True
            base["goal"] = f"유기 학습: {base.get('goal', pick_domain)}"
            return base
        except Exception as e:
            logger.debug("[자율 학습] organic goal: %s", e)
            return None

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
                if last_input > 0 and (time.time() - last_input) < self._post_input_cooldown_sec():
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

                try:
                    from hwido_linguistic_embodiment import autonomous_embodiment_tick

                    emb_msg = autonomous_embodiment_tick(
                        self.kernel.memory_manager, cycle=cycle
                    )
                    if emb_msg and _verbose_hud:
                        self.hud.append_learning_log(f"[v42 체화] {emb_msg}")
                except Exception as e:
                    logger.debug("[v42 체화] %s", e)

                try:
                    from hwido_reasoning_embodiment import autonomous_reasoning_tick
                    from hwido_computation_embodiment import autonomous_computation_tick
                    from hwido_stock_embodiment import autonomous_stock_tick

                    if cycle % 3 == 0:
                        for msg in (
                            autonomous_reasoning_tick(
                                self.kernel.memory_manager, cycle=cycle
                            ),
                            autonomous_computation_tick(
                                self.kernel.memory_manager, cycle=cycle
                            ),
                            autonomous_stock_tick(
                                self.kernel.memory_manager, cycle=cycle
                            ),
                        ):
                            if msg and _verbose_hud:
                                self.hud.append_learning_log(f"[v43 체화] {msg}")
                except Exception as e:
                    logger.debug("[v43 도메인 체화] %s", e)

                try:
                    from hwido_knowledge_graph import autonomous_kg_tick

                    if cycle % 5 == 0:
                        kg_msg = autonomous_kg_tick(self.kernel.memory_manager)
                        if kg_msg and _verbose_hud:
                            self.hud.append_learning_log(f"[v44 KG] {kg_msg}")
                except Exception as e:
                    logger.debug("[v44 KG] %s", e)

                if cycle % 100 == 0:
                    try:
                        from hwido_persona import adapt_persona_from_learning, decay_unused_traits

                        decay_unused_traits(self.kernel.memory_manager)
                        adapt_persona_from_learning(self.kernel.memory_manager)
                    except Exception:
                        pass
                try:
                    from hwido_curiosity_engine import CuriosityEngine, curiosity_engine_enabled

                    if curiosity_engine_enabled():
                        ins = CuriosityEngine(
                            self.kernel.memory_manager, self.brain.router
                        ).run_autonomous_tick(cycle)
                        if ins and _verbose_hud:
                            self.hud.append_learning_log(f"[호기심] {ins[:90]}")
                except Exception as e:
                    logger.debug("[Curiosity] tick: %s", e)
                if cycle % 50 == 0:
                    try:
                        from hwido_curiosity_engine import CuriosityEngine

                        discovery = CuriosityEngine(
                            self.kernel.memory_manager
                        ).imprint_daily_discovery()
                        if discovery and _verbose_hud:
                            self.hud.append_learning_log(
                                f"[v34 발견] {discovery[:80]}"
                            )
                    except Exception as e:
                        logger.debug("[Curiosity] daily: %s", e)
                try:
                    from hwido_relational_memory import check_due_promises

                    for line in check_due_promises(self.kernel.memory_manager):
                        if _verbose_hud:
                            self.hud.append_learning_log(f"[관계] {line[:80]}")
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
                
                # 3. 자율 목표 생성 (유기 호기심 우선, 실패 시 ROT)
                goals = self.kernel.autonomy.generate_goals(
                    ego_state, domain_mastery, self.kernel.memory_manager
                )
                organic = self._select_organic_goal(ego_state, domain_mastery)
                if organic:
                    goals = [organic] + [
                        g for g in goals if g.get("domain") != organic.get("domain")
                    ]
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
                try:
                    from hwido_learning_policy import (
                        autonomous_web_learning_enabled,
                        broad_autonomous_learning_enabled,
                        learning_focus_mode_enabled,
                    )

                    if learning_focus_mode_enabled() or not autonomous_web_learning_enabled():
                        cap = 0
                    else:
                        cap = 6 if broad_autonomous_learning_enabled() else 2
                except ImportError:
                    cap = 2
                n_goals = min(cap, len(goals)) if goals else 0
                try:
                    from hwido_learning_policy import focus_goals_disabled

                    _no_focus = focus_goals_disabled()
                except ImportError:
                    _no_focus = False
                for goal in goals[:n_goals]:
                    domain = goal.get("domain", "general")
                    fp = None if _no_focus else (goal.get("focus_phrase") or "").strip() or None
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
                    from hwido_learning_policy import (
                        autonomous_news_digest_enabled,
                        focus_goals_disabled,
                    )

                    if autonomous_news_digest_enabled():
                        if focus_goals_disabled():
                            ftopics = None
                        else:
                            ftopics = self.kernel.memory_manager.get_learning_focus_topics(
                                3
                            )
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
                    self._schedule_local_pdf_ingest(verbose_hud)
                    every = max(
                        2,
                        int(
                            os.getenv("HWIDO_LANGUAGE_SKILL_INGEST_EVERY_N_CYCLES", "3")
                            or 3
                        ),
                    )
                    if cycle % every == 0:
                        self._schedule_language_skill_ingest(verbose_hud)

                if self._embed_parallel_with_learning():
                    try:
                        from hwido_embed_accelerator import run_learning_embed_pulse

                        def _embed_pulse() -> None:
                            try:
                                run_learning_embed_pulse(
                                    self.kernel.memory_manager,
                                    hud_log=self.hud.append_learning_log,
                                )
                            except Exception as ex:
                                logger.debug("[임베딩·습득병행] %s", ex)

                        threading.Thread(
                            target=_embed_pulse,
                            daemon=True,
                            name="EmbedLearnPulse",
                        ).start()
                    except Exception as e:
                        logger.debug("[임베딩·습득병행] %s", e)

                if (
                    os.getenv("HWIDO_TRANSLATION_ENGINE", "1").strip().lower()
                    in ("1", "true", "yes", "on")
                ):
                    try:
                        from hwido_translation_engine import (
                            _translation_auto_enabled,
                            _translation_batch_size,
                        )

                        if _translation_auto_enabled():
                            self._schedule_translation_batch(
                                max_items=_translation_batch_size(),
                                hud_result=False,
                            )
                    except Exception:
                        self._schedule_translation_batch(max_items=8, hud_result=False)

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

                try:
                    from hwido_six_quotients import persist_quotient_snapshot

                    q = persist_quotient_snapshot(self.kernel.memory_manager)
                    if q and cycle % 50 == 0:
                        logger.info(
                            "[6Q] IQ=%.1f EQ=%.1f AQ=%.1f CQ=%.1f MQ=%.1f FQ=%.1f",
                            q.iq,
                            q.eq,
                            q.aq,
                            q.cq,
                            q.mq,
                            q.fq,
                        )
                except Exception as e:
                    logger.debug("[6Q] snapshot: %s", e)
                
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
                
                try:
                    from hwido_neural_nexus import NeuralNexus, nexus_enabled

                    if nexus_enabled():
                        NeuralNexus(
                            self.kernel, self.brain, self.hwido_self, self.hud
                        ).run_full_circuit(cycle)
                except Exception as e:
                    logger.debug("[뇌격] circuit: %s", e)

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
def _apply_boot_policies(memory_manager: Any) -> None:
    """커널 MemoryManager 1회만 — throwaway DB 이중 초기화 제거."""
    try:
        from hwido_learning_policy import (
            apply_learning_focus_policy,
            apply_master_policy,
            learning_focus_mode_enabled,
        )

        if learning_focus_mode_enabled():
            apply_learning_focus_policy(memory_manager)
        elif (os.getenv("HWIDO_BROAD_AUTONOMOUS_LEARNING", "0") or "0").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        ):
            apply_master_policy(memory_manager)
    except Exception:
        pass
    try:
        from hwido_learning_policy import learning_focus_mode_enabled
        from hwido_pdf_ingest_policy import apply_pdf_fast_policy, pdf_fast_ingest_enabled

        if pdf_fast_ingest_enabled() and not learning_focus_mode_enabled():
            apply_pdf_fast_policy(memory_manager)
    except Exception:
        pass
    try:
        from hwido_sentient_policy import apply_sentient_policy

        apply_sentient_policy(memory_manager)
    except Exception:
        pass


def start_os():
    """OS 부팅 (hwido_launcher.py에서 호출)"""
    from dotenv import load_dotenv

    load_dotenv()
    try:
        from hwido_runtime_env import load_runtime_overrides

        load_runtime_overrides()
    except Exception:
        pass

    controller = HwidoOSController()
    try:
        _apply_boot_policies(controller.kernel.memory_manager)
    except Exception:
        pass
    try:
        n = controller.brain.router.reload_cloud_api_keys()
        names = controller.brain.router.active_cloud_provider_names()
        if n:
            logger.info("[OS] 클라우드 API %d개 — %s", n, ", ".join(names))
    except Exception:
        pass
    controller.start_os()


if __name__ == "__main__":
    start_os()
