#!/bin/bash
# HWIDO v25.0 빠른 시작 스크립트 (Linux/Mac)

echo "╔══════════════════════════════════════════════════════════╗"
echo "║  HWIDO v25.0 빠른 시작                                   ║"
echo "╚══════════════════════════════════════════════════════════╝"

# 1. Python 버전 확인
echo ""
echo "[1/4] Python 버전 확인..."
python_version=$(python3 --version 2>&1 | awk '{print $2}')
echo "Python $python_version 발견"

# 2. 의존성 설치
echo ""
echo "[2/4] 의존성 설치..."
python3 -m pip install -r requirements.txt --quiet

# 3. .env 파일 확인
echo ""
echo "[3/4] .env 파일 확인..."
if [ ! -f ".env" ]; then
    echo "GEMINI_API_KEY=" > .env
    echo "DISCORD_BOT_TOKEN=" >> .env
    echo "DISCORD_CHANNEL_ID=" >> .env
    echo "MASTER_DISCORD_ID=" >> .env
    echo "  ✅ .env 템플릿 생성됨"
    echo "  ⚠️  .env 파일을 편집하여 API 키를 입력하세요!"
else
    echo "  ✅ .env 파일 존재"
fi

# 4. 부팅
echo ""
echo "[4/4] HWIDO v25.0 부팅..."
echo ""
python3 hwido_launcher.py
