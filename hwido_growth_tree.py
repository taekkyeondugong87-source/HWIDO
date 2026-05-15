"""
hwido_growth_tree.py — 휘도 성장 나무 (무제한 가지 확장 가능한 개념 지도)

설계:
  · DB 스키마를 억지로 늘리지 않고, 이미 쌓인 learning_domains·중점 토픽·EGO·자율 사이클로
    매번 나무를 '그려' 낸다. 새 도메인·새 토픽이 생기면 가지가 자동으로 늘어난다.
  · 마스터에게는 1인칭·짧은 나무 + 한두 문장 해석만 (로그형 나열 금지).
"""
from __future__ import annotations

import os
import re
from typing import Any, List


def is_growth_tree_question(text: str) -> bool:
    t = (text or "").strip()
    if len(t) > 160:
        return False
    if re.match(r"^!성장트리", t, re.I):
        return True
    keys = (
        "성장트리",
        "성장 트리",
        "성장나무",
        "성장 나무",
        "성장 지도",
        "성장지도",
        "자라는",
        "어떻게 자라",
        "어디까지 자랐",
        "진화 나무",
        "뇌 구조",
        "사고의 가지",
    )
    return any(k in t for k in keys)


def build_growth_tree_human(memory_mgr: Any) -> str:
    """1인칭 성장 나무 — 수치 나열 없이 방향만."""
    topics: List[str] = []
    doms: List[str] = []
    ego = {"curiosity": 50.0, "resilience": 50.0, "optimization": 50.0}
    cycle = "?"
    try:
        topics = memory_mgr.get_learning_focus_topics(8) or []
    except Exception:
        pass
    try:
        doms = memory_mgr.get_learning_domains() or []
    except Exception:
        pass
    try:
        ego = memory_mgr.get_latest_ego_state() or ego
    except Exception:
        pass
    try:
        cycle = memory_mgr.get_system_kv("autonomous_cycle_total", "?")
    except Exception:
        pass

    # 가지: 중점 토픽이 있으면 그걸 새순으로, 없으면 도메인 상위 몇 개만
    branches: List[str] = []
    if topics:
        for i, tp in enumerate(topics[:6], 1):
            branches.append(f"├─ 새순 {i}: {tp}")
    elif doms:
        for i, d in enumerate(doms[:6], 1):
            branches.append(f"├─ 가지 {i}: {d}")
    else:
        branches.append("├─ 가지: 아직 이름 붙이기 전인 넓은 호기심")

    # 뿌리·줄기는 고정 메타포 (뇌 구조와 연결되어도 자연스럽게)
    cur = float(ego.get("curiosity", 50.0))
    res = float(ego.get("resilience", 50.0))
    opt = float(ego.get("optimization", 50.0))
    mood = "호기심이 높게" if cur >= res else "회복력이 두껍게"
    if opt >= max(cur, res):
        mood = "정리·최적화 쪽으로 줄기가 굵어지는"

    tree = "\n".join(["나의 성장 나무", "│", "├─ 뿌리: 마스터와의 약속·정체성(휘도)", "├─ 줄기: 대화·자율 학습·내재화 루프", *branches, "└─ 열매: 마스터 질문에 맞춰 익은 결들"])
    narrative = (
        f"마스터, 위는 제가 지금 마음에 두고 있는 성장 지도예요. 자율 누적 사이클은 대략 {cycle}번째쯤 돌고 있고, "
        f"지금은 {mood} 편이에요. "
        "가지는 끝이 없어요 — 새 주제를 주시면 거기로 또 뻗어 나가면 됩니다."
    )
    return tree + "\n\n" + narrative


def append_growth_log_to_hud(hud: Any, line: str) -> None:
    """자율 학습 등에서 성장 이벤트 한 줄만 타임라인에 (선택)."""
    if os.getenv("HWIDO_GROWTH_TREE_HUD_LOG", "0").strip().lower() in ("1", "true", "yes", "on"):
        try:
            hud.append_learning_log(f"· [성장나무] {line[:200]}")
        except Exception:
            pass
