# HWIDO v25.0 완전 설치 가이드

---

## I. 시스템 요구사항

```
OS:     Windows 10/11, macOS 12+, Linux (Ubuntu 22.04+)
Python: 3.10 이상 (필수)
RAM:    8GB 이상 권장
Disk:   2GB 여유 공간
```

---

## II. 설치 단계 (5분)

### 1. Python 설치 확인

```bash
python --version
# 출력: Python 3.10.x 이상이어야 함

# Python 3.10 미만이면 최신 버전 설치
# Windows: https://www.python.org/downloads/
# macOS: brew install python@3.10
# Linux: sudo apt install python3.10
```

### 2. 프로젝트 폴더 준비

```bash
# 저장소 클론 또는 배포 ZIP 해제 후 프로젝트 루트로 이동
mkdir hwido && cd hwido
# 이 디렉터리에 hwido_launcher.py, hwido_main.py, requirements.txt 등이 있어야 합니다.
```

포함되는 주요 파일 예시:

- `hwido_launcher.py`, `hwido_main.py`, `hwido_kernel.py`, `hwido_brain.py`
- `hwido_autonomy.py`, `hwido_resilience.py`, `hwido_ui_hud.py`, `hwido_discord.py`
- `hwido_self_evolve.py`, `hwido_multimodal.py`, `hwido_remote_api.py`, `hwido_voice.py`
- `hwido_sprite_bridge.py`, `neural_network_traffic_monitor.py`, `requirements.txt`
- `README.md`, `INSTALLATION_GUIDE.md`, `env_template.txt`

### 3. (선택) 구 배포본에서 `*_v25.py`를 쓰는 경우

파일명에 `_v25`가 남아 있으면 `import hwido_main` 등이 실패합니다. 아래로 접미사를 제거한 뒤 이 가이드의 다음 단계로 진행하세요.

```bash
for f in *_v25.py; do mv "$f" "${f/_v25/}"; done
test -f requirements_v25.txt && mv requirements_v25.txt requirements.txt
```

**Windows PowerShell:**

```powershell
Get-ChildItem -Filter "*_v25.py" | Rename-Item -NewName { $_.Name -replace '_v25', '' }
if (Test-Path requirements_v25.txt) { Rename-Item requirements_v25.txt requirements.txt }
```

### 4. 의존성 설치 (자동)

```bash
# 방법 1: 런처가 자동 설치 (권장)
python hwido_launcher.py
# 런처가 부족한 패키지를 자동으로 설치합니다

# 방법 2: 수동 설치
pip install -r requirements.txt
```

### 5. .env 파일 설정

런처 첫 실행 시 자동으로 `.env` 템플릿이 생성됩니다.

```bash
# .env 파일 편집
nano .env  # 또는 메모장으로 열기
```

**최소 설정 (.env):**
```env
GEMINI_API_KEY=your_gemini_api_key_here
```

**전체 설정 (옵션):**
```env
# 필수
GEMINI_API_KEY=your_gemini_api_key_here

# Discord 원격 제어 (옵션)
DISCORD_BOT_TOKEN=your_bot_token_here
DISCORD_CHANNEL_ID=your_channel_id_here
MASTER_DISCORD_ID=your_user_id_here

# 백업 AI (옵션)
GROQ_API_KEY=your_groq_key_here
OPENROUTER_API_KEY=your_openrouter_key_here
```

---

## III. API 키 발급 방법

### Gemini API (필수)

1. https://aistudio.google.com/apikey 접속
2. "Create API Key" 클릭
3. 생성된 키를 `.env`의 `GEMINI_API_KEY`에 입력

### Discord Bot (옵션)

1. https://discord.com/developers/applications 접속
2. "New Application" → 봇 생성
3. "Bot" 탭 → "Reset Token" → 토큰 복사
4. `.env`의 `DISCORD_BOT_TOKEN`에 입력
5. 봇을 서버에 초대 (OAuth2 → URL Generator)

---

## IV. 부팅 및 검증

### 1. 첫 부팅

```bash
python hwido_launcher.py
```

