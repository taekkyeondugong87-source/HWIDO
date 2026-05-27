"""hwido_language_resource_guide.py — v42 한국어 자연 대화 자료 가이드."""
from __future__ import annotations

LANGUAGE_RESOURCES = {
    "huggingface_natural_dialogue": {
        "name": "HuggingFace Korean Persona Chat (자연 대화)",
        "url": "https://huggingface.co/datasets/ANTEGRAL/korean-persona-chat-v1",
        "size": "~1MB JSON",
        "license": "공개",
        "download_method": "git lfs clone or huggingface-cli download",
        "instructions": [
            "1. https://huggingface.co/datasets/ANTEGRAL/korean-persona-chat-v1 접속",
            "2. Files and versions 탭 → JSON/CSV 다운로드",
            "3. local_corpus/language_skill/persona_chat.json 으로 저장",
        ],
        "priority": 5,
    },
    "huggingface_role_playing": {
        "name": "HuggingFace 한국어 롤플레잉 대화",
        "url": "https://huggingface.co/datasets/huggingface-KREW/korean-role-playing",
        "size": "~5MB",
        "license": "공개",
        "instructions": [
            "1. 위 URL 접속, 4개 세부 데이터셋 확인",
            "2. csv/json 다운로드 → local_corpus/language_skill/role_playing/",
        ],
        "priority": 5,
    },
    "huggingface_safe_conversation": {
        "name": "한국어 안전 대화 (성균관대-VAIV)",
        "url": "https://huggingface.co/datasets/jojo0217/korean_safe_conversation",
        "size": "~2MB",
        "license": "연구 공개",
        "instructions": [
            "1. URL 접속 → Files 다운로드",
            "2. local_corpus/language_skill/safe_conversation.json",
        ],
        "priority": 4,
    },
    "huggingface_koculture": {
        "name": "EXAONE KoCulture (신조어·유행어·밈)",
        "url": "https://huggingface.co/huggingface-KREW/EXAONE-3.5-7.8B-Instruct-KoCulture",
        "size": "~3MB",
        "license": "공개",
        "instructions": [
            "1. URL → Dataset 탭",
            "2. local_corpus/language_skill/koculture.json",
        ],
        "priority": 4,
    },
    "huggingface_korean_idioms": {
        "name": "한국어 속담 (NLI 데이터셋)",
        "url": "https://huggingface.co/datasets/psyche/korean_idioms",
        "size": "<1MB",
        "license": "공개",
        "instructions": [
            "1. URL → csv 다운로드",
            "2. local_corpus/language_skill/korean_idioms.json (변환 필요)",
        ],
        "priority": 5,
    },
    "aihub_emotion_dialogue": {
        "name": "AI Hub 감성 대화 말뭉치 (27만 문장)",
        "url": "https://aihub.or.kr/aihubdata/data/view.do?dataSetSn=86",
        "size": "수십 MB",
        "license": "AI 학습 무료 (회원가입 + 신청)",
        "instructions": [
            "1. AI Hub 회원가입 (https://aihub.or.kr)",
            "2. 데이터셋 신청 → 승인 후 다운로드 (1-3일)",
            "3. local_corpus/language_skill/aihub_emotion/",
        ],
        "priority": 5,
        "note": "한국어 자연 대화의 보고 — 강력 추천",
    },
    "kli_corpus": {
        "name": "국립국어원 모두의 말뭉치",
        "url": "https://kli.korean.go.kr/corpus",
        "size": "수십 GB",
        "license": "공공누리 4유형 (사전 승인)",
        "instructions": [
            "1. 회원가입 → 본인인증",
            "2. 말뭉치 선택 → 신청 → 승인 후 다운로드",
            "3. local_corpus/language_skill/kli/",
        ],
        "priority": 4,
    },
    "github_korean_corpora": {
        "name": "Open Korean NLP 통합 코퍼스 (Korpora)",
        "url": "https://github.com/ko-nlp/Open-korean-corpora",
        "size": "변동",
        "license": "각 데이터셋별",
        "instructions": [
            "1. pip install Korpora",
            "2. Korpora.fetch('nikl_messenger', root_dir='./local_corpus/language_skill/')",
        ],
        "priority": 4,
    },
    "github_kli_sejong": {
        "name": "세종 말뭉치 (역사·고전·문법)",
        "url": "https://github.com/coolengineer/sejong-corpus",
        "size": "~1GB",
        "license": "교육·연구 무료",
        "instructions": [
            "1. git clone 또는 ZIP 다운로드",
            "2. 결과물을 local_corpus/language_skill/sejong/ 에 복사",
        ],
        "priority": 3,
    },
}


def build_resource_guide() -> str:
    lines = ["🗣️ [HWIDO v42 한국어 자연 대화 자료 가이드]\n"]
    lines.append("⚡ 즉시 받을 수 있는 무료 자료 (우선순위 ★ 많을수록 추천):\n")

    sorted_resources = sorted(
        LANGUAGE_RESOURCES.items(),
        key=lambda x: -x[1]["priority"],
    )

    for _key, info in sorted_resources:
        stars = "★" * info["priority"]
        lines.append(f"{stars} {info['name']}")
        lines.append(f"   URL: {info['url']}")
        lines.append(f"   크기: {info['size']} · {info['license']}")
        if info.get("note"):
            lines.append(f"   📌 {info['note']}")
        lines.append("   다운로드 방법:")
        for step in info["instructions"]:
            lines.append(f"     {step}")
        lines.append("")

    lines.append("\n🎯 권장 다운로드 순서 (마스터 작업):")
    lines.append("1. ★★★★★ HuggingFace Persona Chat (1MB, 즉시) — 자연 대화 기반")
    lines.append("2. ★★★★★ HuggingFace Role Playing (5MB, 즉시) — 다양한 페르소나")
    lines.append("3. ★★★★★ Korean Idioms (1MB, 즉시) — 속담·관용구")
    lines.append("4. ★★★★★ AI Hub 감성 대화 (회원가입 + 1-3일) — 가장 큰 효과")
    lines.append("5. ★★★★ KoCulture (신조어) — 시대감각 보완")
    lines.append("\n💾 저장 경로: local_corpus/language_skill/[파일명].json")
    lines.append("📥 다운로드 후: 자동 인제스트 (3주기 내) 또는 HUD에서 !언어학습")

    return "\n".join(lines)
