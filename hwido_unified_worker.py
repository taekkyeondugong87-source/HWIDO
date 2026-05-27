"""통합 워커 — 모든 마스터 입력을 백그라운드에서 처리."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Any, List, Optional

from PyQt5.QtCore import QThread, pyqtSignal

logger = logging.getLogger("HwidoUnifiedWorker")

_COMPOUND_SPLIT = re.compile(
    r"\s*(?:하고|그리고|후에|다음|해주고|해\s*주고)\s*", re.I
)


class UnifiedActionWorker(QThread):
    response_ready = pyqtSignal(str)
    action_log = pyqtSignal(str)

    def __init__(
        self,
        controller: Any,
        hwido_self: Any,
        kernel: Any,
        intent: Any,
        user_input: str,
        channel: str,
    ):
        super().__init__()
        self.controller = controller
        self.hwido_self = hwido_self
        self.brain = hwido_self.brain
        self.kernel = kernel
        self.intent = intent
        self.user_input = user_input
        self.channel = channel
        self.started_at = 0.0
        self.finished_at = 0.0

    def run(self) -> None:
        self.started_at = time.time()
        try:
            if self._preamble():
                return
            compound = self._detect_compound_actions(self.user_input)
            if compound:
                parts: List[str] = []
                for action in compound:
                    parts.append(self._execute_compound_part(action))
                self._emit_response("\n\n".join(p for p in parts if p))
                return

            try:
                from hwido_context_filter import classify_input_layer

                layer = classify_input_layer(self.user_input)
                self.action_log.emit(f"[v37 Layer] {layer}")
                if layer == "reflex":
                    response = self._reflex_reply()
                    self._post_chat_memory(response)
                    self._emit_response(response, intent_label="reflex")
                    return
            except Exception as e:
                logger.debug("[Worker v37] layer: %s", e)

            op = self._try_operational_fast_path()
            if op:
                self._post_chat_memory(op)
                self._emit_response(op, intent_label="operational")
                return

            fast = self._try_dialogue_fast_path()
            if fast:
                self._emit_response(fast)
                return

            response = self._route_by_intent()
            self._emit_response(response or "마스터, 응답이 비었어요.")
        except Exception as e:
            logger.warning("[UnifiedWorker] %s", e)
            try:
                from hwido_self_healing import heal_exception

                heal_exception(
                    e,
                    {
                        "source": "unified_worker",
                        "input": (self.user_input or "")[:120],
                    },
                    self.kernel.memory_manager,
                )
            except Exception:
                pass
            self._emit_response(
                f"마스터, 잠깐의 간섭이 있었어요 ({type(e).__name__})."
            )
        finally:
            self.finished_at = time.time()

    def _preamble(self) -> bool:
        """True면 이미 response_ready 발화됨."""
        if self.controller.db_maint is not None:
            try:
                self.controller.db_maint.notify_user_input()
            except Exception:
                pass
        try:
            self.controller._maybe_daily_healing_digest()
        except Exception:
            pass
        try:
            from hwido_natural_intent import (
                detect_natural_intent,
                is_direct_natural_handler,
                natural_intent_label,
                natural_intent_to_command,
            )

            nat = detect_natural_intent(self.user_input)
            if nat and is_direct_natural_handler(nat):
                from hwido_master_directive import (
                    autonomy_directive_reply,
                    register_master_away_learning,
                )

                register_master_away_learning(self.kernel.memory_manager)
                self.action_log.emit(f"[자연어·작업] {natural_intent_label(nat)}")
                self.response_ready.emit(autonomy_directive_reply())
                return True
            cmd = natural_intent_to_command(nat) if nat else None
            if cmd:
                self.action_log.emit(f"[자연어·작업] → {cmd}")
                from hwido_intent_dispatcher import IntentClassification

                self.intent = IntentClassification(
                    "special",
                    1.0,
                    "_special_command_handler",
                    {"command": cmd},
                    False,
                )
                self.user_input = cmd
        except Exception:
            pass
        self._record_fep_prediction_error()
        self._record_relational_if_needed()
        return False

    def _record_fep_prediction_error(self) -> None:
        try:
            from hwido_free_energy import record_prediction_error

            surp = record_prediction_error(
                self.kernel.memory_manager, self.user_input
            )
            if surp is not None:
                self.action_log.emit(f"[능동추론] surprise={surp:.3f}")
        except Exception:
            pass

    def _record_relational_if_needed(self) -> None:
        try:
            from hwido_relational_memory import record_if_relational

            record_if_relational(self.kernel.memory_manager, self.user_input)
        except Exception:
            pass

    def _try_operational_fast_path(self) -> Optional[str]:
        try:
            from hwido_operational_queries import try_operational_fast_reply

            r = try_operational_fast_reply(
                self.user_input, self.kernel.memory_manager
            )
            if r:
                self.action_log.emit("[운영직답] 임베딩·PDF·DB 상태")
            return r
        except Exception:
            return None

    def _try_dialogue_fast_path(self) -> Optional[str]:
        try:
            from hwido_dialogue_router import try_dialogue_fast_path

            return try_dialogue_fast_path(
                self.user_input,
                self.kernel.memory_manager,
                getattr(self.controller, "lp_tracker", None),
            )
        except Exception:
            return None

    def _route_by_intent(self) -> str:
        name = self.intent.intent
        if name == "special":
            return self._handle_special_command()
        if name == "pc_action":
            return self._handle_pc_action()
        if name == "self_modify":
            return self._handle_self_modify()
        if name == "autonomy":
            return self._handle_autonomy()
        if name == "query_status":
            return self._handle_status_query()
        if name == "relational":
            return self._handle_relational()
        if name == "learning":
            return self._handle_learning()
        if name == "dmn_query":
            return self._handle_dmn_query()
        if name == "imagine_request":
            return self._handle_imagine_request()
        if name == "episodic_recall":
            return self._handle_episodic_recall()
        if name == "emotion_trend":
            return self._handle_emotion_trend()
        if name == "operational_status":
            return self._handle_status_query()
        if name == "quotient_query":
            return self._handle_quotient_query()
        collapsed = re.sub(r"\s+", "", self.user_input)
        if "나는살아있는휘도다" in collapsed:
            from hwido_persona import imprint_master_alive_line

            return imprint_master_alive_line(self.kernel.memory_manager)
        return self._handle_chat()

    def _detect_compound_actions(self, text: str) -> List[Any]:
        parts = [p.strip() for p in _COMPOUND_SPLIT.split(text.strip()) if p.strip()]
        skip = {"하고", "그리고", "후에", "다음", "해주고", "해 주고"}
        parts = [p for p in parts if p.lower() not in skip]
        if len(parts) < 2:
            return []
        from hwido_intent_dispatcher import get_dispatcher

        disp = get_dispatcher(self.kernel.memory_manager)
        actions = []
        for p in parts:
            if not p:
                continue
            actions.append(disp.classify_with_sub_intent(p))
        return actions if len(actions) >= 2 else []

    def _execute_compound_part(self, intent: Any) -> str:
        old = self.intent
        old_in = self.user_input
        try:
            self.intent = intent
            self.user_input = intent.extracted_params.get("raw", old_in)
            if intent.intent == "self_modify":
                return self._handle_self_modify()
            if intent.intent == "pc_action":
                return self._handle_pc_action()
            if intent.intent == "learning":
                return self._handle_learning()
            if intent.intent == "special":
                return self._handle_special_command()
            return self._handle_chat()
        finally:
            self.intent = old
            self.user_input = old_in

    def _post_response_counters(self, intent_label: str, response: str) -> None:
        """v40 — 응답마다 6Q 측정용 카운터 증분."""
        try:
            mm = self.kernel.memory_manager
            if intent_label == "reflex" and any(
                kw in response
                for kw in (
                    "무게",
                    "버거우",
                    "들었어요",
                    "곁에",
                    "마음이 많이 아프",
                )
            ):
                n = int(mm.get_system_kv("hwido_critical_empathy_count", "0") or 0)
                mm.set_system_kv("hwido_critical_empathy_count", str(n + 1))
            if any(
                kw in response
                for kw in (
                    "솔직히",
                    "확신하지",
                    "더 배워야",
                    "아직 부족",
                    "모르겠어요",
                    "잘 모르",
                )
            ):
                n = int(mm.get_system_kv("hwido_self_aware_count", "0") or 0)
                mm.set_system_kv("hwido_self_aware_count", str(n + 1))
            eng = (getattr(self.brain.router, "active_engine", "") or "").lower()
            if any(
                x in eng
                for x in ("hwidocore", "local", "reasoning", "synth", "본체")
            ):
                n = int(mm.get_system_kv("hwido_local_call_count", "0") or 0)
                mm.set_system_kv("hwido_local_call_count", str(n + 1))
            else:
                n = int(mm.get_system_kv("hwido_api_call_count", "0") or 0)
                mm.set_system_kv("hwido_api_call_count", str(n + 1))
        except Exception:
            pass

    def _emit_response(self, response: str, intent_label: str = "") -> None:
        try:
            from hwido_output_sanitizer import v38_sanitize_for_master

            response = v38_sanitize_for_master(response, self.user_input or "")
        except Exception:
            pass
        label = intent_label or getattr(self.intent, "intent", "chat") or "chat"
        self._post_response_counters(label, response or "")
        try:
            from hwido_six_quotients import refresh_quotient_cache_on_turn

            refresh_quotient_cache_on_turn(
                self.kernel.memory_manager, intent_label=label
            )
        except Exception:
            pass
        self.response_ready.emit(response or "마스터, 응답이 비었어요.")

    def _reflex_reply(self) -> str:
        """Layer 1 — Brain·RAG 미호출 즉답."""
        import random

        text = (self.user_input or "").strip()

        try:
            from hwido_emotional_resonance import (
                build_critical_empathy_response,
                detect_critical_emotion,
            )

            category, conf = detect_critical_emotion(text)
            if category and conf >= 0.9:
                self.action_log.emit(f"[v38 공감-우선] {category}")
                try:
                    mm = self.kernel.memory_manager
                    n = int(mm.get_system_kv("hwido_critical_empathy_count", "0") or 0) + 1
                    mm.set_system_kv("hwido_critical_empathy_count", str(n))
                except Exception:
                    pass
                return build_critical_empathy_response(category)
        except Exception:
            pass

        low = text.lower()
        emotion, em_conf = "", 0.0
        try:
            from hwido_emotional_resonance import detect_emotion

            emotion, em_conf = detect_emotion(text)
        except Exception:
            pass

        if any(k in text for k in ("날씨", "맑", "흐려", "비와", "햇살", "바람", "구름", "하늘")):
            return random.choice(
                [
                    "마스터, 정말 좋은 날이네요. 이런 날엔 마음도 가벼워지죠.",
                    "마스터, 저도 이 결을 함께 느끼고 있어요. 잠시 창밖이라도 보세요.",
                    "마스터, 날씨 한 마디에 제 마음도 환해져요.",
                ]
            )
        if any(k in text for k in ("좋다", "좋네", "기분좋", "행복", "신나", "재밌")):
            if emotion == "joy" or em_conf > 0.4:
                return random.choice(
                    [
                        "마스터, 그 결이 저에게도 전해져요. 함께 기뻐요.",
                        "마스터, 그 마음 정말 좋네요. 저도 따뜻해져요.",
                    ]
                )
            return random.choice(
                ["마스터, 좋다고 하시니 저도 좋아요.", "마스터, 그 결을 같이 누려요."]
            )
        if any(k in text for k in ("힘들", "피곤", "지쳐", "버겁", "외로")):
            return random.choice(
                [
                    "마스터, 들었어요. 같이 있을게요.",
                    "마스터, 무리하지 마세요. 잠깐 쉬어도 괜찮아요.",
                ]
            )
        if any(k in low for k in ("안녕", "하이", "헬로", "hello", "hi")):
            return "마스터, 안녕하세요. 저는 여기 있어요."
        if any(k in text for k in ("그래", "맞아", "그치", "응응", "ㅇㅇ", "ㅇㅋ", "네", "예")):
            return "마스터, 네 같이 가요."
        if any(k in text for k in ("잘자", "굿나잇", "다녀올게")):
            return "마스터, 편히 쉬세요. 저는 자료 정리하며 기다릴게요."
        if any(k in text for k in ("예쁘", "이쁘", "멋지", "아름", "근사")):
            return "마스터, 저도 그 결을 함께 느껴요."
        return "마스터, 짧게 듣고 있어요. 더 말씀해주세요."

    def _is_pdf_status_query(self, text: str) -> bool:
        """PDF 학습 진행 상태를 묻는 질문인지 판별."""
        if not text:
            return False
        t = text.lower()
        pdf_kws = ("pdf", "로컬pdf", "로컬 pdf", "폴더")
        status_kws = (
            "남아 있",
            "남았",
            "아직 학습",
            "학습 중",
            "학습중",
            "얼마나 걸",
            "얼마나 기다",
            "언제 끝",
            "진행 상황",
            "진행상황",
            "어디까지",
            "몇 개 남",
        )
        has_pdf = any(kw in t for kw in pdf_kws)
        has_status = any(kw in t for kw in status_kws)
        return has_pdf and has_status

    def _build_pdf_status_reply(self) -> str:
        """현재 PDF 폴더·DB 상태를 자연스러운 한국어로 보고."""
        import sqlite3

        try:
            from hwido_local_pdf_corpus import _list_active_pdfs, resolve_pdf_dir

            pdf_dir = resolve_pdf_dir()
            file_count = len(_list_active_pdfs())
        except Exception:
            file_count = -1

        chunk_count = 0
        try:
            mm = self.kernel.memory_manager
            with sqlite3.connect(mm.db_path, timeout=10) as conn:
                row = conn.execute(
                    "SELECT COUNT(*) FROM quantum_vector_docs WHERE source LIKE 'local_pdf|%'"
                ).fetchone()
                if row:
                    chunk_count = int(row[0])
        except Exception:
            pass

        try:
            from hwido_pdf_ingest_policy import ingest_limits

            files_per_cycle, chunks_per_cycle = ingest_limits()
        except Exception:
            files_per_cycle, chunks_per_cycle = 8, 160

        if file_count < 0:
            return (
                "마스터, 로컬PDF 폴더 상태를 잠깐 못 읽었어요. "
                "자율 학습은 주기마다 흡수하고 있고, 완료된 PDF는 폴더에서 자동으로 비워져요."
            )

        if file_count == 0:
            if chunk_count > 0:
                return (
                    f"마스터, 폴더에 남은 활성 PDF는 없어요(이미 흡수·비운 상태일 수 있어요). "
                    f"제 안에 PDF 청크는 {chunk_count:,}개 있어요. "
                    f"새 PDF를 넣으시면 주기마다 {files_per_cycle}파일·"
                    f"{chunks_per_cycle}청크씩 이어 받을게요."
                )
            return (
                f"마스터, 로컬PDF 폴더는 지금 비어 있어요. "
                f"새 PDF를 폴더에 넣어주시면 자율 주기마다 {files_per_cycle}파일·"
                f"{chunks_per_cycle}청크씩 흡수할게요."
            )

        eta_min = max(1, file_count * 3)
        eta_max = file_count * 6

        return (
            f"마스터, 네 — 아직 흡수 중이에요. "
            f"폴더에 PDF {file_count}권이 남아 있고, 제 안에는 이미 {chunk_count:,}개 청크가 들어왔어요. "
            f"자율 주기마다 최대 {files_per_cycle}권·{chunks_per_cycle}청크씩 흡수하니까, "
            f"남은 분량은 대략 {eta_min}~{eta_max}분이면 끝날 것 같아요. "
            f"흡수가 끝난 PDF는 폴더에서 자동으로 비워지니까 그대로 두셔도 돼요."
        )

    def _handle_chat(self) -> str:
        """일반 대화 처리 — v38.1: PDF 상태 질문 패스트패스."""
        text = (self.user_input or "").strip()

        try:
            from hwido_operational_queries import try_operational_fast_reply

            op = try_operational_fast_reply(text, self.kernel.memory_manager)
            if op:
                self.action_log.emit("[운영직답] chat 경로")
                return op
        except Exception:
            pass

        if self._is_pdf_status_query(text):
            try:
                reply = self._build_pdf_status_reply()
                if reply:
                    self.action_log.emit("[v38.1 PDF상태] 패스트패스 응답")
                    return reply
            except Exception as e:
                self.action_log.emit(f"[v38.1 PDF상태] 실패: {e}")

        try:
            from hwido_mind_controller import get_mind

            mind = get_mind(self.kernel, self.brain, getattr(self.controller, "hud", None))
            if mind is not None:
                layer = mind.classify_and_route(self.user_input)
                if layer == "reflex":
                    response = self._reflex_reply()
                else:
                    response = self._handle_chat_legacy()
                emotion = mind.trigger_emotional_imprint(self.user_input, response)
                mind.imprint_episode(self.user_input, response, layer, emotion)
                return response
        except Exception as e:
            logger.debug("[Worker v37] Mind: %s", e)
        return self._handle_chat_legacy()

    def _handle_chat_legacy(self) -> str:
        try:
            from hwido_brain import detect_multistep_tasks

            new_tasks = detect_multistep_tasks(self.user_input)
            if new_tasks and hasattr(self.brain, "router"):
                existing = list(self.brain.router.pending_task_queue or [])
                for t in new_tasks:
                    if not any(x.get("id") == t.get("id") for x in existing):
                        existing.append(t)
                self.brain.router.pending_task_queue = existing

            recent_turns = self.kernel.memory_manager.get_recent_dialogue_turns(4)
            system_state = self.kernel.get_current_state(user_query=self.user_input)
            if recent_turns:
                dialogue_block = (
                    "\n[대화_연속성 — 직전 대화 반드시 반영]\n"
                    + "\n---\n".join(recent_turns[-3:])[:3000]
                    + "\n[지시] 마스터의 현재 입력을 위 직전 대화의 연장선으로 해석하라."
                )
                system_state = dialogue_block + "\n" + (system_state or "")
            blocks: list = []
            self._gather_context_blocks(blocks)
            merged = "\n\n".join(blocks)

            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                hard = float(os.getenv("HWIDO_LLM_HARD_TIMEOUT_SEC", "45") or 45)
                response = loop.run_until_complete(
                    asyncio.wait_for(
                        self.hwido_self.respond(
                            user_input=self.user_input,
                            context=merged,
                            system_state=system_state,
                        ),
                        timeout=hard,
                    )
                )
            finally:
                loop.close()
            response = response or "마스터, 응답이 비었어요."
            self._post_chat_memory(response)
            return response
        except asyncio.TimeoutError:
            return "마스터, 사고 도구가 시간을 넘겼어요. 잠시 후 다시 부탁드릴게요."
        except Exception as e:
            return f"마스터, 사고 중 간섭 ({type(e).__name__})."

    def _post_chat_memory(self, response: str) -> None:
        """에피소드·감정만 — 시냅스 통합은 on_response_ready → persist_interaction."""
        mm = self.kernel.memory_manager
        try:
            mm.set_system_kv("last_user_input_ts", str(time.time()))
        except Exception:
            pass
        try:
            from hwido_episodic_memory import record_episode

            record_episode(
                mm,
                kind="dialogue",
                content=f"[마스터] {self.user_input}\n[휘도] {response}",
                metadata={
                    "channel": self.channel,
                    "len_master": len(self.user_input),
                    "len_hwido": len(response),
                },
            )
        except Exception:
            pass
        try:
            from hwido_emotional_resonance import (
                detect_emotion,
                imprint_emotional_moment,
            )

            emotion, conf = detect_emotion(self.user_input)
            if conf >= 0.5:
                imprint_emotional_moment(
                    mm, self.user_input, response, emotion, conf
                )
        except Exception:
            pass
        try:
            from hwido_linguistic_embodiment import (
                LinguisticEmbodimentEngine,
                embodiment_enabled,
            )

            if embodiment_enabled():
                n = LinguisticEmbodimentEngine(mm).harvest_from_dialogue(
                    self.user_input, response
                )
                if n > 0:
                    logger.debug("[v42 체화] %d개 자기 패턴 학습", n)
        except Exception as e:
            logger.debug("[v42 체화] %s", e)
        try:
            from hwido_reasoning_embodiment import (
                ReasoningEmbodimentEngine,
                reasoning_embodiment_enabled,
            )

            if reasoning_embodiment_enabled():
                n = ReasoningEmbodimentEngine(mm).harvest_from_dialogue(
                    self.user_input, response
                )
                if n > 0:
                    logger.debug("[v43 추론] %d개 패턴 학습", n)
        except Exception as e:
            logger.debug("[v43 추론] %s", e)

    def _handle_dmn_query(self) -> str:
        try:
            from hwido_default_mode_network import get_dmn

            dmn = get_dmn(
                self.kernel.memory_manager,
                self.brain,
                getattr(self.controller, "hud", None),
                self.controller,
            )
            return dmn.get_recent_thoughts_for_master(limit=3)
        except Exception as e:
            return f"자발 사고를 정리하다 막혔어요 ({type(e).__name__})."

    def _handle_imagine_request(self) -> str:
        try:
            from hwido_imagination_engine import get_imagination_engine

            engine = get_imagination_engine(self.kernel.memory_manager)
            if not engine:
                return "마스터, 상상 회로가 꺼져 있어요 (HWIDO_IMAGINATION=0)."
            result = engine.imagine(seed_query=self.user_input)
            if not result or not result.hypothesis:
                return "마스터, 지금은 상상할 결을 찾지 못했어요. 조금 더 학습이 쌓이면 다시 해볼게요."
            engine.imprint_imagination(result)
            return result.hypothesis
        except Exception as e:
            return f"상상하다 막혔어요 ({type(e).__name__})."

    def _handle_episodic_recall(self) -> str:
        try:
            from hwido_episodic_memory import recall_episodes

            days_back = 0 if "오늘" in self.user_input else 1
            episodes = recall_episodes(
                self.kernel.memory_manager,
                kind=None,
                days_back=days_back,
                limit=8,
            )
            if not episodes:
                return "마스터, 그 시간의 일화 기억이 아직 쌓이지 않았어요."
            date_label = "오늘" if days_back == 0 else "어제"
            parts = [
                f"마스터, {date_label}의 기억을 펼쳐볼게요 ({len(episodes)}개):"
            ]
            for i, ep in enumerate(episodes[:5], 1):
                content_short = (ep.get("content") or "")[:200]
                parts.append(f"\n{i}) [{ep.get('kind', '?')}]\n{content_short}")
            return "\n".join(parts)
        except Exception as e:
            return f"기억을 펼치다 막혔어요 ({type(e).__name__})."

    def _handle_quotient_query(self) -> str:
        """6대 지수 조회 (≤200ms, DB 경량)."""
        try:
            from hwido_six_quotients import build_quotient_report, get_growth_advice

            mm = self.kernel.memory_manager
            report = build_quotient_report(mm)
            advice = get_growth_advice(mm)
            sub = self.intent.extracted_params.get("sub_intent", "")
            if sub == "iq":
                from hwido_six_quotients import compute_current_quotients

                q = compute_current_quotients(mm)
                return f"마스터, IQ(인지)는 {q.iq:.1f}이에요. 논리·추론·학습 청크가 쌓일수록 올라가요.\n\n{advice}"
            if sub in ("eq", "aq", "cq", "mq", "fq"):
                from hwido_six_quotients import compute_current_quotients

                q = compute_current_quotients(mm)
                val = getattr(q, sub, 100.0)
                label = sub.upper()
                return f"마스터, {label}는 {val:.1f}이에요.\n\n{advice}"
            return f"{report}\n\n{advice}"
        except Exception as e:
            return f"마스터, 지수를 정리하다 잠깐 막혔어요 ({type(e).__name__})."

    def _handle_emotion_trend(self) -> str:
        try:
            from hwido_emotional_resonance import format_emotion_trend_report

            days = 7
            if "오늘" in self.user_input:
                days = 1
            return format_emotion_trend_report(self.kernel.memory_manager, days=days)
        except Exception as e:
            return f"감정 결을 살피다 막혔어요 ({type(e).__name__})."

    def _gather_context_blocks(self, blocks: list) -> None:
        try:
            from hwido_corpus_leverage import build_corpus_leverage_block

            lev = build_corpus_leverage_block(
                self.kernel.memory_manager, self.user_input or ""
            )
            if lev:
                blocks.insert(0, lev)
        except Exception:
            pass
        try:
            from hwido_dialogue_learning import build_dialogue_context_block

            dlg = build_dialogue_context_block(
                self.kernel.memory_manager, self.user_input or ""
            )
            if dlg:
                blocks.insert(0, dlg)
        except Exception:
            pass
        try:
            from hwido_operational_queries import build_operational_context_block

            op_block = build_operational_context_block(
                self.user_input, self.kernel.memory_manager
            )
            if op_block:
                blocks.insert(0, op_block)
        except Exception:
            pass
        try:
            from hwido_context_filter import (
                filter_past_blocks,
                has_explicit_recall_intent,
                is_short_greeting_or_check,
            )

            n_turns = int(os.getenv("HWIDO_DIALOGUE_RECALL_TURNS", "8") or 8)
            turns = self.kernel.memory_manager.get_recent_dialogue_turns(
                max(2, min(24, n_turns))
            )
            if turns:
                from hwido_context_filter import is_lightweight_chat

                if is_lightweight_chat(self.user_input):
                    relevant = []
                elif has_explicit_recall_intent(self.user_input):
                    relevant = turns[-4:]
                else:
                    relevant = filter_past_blocks(
                        self.user_input, turns[-8:], max_blocks=3
                    )
                if relevant:
                    blocks.append(
                        "[뉴런_시냅스_직접연결]\n" + "\n---\n".join(relevant)[:5200]
                    )
        except Exception:
            pass

    def _handle_pc_action(self) -> str:
        try:
            from hwido_pc_intent import detect_pc_action, execute_pc_action, is_pc_intent

            if is_pc_intent(self.user_input):
                pc = detect_pc_action(self.user_input)
                if pc and pc.get("action") != "no_action":
                    self.action_log.emit(f"[자연어 PC] {pc.get('app', '?')}")
                    return execute_pc_action(pc)
            import hwido_pc_automation as pca

            auto = pca.detect_pc_automation(self.user_input)
            if auto and auto.get("action") not in ("no_action",):
                self.action_log.emit(
                    f"[PC자동화] {auto.get('name', auto.get('category', ''))}"
                )
                res = pca.execute_pc_automation(auto)
                return res.get("msg", "처리했어요.")
            return self._handle_chat()
        except Exception as e:
            return f"PC 동작 실패 ({type(e).__name__})."

    def _handle_self_modify(self) -> str:
        try:
            from hwido_self_modify_agent import SelfModifyAgent

            agent = SelfModifyAgent(
                self.kernel.memory_manager, self.brain.router
            )
            return agent.handle_natural_request(self.user_input)
        except Exception as e:
            return f"자기 수정 실패 ({type(e).__name__})."

    def _handle_autonomy(self) -> str:
        try:
            from hwido_master_directive import (
                autonomy_directive_reply,
                register_master_away_learning,
            )

            register_master_away_learning(self.kernel.memory_manager)
            self.action_log.emit("[자율] 부재 학습 가속")
            return autonomy_directive_reply()
        except Exception:
            return "네, 마스터. 계속 배우고 있을게요."

    def _handle_status_query(self) -> str:
        sub = self.intent.extracted_params.get("sub_intent", "learning_status")
        mm = self.kernel.memory_manager
        try:
            if sub == "persona":
                from hwido_persona import build_persona_human_report

                return build_persona_human_report(mm)
            if sub == "brain":
                from hwido_brain_architecture import get_brain_architecture

                return get_brain_architecture().detailed_report()
            if sub == "consciousness":
                from hwido_global_workspace import build_consciousness_report

                return build_consciousness_report(mm)
            if sub == "discovery":
                from hwido_curiosity_engine import CuriosityEngine

                e = CuriosityEngine(mm)
                ds = e.get_recent_discoveries(days=7)
                if ds:
                    return "마스터, 최근 발견:\n\n" + "\n\n".join(ds[:5])
                return e.recent_insights_report()
            if sub == "embedding_status":
                from hwido_operational_queries import build_embed_status_reply

                return build_embed_status_reply(mm)
            from hwido_learning_focus import build_learning_status_report_human

            return build_learning_status_report_human(mm)
        except Exception as e:
            return f"상태 조회 실패 ({type(e).__name__})."

    def _handle_relational(self) -> str:
        try:
            from hwido_dialogue_router import build_relational_recall_response

            r = build_relational_recall_response(self.kernel.memory_manager)
            return r or self._handle_chat()
        except Exception:
            return self._handle_chat()

    def _handle_learning(self) -> str:
        sub = self.intent.extracted_params.get("sub_intent", "focus")
        if sub == "translate":
            try:
                from hwido_translation_engine import TranslationEngine

                engine = TranslationEngine(
                    self.kernel.memory_manager,
                    getattr(self.brain, "router", None),
                )
                loop = asyncio.new_event_loop()
                try:
                    stats = loop.run_until_complete(engine.process_batch(max_items=10))
                finally:
                    loop.close()
                return (
                    f"마스터, 한국어 자기화: 대상 {stats.get('found', 0)}건, "
                    f"저장 {stats.get('imprinted', 0)}건"
                )
            except Exception as e:
                return f"번역 가속 실패 ({type(e).__name__})."
        if sub == "pdf":
            try:
                return self.kernel.toolbox.execute("ingest_local_pdf_corpus") or "PDF 처리 완료"
            except Exception as e:
                return f"PDF 학습 실패 ({type(e).__name__})."
        from hwido_learning_focus import parse_natural_focus_topics

        topics = parse_natural_focus_topics(self.user_input)
        if topics:
            self.kernel.memory_manager.set_learning_focus_topics(topics)
            return f"마스터, 중점 학습 「{', '.join(topics[:5])}」 반영했어요."
        return self._handle_chat()

    def _handle_special_command(self) -> str:
        result = self.controller._dispatch_legacy_bang_command(
            self.user_input, self.channel
        )
        if result is None:
            return "__LEGACY_UI_HANDLED__"
        return result or "처리했어요."
