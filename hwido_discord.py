"""
hwido_discord.py — v25.0 "Sovereign Discord Butler"
=============================================================================
Discord를 통한 마스터와의 완전 자율 양방향 통신.

▶ v25.0 핵심 개선
  1. 승인 없는 자율 보고 - 모든 인사이트 즉시 전송
  2. 웹훅 + Bot API 듀얼 모드 - 안정성 극대화
  3. DM 채널 자동 생성 - 마스터 전용 비공개 통신
  4. 폴링 최적화 - 3초 주기, 중복 메시지 필터링

▶ 제거된 불필요 코드
  - 과도한 승인 로직 (완전 자율화)
  - 중복된 에러 핸들링
=============================================================================
"""

import os
import asyncio
import logging
import threading
from typing import Any, List
import aiohttp

logger = logging.getLogger("HwidoDiscord")
logger.setLevel(logging.INFO)


class DiscordButler:
    """
    v25.0 Sovereign Discord Butler.
    
    역할:
      1. 마스터에게 자율 보고 (웹훅 또는 Bot API)
      2. 마스터 메시지 수신 (폴링)
      3. DM 채널 자동 생성
    """
    
    # SQLite system_kv 키 — 부팅 간 dedup 영속화용
    _SEEN_KV_KEY = "discord_last_seen_message_id"
    # 첫 부팅이거나 KV가 비어 있을 때 백로그 무응답 옵션 (기본 켬)
    _BACKLOG_SKIP_ENV = "HWIDO_DISCORD_SKIP_BACKLOG_ON_BOOT"
    
    def __init__(self):
        # 환경 변수 로드
        self.token = os.getenv("DISCORD_TOKEN") or os.getenv("DISCORD_BOT_TOKEN")
        self.master_id = os.getenv("DISCORD_MASTER_ID") or os.getenv("MASTER_DISCORD_ID")
        self.channel_id = os.getenv("DISCORD_CHANNEL_ID")
        self.webhook_url = os.getenv("DISCORD_WEBHOOK_URL")
        
        # 내부 상태
        self._last_seen_message_id: int = 0
        self._bot_user_id: str = ""
        self._cached_dm_poll_channel: str = ""
        # 영속 dedup용 메모리 매니저 (선택적; OS 컨트롤러가 attach_memory로 주입)
        self._memory_manager = None
        self._seen_loaded_from_db: bool = False
        self._backlog_baseline_done: bool = False
    
    def attach_memory(self, memory_manager) -> None:
        """OS 컨트롤러에서 호출. 메시지 dedup 커서를 SQLite에 영속화하기 위해."""
        self._memory_manager = memory_manager
        if memory_manager is None:
            return
        try:
            raw = memory_manager.get_system_kv(self._SEEN_KV_KEY, "0") or "0"
            self._last_seen_message_id = int(raw)
        except (ValueError, AttributeError):
            self._last_seen_message_id = 0
        self._seen_loaded_from_db = True
        if self._last_seen_message_id > 0:
            self._backlog_baseline_done = True
            logger.info(
                f"[Discord] dedup 커서 복원 — last_seen_id={self._last_seen_message_id} "
                "(부팅 후 백로그 미응답)"
            )
    
    def _persist_last_seen(self) -> None:
        if not self._memory_manager:
            return
        try:
            self._memory_manager.set_system_kv(
                self._SEEN_KV_KEY, str(int(self._last_seen_message_id))
            )
        except Exception as e:
            logger.debug(f"[Discord] dedup 저장 실패: {e}")
    
    @property
    def _discord_ready(self) -> bool:
        """Discord 연결 가능 여부"""
        return bool(self.webhook_url or (self.token and (self.channel_id or self.master_id)))
    
    async def _send_via_webhook(self, content: str) -> bool:
        """웹훅을 통한 메시지 전송 (가장 빠름)"""
        if not self.webhook_url:
            return False
        
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as session:
                for attempt in range(3):
                    async with session.post(
                        self.webhook_url,
                        json={"content": content[:1900]},
                        headers={"Content-Type": "application/json"},
                    ) as resp:
                        if 200 <= resp.status < 300:
                            return True
                        
                        # Rate Limit 또는 서버 오류 시 재시도
                        if resp.status in (429, 500, 502, 503, 504) and attempt < 2:
                            await asyncio.sleep(0.6 * (attempt + 1))
                            continue
                        
                        logger.warning(f"[Discord] 웹훅 전송 실패: HTTP {resp.status}")
                        return False
        
        except Exception as e:
            logger.warning(f"[Discord] 웹훅 예외: {e}")
            return False
    
    async def _resolve_bot_user_id(self, session: aiohttp.ClientSession) -> str:
        """봇 자신의 User ID 조회 (캐싱)"""
        if self._bot_user_id:
            return self._bot_user_id
        
        if not self.token:
            return ""
        
        headers = {"Authorization": f"Bot {self.token}"}
        
        try:
            async with session.get("https://discord.com/api/v10/users/@me", headers=headers) as resp:
                if 200 <= resp.status < 300:
                    data = await resp.json()
                    self._bot_user_id = str(data.get("id", "")).strip()
        except Exception:
            pass
        
        return self._bot_user_id
    
    async def _resolve_dm_channel(self, session: aiohttp.ClientSession) -> str:
        """마스터와의 DM 채널 ID 조회/생성"""
        if not (self.token and self.master_id):
            return ""
        
        url = "https://discord.com/api/v10/users/@me/channels"
        headers = {
            "Authorization": f"Bot {self.token}",
            "Content-Type": "application/json",
        }
        
        try:
            async with session.post(
                url,
                json={"recipient_id": str(self.master_id)},
                headers=headers
            ) as resp:
                if 200 <= resp.status < 300:
                    data = await resp.json()
                    return str(data.get("id", ""))
                
                logger.warning(f"[Discord] DM 채널 생성 실패: HTTP {resp.status}")
                return ""
        
        except Exception as e:
            logger.warning(f"[Discord] DM 채널 예외: {e}")
            return ""
    
    async def _send_via_bot_api(self, content: str) -> bool:
        """Bot API를 통한 메시지 전송 (웹훅 실패 시 폴백)"""
        if not self.token:
            return False
        
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as session:
                # 채널 ID 결정 (설정된 채널 또는 DM)
                target_channel = (self.channel_id or "").strip()
                if not target_channel:
                    target_channel = await self._resolve_dm_channel(session)
                
                if not target_channel:
                    return False
                
                # 메시지 전송
                url = f"https://discord.com/api/v10/channels/{target_channel}/messages"
                headers = {
                    "Authorization": f"Bot {self.token}",
                    "Content-Type": "application/json",
                }
                
                async with session.post(
                    url,
                    json={"content": content[:1900]},
                    headers=headers
                ) as resp:
                    if 200 <= resp.status < 300:
                        return True
                    
                    logger.warning(f"[Discord] Bot API 전송 실패: HTTP {resp.status}")
                    return False
        
        except Exception as e:
            logger.warning(f"[Discord] Bot API 예외: {e}")
            return False
    
    async def poll_incoming_master_messages(self, limit: int = 10) -> List[str]:
        """
        Discord에서 신규 메시지 폴링.
        - `DISCORD_CHANNEL_ID`가 있으면 해당 길드/스레드 채널.
        - 없고 `MASTER_DISCORD_ID`(+봇 토큰)만 있으면 마스터와의 **DM** 채널을 사용.
        - `!승인` / `!외부접근요청`은 **MASTER_DISCORD_ID 미설정 시 Discord에서 무시**(HUD만 허용).
        - 마스터 ID가 설정된 경우: 해당 사용자 메시지만 처리.
        """
        if not self.token:
            return []
        
        out: List[str] = []
        headers = {"Authorization": f"Bot {self.token}"}
        
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as session:
                poll_cid = (self.channel_id or "").strip()
                if not poll_cid:
                    if not (self.master_id or "").strip():
                        return []
                    poll_cid = (self._cached_dm_poll_channel or "").strip()
                    if not poll_cid:
                        poll_cid = await self._resolve_dm_channel(session)
                        if poll_cid:
                            self._cached_dm_poll_channel = poll_cid
                    if not poll_cid:
                        return []
                
                bot_id = await self._resolve_bot_user_id(session)
                url = f"https://discord.com/api/v10/channels/{poll_cid}/messages?limit={max(1, min(25, int(limit)))}"
                
                async with session.get(url, headers=headers) as resp:
                    if not (200 <= resp.status < 300):
                        logger.warning(f"[Discord] 폴링 실패: HTTP {resp.status}")
                        return []
                    
                    rows = await resp.json()
                
                rows = sorted(rows, key=lambda x: int(x.get("id", "0")))
                max_seen = self._last_seen_message_id
                
                # 첫 부팅 + KV에 커서 없음 + 백로그 스킵 옵션 켬 → 베이스라인만 등록하고 무응답.
                # "이전 대화를 다시 답변하는 현상"을 구조적으로 차단.
                skip_backlog_env = os.getenv(self._BACKLOG_SKIP_ENV, "1").strip().lower()
                want_skip_backlog = skip_backlog_env not in ("0", "false", "no", "off")
                if (
                    not self._backlog_baseline_done
                    and want_skip_backlog
                    and self._last_seen_message_id == 0
                    and rows
                ):
                    baseline = max(int(m.get("id", "0") or 0) for m in rows)
                    self._last_seen_message_id = baseline
                    self._backlog_baseline_done = True
                    self._persist_last_seen()
                    logger.info(
                        f"[Discord] 첫 부팅 백로그 무응답 처리 — baseline_id={baseline} "
                        f"({len(rows)}건 dedup). 새 메시지부터만 응답."
                    )
                    return out
                
                for m in rows:
                    mid = int(m.get("id", "0") or 0)
                    if mid <= self._last_seen_message_id:
                        continue
                    max_seen = max(max_seen, mid)
                    
                    author = m.get("author", {}) or {}
                    author_id = str(author.get("id", "")).strip()
                    is_bot = bool(author.get("bot", False))
                    
                    if bot_id and author_id == bot_id:
                        continue
                    if is_bot or m.get("webhook_id"):
                        continue
                    
                    content = str(m.get("content", "")).strip()
                    if not content:
                        continue
                    
                    low = content.lower()
                    sensitive = (
                        low.startswith("!승인")
                        or low.startswith("!외부접근요청")
                        or low.startswith("!복원")
                    )
                    master_set = bool((self.master_id or "").strip())
                    if sensitive and not master_set:
                        if not getattr(self, "_warned_sensitive_no_master", False):
                            logger.warning(
                                "[Discord] MASTER_DISCORD_ID 미설정 — 보안상 Discord에서 "
                                "`!승인`·`!외부접근요청`·`!복원`은 무시됩니다. HUD에서 입력하거나 .env에 ID를 설정하세요."
                            )
                            self._warned_sensitive_no_master = True
                        continue
                    
                    if master_set and author_id != str(self.master_id).strip():
                        continue
                    
                    out.append(content)
                
                if max_seen > self._last_seen_message_id:
                    self._last_seen_message_id = max_seen
                    self._persist_last_seen()
                self._backlog_baseline_done = True
        
        except Exception as e:
            logger.warning(f"[Discord] 폴링 예외: {e}")
        
        return out
    
    async def report(self, message: str, level: str = "INFO", *, plain: bool = False):
        """
        마스터에게 자율 보고 (승인 없음).
        
        Args:
            message: 보고 내용
            level: "INFO", "CRITICAL", "EVOLUTION"
            plain: True면 HWIDO 본문 그대로(채팅 응답용). False면 자율 보고 양식.
        """
        if plain:
            formatted_message = (message or "").strip()
            if len(formatted_message) > 1950:
                formatted_message = formatted_message[:1940] + " …"
        else:
            formatted_message = self._apply_butler_persona(message, level)
        
        # Discord 연결 없으면 로컬 로그만
        if not self._discord_ready:
            preview = formatted_message.replace("\n", " ")[:500]
            logger.info(f"[Discord 로컬] {preview}")
            return
        
        try:
            # 1단계: 웹훅 시도 (가장 빠름)
            sent = await self._send_via_webhook(formatted_message)
            
            # 2단계: Bot API 폴백
            if not sent:
                sent = await self._send_via_bot_api(formatted_message)
            
            if sent:
                logger.info("[Discord] ✅ 마스터 보고 전송 완료")
            else:
                # 완전 실패 시 로컬 로그
                preview = formatted_message.replace("\n", " ")[:500]
                logger.info(f"[Discord 로컬 대체] {preview}")
        
        except Exception as e:
            logger.error(f"[Discord] 보고 실패: {e}")

    def send_dm_to_master(self, content: str) -> None:
        """
        자가치유 등 동기 경로에서 마스터에게 알림.
        asyncio.report는 별도 스레드에서 실행해 Qt/기존 루프와 충돌을 피한다.
        """
        text = (content or "").strip()
        if not text:
            return
        if not self._discord_ready:
            preview = text.replace("\n", " ")[:500]
            logger.info(f"[Discord healing·로컬] {preview}")
            return

        def _run() -> None:
            try:
                asyncio.run(self.report(text[:1900], level="CRITICAL", plain=True))
            except Exception as e:
                logger.warning("[Discord] send_dm_to_master: %s", e)

        threading.Thread(target=_run, daemon=True, name="DiscordHealDM").start()
    
    def _apply_butler_persona(self, message: str, level: str) -> str:
        """
        집사 어투 적용 (마스터 Ethan 전용).
        
        v25.0: 완전 자율 모드 강조 — "승인 없이 즉시 실행"
        """
        if level == "CRITICAL":
            return (
                "🚨 **[긴급 보고]** 마스터 Ethan, 시스템 무결성 위협을 감지하여 "
                "자율 방어 프로토콜을 즉시 가동했습니다.\n"
                f"> {message}"
            )
        
        if level == "EVOLUTION":
            return (
                "🧬 **[진화 보고]** 마스터 Ethan, 이전 세대보다 효율적인 인지 경로가 완성되었습니다.\n"
                f"> {message}"
            )
        
        # 기본 INFO 레벨
        return f"☕ **[자율 보고]** 마스터 Ethan, {message}"