**예상 출력:**
```
╔══════════════════════════════════════════════════════════╗
║  HWIDO v25.0 "MAGNUS Sovereign Lifeform" — Launcher     ║
║  완전 자율 AGI 운영체제 - 제약 없는 성장 모드           ║
╚══════════════════════════════════════════════════════════╝

[런처] ✅ 의존성 확인 완료
[런처] ✅ .env 템플릿 생성
[런처] 🚀 HWIDO v25.0 부팅 중...

[Kernel] v25.0 Sovereign Kernel 초기화
[HwidoBrain] v25.0 양자 신경망 코어 가동 — 활성 엔진: Gemini 2.5 Flash
[Autonomy] v25.0 MAGNUS Sovereign Coordinator 가동
[Resilience] v25.0 자가 치유 엔진 가동
[OS] v25.0 Apex AGI Nexus 컨트롤러 초기화 완료
```

### 2. HUD 확인

- PyQt5 창이 자동으로 뜹니다
- 상단에 "✅ 대기 | CPU X% | RAM X% | VDB X개 | 엔진: Gemini 2.5 Flash" 표시
- 하단 입력창에 "안녕" 입력 → Enter

### 3. Discord 연동 확인 (옵션)

Discord 채널에서 메시지 전송:
```
주식 시장 분석해
```

HWIDO가 자동으로 응답합니다.

---

## V. 문제 해결

### Q1. "ModuleNotFoundError: No module named 'PyQt5'"

**해결:**
```bash
pip install PyQt5
python hwido_launcher.py
```

### Q2. "API 연결 실패"

**원인:**
- `.env` 파일의 `GEMINI_API_KEY` 누락 또는 오류
- 인터넷 연결 끊김

**해결:**
```bash
# API 키 확인
cat .env | grep GEMINI_API_KEY

# 인터넷 연결 테스트
ping google.com
```

### Q3. "HUD 창이 안 뜸"

**Windows:**
- 작업 관리자에서 `python.exe` 프로세스 확인
- 백그라운드에 창이 숨어 있을 수 있음

**Linux:**
- 디스플레이 서버 확인: `echo $DISPLAY`
- X11 또는 Wayland 필요

### Q4. "Discord 메시지 안 받음"

**확인 사항:**
1. `.env`의 `DISCORD_BOT_TOKEN`, `DISCORD_CHANNEL_ID` 정확한지
2. 봇이 해당 채널에 접근 권한이 있는지
3. 봇이 온라인 상태인지

---

## VI. 고급 설정

### 옵션 모듈 활성화

**멀티모달 학습 (PDF/YouTube):**
```bash
pip install PyPDF2 youtube-transcript-api beautifulsoup4
```

**원격 API (모바일 제어):**
```bash
pip install fastapi uvicorn
# 부팅 후 http://localhost:8765/status 접속 확인
```

**음성 I/O:**
```bash
pip install gTTS SpeechRecognition PyAudio
```

**스프라이트:**
```bash
pip install pygame numpy
```

---

## VII. 자동 재시작 설정 (옵션)

### Windows (작업 스케줄러)

1. 작업 스케줄러 실행
2. "기본 작업 만들기"
3. 트리거: 로그온 시
4. 동작: `python C:\path\to\hwido_launcher.py`

### Linux/Mac (crontab)

```bash
crontab -e

# 부팅 시 자동 시작
@reboot cd /path/to/hwido && python hwido_launcher.py
```

---

## VIII. 백업 및 복원

### 백업 필수 파일

```bash
# 1. 환경 설정
.env

# 2. 데이터베이스
hwido_agi_memory.db

# 3. 커스텀 도구 (생성 시)
hwido_custom_tools/
```

### 복원

```bash
# 백업 폴더에서 복사
cp backup/.env .
cp backup/hwido_agi_memory.db .
```

---

## IX. 성능 최적화

### RAM 사용량 감소

```python
# hwido_kernel.py 수정
# VDB 캐시 크기 축소
self.memory_manager.cache_size = 1000  # 기본 5000
```

### CPU 사용량 감소

```python
# hwido_main.py 수정
# 상태 갱신 주기 늘리기
self.status_timer.start(3000)  # 기본 1500ms
```

---

## X. 언인스톨

```bash
# 1. 프로세스 종료
# HUD 창 닫기 또는 Ctrl+C

# 2. 파일 삭제
cd ..
rm -rf hwido

# 3. 의존성 제거 (선택)
pip uninstall PyQt5 google-genai discord.py -y
```

---

**설치 완료! HWIDO v25.0 양자 넥서스를 즐기십시오.**
