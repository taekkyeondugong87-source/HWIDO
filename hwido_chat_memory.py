"""
hwido_chat_memory.py — HUD/Discord 대화를 시냅스(뉴런 직결)·EGO에 통합.
기존 커널/브레인 구조를 바꾸지 않고, 상위 OS 컨트롤러에서 호출한다.
대화는 quantum_vector_docs에 영속되며, 재부팅 후 HUD 복원·LLM 연속 블록으로 재주입된다.
"""
import os
import logging

logger = logging.getLogger("HwidoChatMemory")


def chat_memory_enabled() -> bool:
    v = os.getenv("HWIDO_CHAT_MEMORY", "1").strip().lower()
    return v not in ("0", "false", "off", "no")


def persist_interaction(memory_manager, user_text: str, assistant_text: str, channel: str = "hud") -> None:
    """
    대화 한 턴을 SQLite(quantum_vector_docs) + 도메인 synapse(시냅스) + EGO 수치에 반영.
    Chroma가 켜져 있으면 add_vector_memory 경로에서 벡터 저장도 시도된다.
    """
    if not chat_memory_enabled() or memory_manager is None:
        return
    u = (user_text or "").strip()
    a = (assistant_text or "").strip()
    if len(u) < 1 and len(a) < 1:
        return
    blob = f"[마스터]\n{u[:3500]}\n\n[HWIDO]\n{a[:3500]}"
    if len(blob.strip()) < 10:
        return
    ch = (channel or "hud").strip().lower()
    if ch not in ("hud", "discord"):
        ch = "hud"
    try:
        memory_manager.add_vector_memory(blob[:2000], source="synapse_dialogue", domain="synapse")
    except Exception as e:
        logger.debug(f"[ChatMemory] 벡터/문서 저장 실패: {e}")
        return
    try:
        from hwido_learning_cycle import compute_ego_deltas, integrate_turn_after_response
        
        ego = memory_manager.get_latest_ego_state()
        dcu, dre, dop = compute_ego_deltas(u, a)
        cu = min(100.0, float(ego.get("curiosity", 50.0)) + dcu)
        re_ = min(100.0, float(ego.get("resilience", 50.0)) + dre)
        op = min(100.0, float(ego.get("optimization", 50.0)) + dop)
        memory_manager.save_ego_state(cu, re_, op)
        integrate_turn_after_response(memory_manager, u, a, ch)
        try:
            from hwido_dialogue_learning import internalize_turn_after_chat

            internalize_turn_after_chat(memory_manager, u, a, ch)
        except Exception:
            pass
    except Exception as e:
        logger.debug(f"[ChatMemory] EGO/통합 후처리 실패: {e}")
    try:
        memory_manager.log_autonomous_action(
            "synapse",
            "SYNAPSE_FIRE",
            "INFO",
            f"channel={ch} user_chars={len(u)}",
        )
    except Exception:
        pass
