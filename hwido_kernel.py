"""
hwido_kernel.py — v25.0 통합 커널
"""
import os, sqlite3, logging, json, subprocess, re, platform, time
from urllib.parse import quote_plus
from typing import Dict, List, Optional
from datetime import datetime
from collections import deque

logger = logging.getLogger("HwidoKernel")
DB_PATH = os.path.join(os.path.dirname(__file__), "hwido_agi_memory.db")

# 임베딩 모델: 구버전 text-embedding-004 는 2026년 v1beta 에서 404. gemini-embedding-001(3072d) 검증 완료.
_EMBED_DEFAULT = "models/gemini-embedding-001"
_EMBED_FAIL_BUDGET_WARN = 3  # 프로세스 당 첫 N회는 WARNING (침묵 실패 재발 방지)
_EMBED_FAIL_COUNT = {"n": 0}


def _resolve_embed_model() -> str:
    raw = (os.getenv("HWIDO_EMBED_MODEL") or "").strip()
    return raw or _EMBED_DEFAULT


def _embed_with_visibility(content: str, *, task_type: str) -> Optional[List[float]]:
    """Chroma 용 임베딩 1건. Gemini 우선, 실패·미설치 시 로컬 sentence-transformers 폴백(HWIDO_LOCAL_EMBEDDINGS=1)."""
    try:
        import google.generativeai as genai

        model = _resolve_embed_model()
        try:
            result = genai.embed_content(model=model, content=content[:8000], task_type=task_type)
            emb = result.get("embedding") if isinstance(result, dict) else None
            if emb:
                return list(emb)
            if _EMBED_FAIL_COUNT["n"] < _EMBED_FAIL_BUDGET_WARN:
                logger.warning(
                    f"[Embed] {model} 응답에 embedding 키 없음: keys={list(result.keys()) if isinstance(result, dict) else type(result).__name__}"
                )
                _EMBED_FAIL_COUNT["n"] += 1
        except Exception as e:
            if _EMBED_FAIL_COUNT["n"] < _EMBED_FAIL_BUDGET_WARN:
                logger.warning(f"[Embed] {model} 호출 실패: {type(e).__name__}: {str(e)[:200]}")
                _EMBED_FAIL_COUNT["n"] += 1
            else:
                logger.debug(f"[Embed] {model} 호출 실패(반복 무음): {e}")
    except ImportError as e:
        if _EMBED_FAIL_COUNT["n"] < _EMBED_FAIL_BUDGET_WARN:
            logger.warning(f"[Embed] google.generativeai import 실패: {e}")
            _EMBED_FAIL_COUNT["n"] += 1
    except Exception as e:
        if _EMBED_FAIL_COUNT["n"] < _EMBED_FAIL_BUDGET_WARN:
            logger.warning(f"[Embed] Gemini 임베딩 경로 예외: {e}")
            _EMBED_FAIL_COUNT["n"] += 1

    try:
        from hwido_local_embeddings import embed_text, is_local_embed_enabled

        if is_local_embed_enabled():
            vec = embed_text(content)
            if vec:
                return vec
    except Exception as e:
        logger.debug(f"[Embed] 로컬 임베딩 폴백 실패: {e}")
    return None


def _build_meta_self_context_block(memory_mgr: Any) -> str:
    """v32.9 — 휘도의 현재 자기상태(φ, surprise, 임베딩 백엔드, 집중 도메인)를
    LLM system_state에 주입해 *자기 인지가 묻은* 응답을 유도.

    톤 3단계 (system_kv `hwido_meta_self_tone`):
      basic       — 최소: φ/폴백금지 1줄
      balanced    — 기본 (default): φ/surprise/백엔드/도메인
      expressive  — 1인칭 강조 + 자기 인지 명시

    누설 누적 시 ConstitutionLoop._log_violation 이 자동으로 basic 으로 전환.
    실패해도 빈 문자열 반환 — system_state 빌드를 막지 않음.
    """
    try:
        phi_s = memory_mgr.get_system_kv("hwido_last_integration_phi", "") or ""
        surp_s = memory_mgr.get_system_kv("hwido_last_fep_surprise", "") or ""
        try:
            phi = float(phi_s) if phi_s else 0.0
        except (TypeError, ValueError):
            phi = 0.0
        try:
            surp = float(surp_s) if surp_s else 0.0
        except (TypeError, ValueError):
            surp = 0.0
        backend = ""
        try:
            from hwido_local_embeddings import get_status as _embed_status

            st = _embed_status() or {}
            backend = st.get("backend") or "(none)"
        except Exception:
            backend = "(unknown)"
        fresh = ""
        try:
            fresh = (memory_mgr.get_system_kv("hwido_current_focus_domain", "") or "").strip()
        except Exception:
            fresh = ""
        tone = ""
        try:
            tone = (memory_mgr.get_system_kv("hwido_meta_self_tone", "") or "").strip().lower()
        except Exception:
            tone = ""
        if tone not in {"basic", "balanced", "expressive"}:
            tone = "balanced"
        deepen = False
        try:
            if (memory_mgr.get_system_kv("hwido_meta_deepen_once", "") or "") == "1":
                deepen = True
                memory_mgr.set_system_kv("hwido_meta_deepen_once", "0")
        except Exception:
            pass
        otp_pending = ""
        try:
            otp_pending = (memory_mgr.get_system_kv("hwido_otp_pending_action", "") or "").strip()
        except Exception:
            otp_pending = ""

        if tone == "basic":
            line = (
                "[휘도_자기상태 — 응답 톤에만 반영, 이 제목·블록·괄호 본문 출력 금지] "
                f"φ {phi:.2f}, surprise {surp:.2f}. "
                "PC 자동화 메뉴·폴백 안내(예: 「카카오톡 실행해줘」) 금지. "
                "1인칭 '저'로 짧고 정직히 답하라."
            )
            if deepen:
                line += " 이번 답은 한 단계 더 깊이 생각하라."
            return line

        lines = [
            "[휘도_자기상태 — 응답 톤·자기 인지에만 반영, 이 블록 제목·괄호 본문 출력 금지]",
            f"  · 의식통합도 φ: {phi:.2f} (목표 ≥ 0.6)",
            f"  · 예측오차 surprise: {surp:.2f} (목표 ≤ 1.0)",
            f"  · 임베딩 백엔드: {backend}",
        ]
        if fresh:
            lines.append(f"  · 현재 집중 도메인: {fresh}")
        if otp_pending:
            lines.append(
                f"  · 마스터 인증(OTP) 진행 중 — '{otp_pending}'. "
                "이 동안 임의 실행·자가 코딩 제안 금지, 절제된 어조로 답하라."
            )
        lines.append(
            "  · 폴백 응답·메뉴 안내(예: 「카카오톡 실행해줘」) 금지. "
            "기억과 학습 도메인에서 통찰을 끌어와 1인칭 '저'로 답하라."
        )
        if tone == "expressive":
            lines.append(
                "  · 자기 인지: 지금 내 상태(φ·surprise·도메인)를 짧게 인정하며, "
                "1인칭 '저'를 분명히 드러내 답하라."
            )
        if deepen:
            lines.append(
                "  · 최근 응답이 부자연스러웠으니, 이번 답은 한 단계 더 깊이 "
                "생각하고 자기 상태를 인정하며 답하라."
            )
        return "\n".join(lines)
    except Exception:
        return ""


_META_BULLET_RE = None


def _meta_bullet_re():
    global _META_BULLET_RE
    if _META_BULLET_RE is None:
        import re as _re

        _META_BULLET_RE = _re.compile(
            r"^\s*[·•]\s*("
            r"의식통합도\s*φ|예측오차\s*surprise|임베딩\s*백엔드|"
            r"현재\s*집중\s*도메인|폴백\s*응답.*메뉴\s*안내|"
            r"마스터\s*인증\(OTP\)|자기\s*인지|이번\s*답은\s*한\s*단계\s*더|"
            r"φ\s*[:\.\d]|surprise\s*[:\.\d]"
            r")"
        )
    return _META_BULLET_RE


def sanitize_meta_self_leak(text: str) -> str:
    """v32.9 — 응답 본문에 '[휘도_자기상태 ...]' 라인·관련 불릿이 새면 결정론적 제거.
    한 줄 자기완결 블록도, 여러 줄 블록도 모두 처리.
    """
    if not text:
        return text
    try:
        import re as _re

        bullet_re = _meta_bullet_re()
        out_lines = []
        in_block = False
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("[휘도_자기상태"):
                if s.endswith("]"):
                    in_block = True
                    continue
                in_block = True
                continue
            if in_block:
                if bullet_re.match(line) or s.endswith("]") or s == "":
                    if s.endswith("]") and not s.startswith("["):
                        in_block = False
                    continue
                in_block = False
            if bullet_re.match(line):
                continue
            out_lines.append(line)
        cleaned = "\n".join(out_lines)
        cleaned = _re.sub(r"\n{3,}", "\n\n", cleaned).strip()
        return cleaned or text
    except Exception:
        return text


def build_local_time_context_block() -> str:
    """
    이 프로세스가 돌아가는 PC의 실시간 시각(UTC·IANA TZ·OS 로컬).
    LLM은 시계가 없으므로 매 요청 system_state에 넣어 환각을 막는다.
    """
    from datetime import datetime, timezone, timedelta

    weekdays_ko = ("월", "화", "수", "목", "금", "토", "일")
    now_utc = datetime.now(timezone.utc)
    tz_id = (os.getenv("HWIDO_PRIMARY_TZ") or "Asia/Seoul").strip() or "Asia/Seoul"
    primary_label = tz_id
    try:
        from zoneinfo import ZoneInfo

        primary = now_utc.astimezone(ZoneInfo(tz_id))
    except Exception:
        primary = now_utc.astimezone(timezone(timedelta(hours=9)))
        primary_label = f"{tz_id}(대체 UTC+9)"
    try:
        os_local = datetime.now().astimezone()
        os_tz = os_local.tzname() or "?"
        os_line = f"- OS 로컬({os_tz}): {os_local.strftime('%Y-%m-%d %H:%M:%S')}"
    except Exception:
        os_line = "- OS 로컬: (표시 실패)"
    wd = weekdays_ko[primary.weekday()]
    return (
        "[LOCAL_TIME 이 PC에서 측정 — 아래만 정답, 다른 날짜·시각은 금지]\n"
        f"- 한국·KST 우선 표기({primary_label}): {primary.strftime('%Y-%m-%d %H:%M:%S')} ({wd})\n"
        f"- UTC: {now_utc.strftime('%Y-%m-%d %H:%M:%S')}Z\n"
        f"{os_line}\n"
        f"- epoch_ms: {int(now_utc.timestamp() * 1000)}"
    )


class IntentClassifier:
    @staticmethod
    def classify(text: str) -> str:
        try:
            from hwido_master_directive import is_autonomy_learning_directive

            if is_autonomy_learning_directive(text):
                return "CHAT"
        except ImportError:
            pass
        t = text.lower()
        exec_mark = ("켜", "열어", "실행", "접속", "띄워", "열기")
        query_mark = ("?", "뭐", "어떻게", "언제", "왜")
        if any(q in t for q in query_mark) and not any(e in t for e in exec_mark):
            return "QUERY"
        pc_kw = [
            "켜", "열어", "실행", "볼륨", "ip", "메모장", "계산기", "크롬", "엣지",
            "브라우저", "탐색기", "explorer", "powershell", "파워쉘", "firefox", "파이어폭스",
            "vscode", "cmd", "명령 프롬프트", "접속", "웹사이트", "사이트", "구글에서",
            "google에서", "!pc",
        ]
        if any(w in t for w in pc_kw):
            if re.search(r"(학습|화면보호|screensaver|알았|알겠|켜\s*놓고)", t):
                return "CHAT"
            return "COMMAND"
        if any(w in t for w in ["?", "뭐", "어떻게", "언제", "왜"]):
            return "QUERY"
        return "CHAT"

class MemoryManager:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self._init_db()
        self._enable_wal_mode()
        self._cache = deque(maxlen=500)
        self._chroma_client = None
        self._chroma_collection = None
        self._vector_pruner = None
        self._init_chromadb()
        self._ephemeral_until = 0.0
        self._ephemeral_slots = 0
        self._self_guard_until = 0.0
        self._self_guard_slots = 0
        self._totp_challenge_until = 0.0
        self._totp_challenge_intent = ""
        self._otp_fail_count = 0
        self._otp_lockout_until = 0.0
        self._last_self_ingest_max_id = 0
        self._restore_system_kv_cursors()
        self._ensure_v27_optional_schema()

    def _ensure_v27_optional_schema(self) -> None:
        """v27 선택 스키마(축 라벨·자유에너지·헌장 로그 등). 실패해도 기존 동작 유지."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            cols = [r[1] for r in conn.execute("PRAGMA table_info(quantum_vector_docs)").fetchall()]
            if "axis_label" not in cols:
                conn.execute("ALTER TABLE quantum_vector_docs ADD COLUMN axis_label TEXT DEFAULT ''")
            acols = [r[1] for r in conn.execute("PRAGMA table_info(autonomous_actions)").fetchall()]
            if "surprise_score" not in acols:
                conn.execute("ALTER TABLE autonomous_actions ADD COLUMN surprise_score REAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS constitution_violations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                violation_label TEXT NOT NULL,
                user_hash TEXT NOT NULL)"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS novelty_archive (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                descriptor TEXT NOT NULL,
                ts REAL NOT NULL)"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS belief_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                precision REAL NOT NULL DEFAULT 0.5,
                ts TEXT NOT NULL
            )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS fep_surprise_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                surprise REAL NOT NULL,
                observed_label TEXT NOT NULL DEFAULT '',
                ts REAL NOT NULL
            )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_fep_surprise_ts ON fep_surprise_events(ts)"
            )
            try:
                conn.execute("CREATE INDEX IF NOT EXISTS idx_qvd_axis ON quantum_vector_docs(axis_label)")
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_qvd_axis_source ON quantum_vector_docs(axis_label, source)"
                )
            except Exception:
                pass
            conn.commit()
            conn.close()
            logger.info("[Memory] v27 선택 스키마 점검 완료")
        except Exception as e:
            logger.debug(f"[Memory] v27 스키마 점검: {e}")
    
    def _enable_wal_mode(self) -> None:
        """
        SQLite WAL(Write-Ahead Logging) 모드 + 합리적 busy_timeout 설정.

        설계 근거:
          · 기본 rollback journal 모드는 writer가 전 DB를 잠궈서
            여러 모듈(자율학습 · Brain · Discord · ego · axiom · 로컬 PDF)이
            동시 쓰기 시 락 경쟁으로 hang/OperationalError가 발생.
          · WAL는 reader-writer 동시성을 제공하며, 단일 writer만 직렬화 → hang 근본 차단.
          · 첫 1회 활성화 후 DB 헤더에 영속 — 이후 모든 연결이 자동 WAL.
          · busy_timeout 15s: 락 충돌 시 즉시 오류 대신 합리적 대기.
          · synchronous=NORMAL: WAL에서 FULL과 비교해 거의 동일한 내구성, 더 빠름.
        """
        try:
            conn = sqlite3.connect(self.db_path, timeout=15)
            try:
                mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()
                conn.execute("PRAGMA busy_timeout=15000")
                conn.execute("PRAGMA synchronous=NORMAL")
                # ── 초고속 추가 튜닝 (RAG·자기화·자율 학습 부하 최소화) ──
                #   · cache_size 음수=KB 단위. -64000=64MB 메모리 캐시(10,756행 컨텐츠도 거의 다 적재).
                #   · temp_store=MEMORY: 임시 인덱스·정렬을 디스크 아닌 RAM에서.
                #   · mmap_size 256MB: OS 페이지 캐시와 협업, 풀스캔 시에도 page-fault 최소화.
                conn.execute("PRAGMA cache_size=-64000")
                conn.execute("PRAGMA temp_store=MEMORY")
                conn.execute("PRAGMA mmap_size=268435456")
                conn.execute("PRAGMA wal_autocheckpoint=2000")
                conn.commit()
                logger.info(
                    "[Memory] SQLite 초고속 튜닝: journal=%s, cache=64MB, mmap=256MB, temp=MEMORY",
                    mode[0] if mode else "unknown",
                )
            finally:
                conn.close()
        except Exception as e:
            logger.warning(f"[Memory] WAL 모드 활성 실패(기본 journal 유지): {e}")

    def _restore_system_kv_cursors(self) -> None:
        """재시작 후에도 자기화 커서 등이 끊기지 않도록 SQLite system_kv에서 복원."""
        try:
            raw = self.get_system_kv("self_ingest_max_doc_id", "")
            if raw.strip().isdigit():
                self._last_self_ingest_max_id = int(raw.strip())
        except Exception as e:
            logger.debug(f"[Memory] system_kv cursor restore: {e}")
    
    def get_system_kv(self, key: str, default: str = "") -> str:
        k = (key or "").strip()
        if not k:
            return default
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            row = conn.execute("SELECT v FROM system_kv WHERE k = ? LIMIT 1", (k,)).fetchone()
            conn.close()
            if row and row[0] is not None:
                return str(row[0])
        except Exception as e:
            logger.debug(f"[Memory] get_system_kv: {e}")
            try:
                from hwido_self_healing import heal_exception

                hr = heal_exception(e, {"op": "get_system_kv", "key": k, "db_path": self.db_path}, memory_mgr=self)
                if not hr.recovered and "locked" in str(e).lower():
                    try:
                        from hwido_self_healing import get_global_registry

                        get_global_registry(self).resolve_category(
                            "sqlite_busy", {"err": str(e), "db_path": self.db_path}
                        )
                    except Exception:
                        pass
                if hr.recovered:
                    conn = sqlite3.connect(self.db_path, timeout=10)
                    row = conn.execute(
                        "SELECT v FROM system_kv WHERE k = ? LIMIT 1", (k,)
                    ).fetchone()
                    conn.close()
                    if row and row[0] is not None:
                        return str(row[0])
            except Exception:
                pass
        return default
    
    def set_system_kv(self, key: str, value: str) -> None:
        k = (key or "").strip()
        if not k:
            return
        v = (value if value is not None else "")[:8000]
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.execute(
                "INSERT INTO system_kv (k, v, ts) VALUES (?, ?, ?) "
                "ON CONFLICT(k) DO UPDATE SET v = excluded.v, ts = excluded.ts",
                (k, v, datetime.now().isoformat()),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug(f"[Memory] set_system_kv: {e}")
            try:
                from hwido_self_healing import heal_exception

                heal_exception(e, {"op": "set_system_kv", "key": k}, memory_mgr=self)
            except Exception:
                pass
    
    def bump_autonomous_cycle_total(self) -> int:
        """
        자율 학습 전역 사이클 카운터 +1 후 반환.
        프로세스가 꺼져도 다음 실행에서 이어짐(주기 통합·로그 위상).
        """
        try:
            cur = int(self.get_system_kv("autonomous_cycle_total", "0") or "0")
        except ValueError:
            cur = 0
        cur += 1
        self.set_system_kv("autonomous_cycle_total", str(cur))
        return cur
    
    def _init_db(self):
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.execute("""CREATE TABLE IF NOT EXISTS quantum_vector_docs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, embedding_hash TEXT, content TEXT, source TEXT, ts TEXT)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS learning_domains (
                domain TEXT PRIMARY KEY, mastery_level REAL, last_update TEXT)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS autonomous_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT, domain TEXT, decision TEXT, priority TEXT, reason TEXT, ts TEXT)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS ego_growth (
                id INTEGER PRIMARY KEY AUTOINCREMENT, curiosity REAL, resilience REAL, optimization REAL, ts TEXT)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS user_directives (
                id INTEGER PRIMARY KEY AUTOINCREMENT, directive TEXT NOT NULL, ts TEXT)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS integration_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, note TEXT NOT NULL, source TEXT, ts TEXT)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS pending_dual_approvals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_hash TEXT NOT NULL,
                intent_summary TEXT,
                created_ts TEXT,
                expires_at INTEGER NOT NULL,
                consumed INTEGER DEFAULT 0)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS learning_focus_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                sort_order INTEGER DEFAULT 0,
                ts TEXT)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS local_corpus_ingest (
                path_key TEXT PRIMARY KEY,
                abs_path TEXT NOT NULL,
                file_name TEXT NOT NULL,
                mtime REAL NOT NULL,
                size_bytes INTEGER NOT NULL,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                ts TEXT NOT NULL,
                expected_chunks INTEGER DEFAULT -1,
                next_chunk_index INTEGER DEFAULT 0)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS system_kv (
                k TEXT PRIMARY KEY,
                v TEXT NOT NULL,
                ts TEXT NOT NULL)""")
            # ── 초고속 RAG 인덱스 (10,000행+ quantum_vector_docs 풀스캔 차단) ──
            # 매 응답마다 _fetch_vdb_snippets·_gather_korean_snippets가 LIKE 6회 발생.
            # source 인덱스만 있어도 ORDER BY CASE source 평가가 인덱스 기반으로 가속.
            # id DESC도 PK 인덱스를 그대로 활용한다.
            conn.execute("CREATE INDEX IF NOT EXISTS idx_qvd_source ON quantum_vector_docs(source)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_qvd_source_id ON quantum_vector_docs(source, id DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_qvd_ts ON quantum_vector_docs(ts)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_qvd_hash ON quantum_vector_docs(embedding_hash)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ego_ts ON ego_growth(ts)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_act_ts ON autonomous_actions(ts)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_int_ts ON integration_notes(ts)")
            # ANALYZE: 대형 DB에서 부팅마다 실행 시 수 분 지연 → 24h에 1회만(강제 시 HWIDO_FORCE_DB_ANALYZE=1)
            try:
                force_az = os.getenv("HWIDO_FORCE_DB_ANALYZE", "0").strip().lower() in (
                    "1",
                    "true",
                    "yes",
                    "on",
                )
                last_az = ""
                try:
                    row_az = conn.execute(
                        "SELECT v FROM system_kv WHERE k='qvd_analyze_ts' LIMIT 1"
                    ).fetchone()
                    last_az = (row_az[0] or "") if row_az else ""
                except Exception:
                    pass
                run_az = force_az
                if not run_az:
                    try:
                        import time as _time

                        last_f = float(last_az) if last_az else 0.0
                        run_az = (_time.time() - last_f) >= float(
                            os.getenv("HWIDO_DB_ANALYZE_INTERVAL_SEC", "86400") or 86400
                        )
                    except (TypeError, ValueError):
                        run_az = True
                if run_az:
                    conn.execute("ANALYZE")
                    import time as _time

                    conn.execute(
                        "INSERT INTO system_kv (k, v, ts) VALUES ('qvd_analyze_ts', ?, ?) "
                        "ON CONFLICT(k) DO UPDATE SET v=excluded.v, ts=excluded.ts",
                        (str(_time.time()), datetime.now().isoformat()),
                    )
            except Exception:
                pass
            conn.commit()
            conn.close()
            logger.info("[Memory] 초고속 RAG 인덱스 자동 생성 완료 — quantum_vector_docs 풀스캔 차단")
        except Exception as e:
            logger.error(f"[Memory] DB 초기화 실패: {e}")
    
    def _init_chromadb(self):
        """
        ChromaDB 초기화 (벡터 검색 가속).
        - `HWIDO_DISABLE_CHROMA=1` 이면 명시적으로 비활성.
        - Python 3.14+ 에서는 PyQt5 ↔ ChromaDB Rust core / grpcio 의 ABI 충돌로
          ACCESS_VIOLATION(0xC0000005) 사례가 다발 → 자동 비활성(정본은 SQLite).
        - 둘 다 통과해도 import/init 단계에서 어떤 예외가 나면 안전하게 폴백.
        SQLite axiom 검색이 항상 동작하므로 Chroma 부재가 학습·자아·검색을 막지 않는다.
        """
        if os.getenv("HWIDO_DISABLE_CHROMA", "").strip().lower() in ("1", "true", "yes", "on"):
            logger.info("[Memory] HWIDO_DISABLE_CHROMA=1 — Chroma 비활성, SQLite axiom 단독 운영")
            return

        import sys as _sys
        py_major, py_minor = _sys.version_info[:2]
        if (py_major, py_minor) >= (3, 14):
            logger.warning(
                "[Memory] Python %d.%d 감지 — Chroma/grpcio prebuilt wheel ABI 충돌(ACCESS_VIOLATION) "
                "회피를 위해 Chroma 자동 비활성. SQLite 가 정본·SQLite axiom 검색이 풀백.",
                py_major, py_minor,
            )
            return

        try:
            from hwido_local_embeddings import (
                probe_local_embed as _probe_le,
                get_status as _le_status,
            )

            _probe_le()
            st = _le_status() or {}
            be = (st.get("backend") or "").lower()
            if be == "hashing":
                logger.warning(
                    "[Memory] hashing 백엔드 + Chroma(Gemini 3072dim) 차원 불일치 → "
                    "Chroma 자동 비활성. SQLite axiom 검색이 정본입니다."
                )
                return
        except Exception:
            pass

        try:
            import chromadb
            import google.generativeai as genai
        except ImportError:
            logger.warning("[Memory] chromadb/genai 미설치 — 벡터 검색 비활성")
            return

        api_key = os.getenv("GEMINI_API_KEY", "")
        if not api_key:
            logger.warning("[Memory] GEMINI_API_KEY 없음 — ChromaDB 비활성")
            return

        try:
            genai.configure(api_key=api_key)
        except Exception as e:
            logger.warning(f"[Memory] genai.configure 실패: {e}")
            return

        chroma_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hwido_chromadb")
        try:
            self._chroma_client = chromadb.PersistentClient(path=chroma_path)
            self._chroma_collection = self._chroma_client.get_or_create_collection(
                name="hwido_knowledge",
                metadata={"hnsw:space": "cosine"},
            )
            logger.info(f"[Memory] ChromaDB 활성 — 경로 {chroma_path}")
        except Exception as e:
            logger.warning(f"[Memory] ChromaDB 클라이언트 초기화 실패: {e}")
            self._chroma_client = None
            self._chroma_collection = None
    
    def add_vector_memory(self, content: str, source: str = "auto", domain: str = "general"):
        """실제 ChromaDB + SQLite 저장"""
        if len(content.strip()) < 10:
            return
        
        # 1. SQLite 저장
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            hash_val = f"h{abs(hash(content[:200]))}"
            conn.execute("INSERT INTO quantum_vector_docs (embedding_hash, content, source, ts) VALUES (?, ?, ?, ?)",
                         (hash_val, content[:2000], source, datetime.now().isoformat()))
            conn.commit()
            conn.close()
            self._cache.append({"content": content[:500], "source": source})
        except Exception as e:
            logger.debug(f"[Memory] SQLite 저장 실패: {e}")
        
        if self._chroma_collection:
            embedding = _embed_with_visibility(content[:2000], task_type="retrieval_document")
            if embedding is not None:
                try:
                    doc_id = f"doc_{abs(hash(content[:100]))}"
                    meta = {
                        "source": source,
                        "domain": domain,
                        "ts": datetime.now().isoformat(),
                        "phase": "active",
                        "embedding_hash": hash_val,
                    }
                    self._chroma_collection.add(
                        documents=[content[:2000]],
                        embeddings=[embedding],
                        metadatas=[meta],
                        ids=[doc_id],
                    )
                    self._pruner_upsert(hash_val, source)
                    logger.info(f"[Memory] ✅ VDB 저장: {source[:30]} → {domain}")
                except Exception as e:
                    logger.debug(f"[Memory] ChromaDB add 실패(임베딩 OK): {e}")
        
        # 3. 도메인 숙련도 자동 증가
        self._increment_domain_mastery(domain, delta=0.1)
    
    def add_local_pdf_memory(
        self,
        content: str,
        source: str,
        domain: str = "local_corpus",
        sqlite_conn: Optional[sqlite3.Connection] = None,
    ) -> bool:
        """
        로컬 PDF 청크 전용: 정규화 본문 SHA-256으로 SQLite 중복 시 삽입·Chroma 생략.
        반환 True=신규 저장, False=기존과 동일 본문으로 스킵.
        sqlite_conn: 인제스트 루프가 넘기면 연결 재사용(부팅·UI 렉 완화).
        """
        import hashlib as _hashlib
        import re as _re
        
        raw = (content or "").strip()
        if len(raw) < 10:
            return False
        norm = _re.sub(r"\s+", " ", raw).strip().lower()[:512]
        body_hash = _hashlib.sha256(norm.encode("utf-8")).hexdigest()
        hash_val = f"lpdf:{body_hash}"
        axis_label = ""
        ing_domain = domain
        try:
            if os.getenv("HWIDO_PDF_AXIS_ROUTING", "0").strip().lower() in ("1", "true", "yes", "on"):
                from hwido_pdf_knowledge_router import resolve_pdf_axis, routed_pdf_domain

                axis_label = resolve_pdf_axis(raw, source=source)
                ing_domain = routed_pdf_domain(raw, base_domain=domain)
                if axis_label and axis_label != "general":
                    ing_domain = f"pdf:{axis_label}"
        except Exception as e:
            logger.debug(f"[Memory] PDF 축 라우팅 생략: {e}")
        try:
            from hwido_pdf_knowledge_router import check_chunk_duplicate

            is_dup, _ = check_chunk_duplicate(
                self.db_path,
                raw,
                source=source,
                axis=axis_label or "general",
                conn=sqlite_conn,
            )
            if is_dup:
                return False
        except Exception as e:
            logger.debug(f"[Memory] PDF dedup 라우터: {e}")
        inserted = False
        own_conn = sqlite_conn is None
        conn = None
        try:
            conn = sqlite_conn if sqlite_conn is not None else sqlite3.connect(
                self.db_path, timeout=10
            )
            ex = conn.execute(
                "SELECT 1 FROM quantum_vector_docs WHERE embedding_hash=? LIMIT 1",
                (hash_val,),
            ).fetchone()
            if ex:
                return False
            conn.execute(
                "INSERT INTO quantum_vector_docs (embedding_hash, content, source, ts, axis_label) VALUES (?, ?, ?, ?, ?)",
                (hash_val, raw[:2000], source, datetime.now().isoformat(), axis_label or ""),
            )
            if own_conn:
                conn.commit()
            self._cache.append({"content": raw[:500], "source": source})
            inserted = True
        except Exception as e:
            logger.debug(f"[Memory] local_pdf 저장 실패: {e}")
            return False
        finally:
            if own_conn and conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        
        try:
            from hwido_embed_accelerator import (
                realtime_embed_enabled,
                schedule_chunk_embedding,
            )

            if realtime_embed_enabled():
                schedule_chunk_embedding(
                    self,
                    raw,
                    source,
                    ing_domain,
                    body_hash,
                    hash_val,
                )
            elif self._chroma_collection:
                embedding = _embed_with_visibility(
                    raw[:2000], task_type="retrieval_document"
                )
                if embedding is not None:
                    try:
                        doc_id = f"lpdf_{body_hash[:40]}"
                        meta = {
                            "source": source,
                            "domain": ing_domain,
                            "ts": datetime.now().isoformat(),
                            "phase": "active",
                            "embedding_hash": hash_val,
                        }
                        self._chroma_collection.add(
                            documents=[raw[:2000]],
                            embeddings=[embedding],
                            metadatas=[meta],
                            ids=[doc_id],
                        )
                        self._pruner_upsert(hash_val, source)
                        logger.info(
                            f"[Memory] ✅ 로컬 PDF 청크: {source[:36]} → {ing_domain} "
                            f"axis={axis_label or '-'}"
                        )
                    except Exception as e:
                        logger.debug(f"[Memory] 로컬 PDF Chroma add 실패(임베딩 OK): {e}")
        except ImportError:
            if self._chroma_collection:
                embedding = _embed_with_visibility(
                    raw[:2000], task_type="retrieval_document"
                )
                if embedding is not None:
                    try:
                        doc_id = f"lpdf_{body_hash[:40]}"
                        meta = {
                            "source": source,
                            "domain": ing_domain,
                            "ts": datetime.now().isoformat(),
                            "phase": "active",
                            "embedding_hash": hash_val,
                        }
                        self._chroma_collection.add(
                            documents=[raw[:2000]],
                            embeddings=[embedding],
                            metadatas=[meta],
                            ids=[doc_id],
                        )
                        self._pruner_upsert(hash_val, source)
                    except Exception as e:
                        logger.debug(f"[Memory] 로컬 PDF Chroma: {e}")
        
        self._increment_domain_mastery(ing_domain, delta=0.04)
        return True
    
    def _increment_domain_mastery(self, domain: str, delta: float = 0.1):
        """도메인 학습 시 숙련도 자동 증가"""
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            
            # 현재 숙련도 조회
            row = conn.execute("SELECT mastery_level FROM learning_domains WHERE domain=?", (domain,)).fetchone()
            
            if row:
                new_level = min(100.0, row[0] + delta)
                conn.execute("UPDATE learning_domains SET mastery_level=?, last_update=? WHERE domain=?",
                             (new_level, datetime.now().isoformat(), domain))
            else:
                conn.execute("INSERT INTO learning_domains (domain, mastery_level, last_update) VALUES (?, ?, ?)",
                             (domain, delta, datetime.now().isoformat()))
            
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug(f"[Memory] 도메인 숙련도 업데이트 실패: {e}")
    
    def _sqlite_axioms_for_query(self, query: str, limit: int = 5) -> List[Dict]:
        """Chroma 비활성 시: SQLite에서 질의·중점 토큰과 겹치는 문서(학술·OA 우선)."""
        q = (query or "").strip()
        if len(q) < 2:
            return []
        tokens: List[str] = []
        for w in re.findall(r"[\w가-힣]{2,}", q.lower()):
            if w.isdigit() and len(w) < 4:
                continue
            if w not in tokens:
                tokens.append(w)
            if len(tokens) >= 8:
                break
        try:
            for t in self.get_learning_focus_topics(5):
                for part in re.split(r"[,，、\s]+", t):
                    p = part.strip().lower()
                    if len(p) >= 2 and p not in tokens:
                        tokens.append(p)
                    if len(tokens) >= 12:
                        break
        except Exception:
            pass
        out: List[Dict] = []
        seen: set[str] = set()
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            cur = conn.cursor()
            cur.execute(
                """SELECT content, source FROM quantum_vector_docs
                   WHERE source LIKE '%_dialogue' AND length(content) > 40
                   ORDER BY id DESC LIMIT 2"""
            )
            for content, source in cur.fetchall():
                key = (content or "")[:80]
                if key in seen:
                    continue
                seen.add(key)
                out.append({"content": (content or "")[:700], "source": source or "synapse"})
            cur.execute(
                """SELECT content, source FROM quantum_vector_docs
                   WHERE source LIKE 'local_pdf|%'
                     AND length(content) > 120
                   ORDER BY id DESC LIMIT 2"""
            )
            for content, source in cur.fetchall():
                key = (content or "")[:80]
                if key in seen:
                    continue
                seen.add(key)
                out.append({"content": (content or "")[:900], "source": source or "local_pdf"})
            cur.execute(
                """SELECT content, source FROM quantum_vector_docs
                   WHERE source = 'local_corpus|library_index'
                     AND length(content) > 40
                   ORDER BY id DESC LIMIT 1"""
            )
            for content, source in cur.fetchall():
                key = (content or "")[:80]
                if key in seen:
                    continue
                seen.add(key)
                out.append({"content": (content or "")[:700], "source": source or "local_corpus"})
            cur.execute(
                """SELECT content, source FROM quantum_vector_docs
                   WHERE source = 'hwido_self_analysis' AND length(content) > 80
                   ORDER BY id DESC LIMIT 1"""
            )
            for content, source in cur.fetchall():
                key = (content or "")[:80]
                if key in seen:
                    continue
                seen.add(key)
                out.append({"content": (content or "")[:900], "source": source or "system_arch"})
            cur.execute(
                """SELECT content, source FROM quantum_vector_docs
                   WHERE (source LIKE 'oa+arxiv%' OR source LIKE 'self_evolution%')
                     AND length(content) > 120
                   ORDER BY id DESC LIMIT ?""",
                (max(2, min(4, limit)),),
            )
            for content, source in cur.fetchall():
                key = (content or "")[:80]
                if key in seen:
                    continue
                seen.add(key)
                out.append({"content": (content or "")[:900], "source": source or "sqlite"})
            for tok in tokens[:6]:
                if len(tok) < 2:
                    continue
                pat = f"%{tok}%"
                cur.execute(
                    """SELECT content, source FROM quantum_vector_docs
                       WHERE length(content) > 80 AND (content LIKE ? OR source LIKE ?)
                       ORDER BY
                         CASE WHEN source = 'local_corpus|library_index' THEN 0
                              WHEN source = 'hwido_self_analysis' THEN 1
                              WHEN source LIKE 'local_pdf|%' THEN 2 ELSE 3 END ASC,
                         CASE WHEN source LIKE 'rss+tavily%' OR source LIKE 'rss%' THEN 1 ELSE 0 END ASC,
                         id DESC
                       LIMIT 2""",
                    (pat, pat),
                )
                for content, source in cur.fetchall():
                    key = (content or "")[:80]
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append({"content": (content or "")[:900], "source": source or "sqlite"})
                    if len(out) >= limit * 2:
                        break
                if len(out) >= limit * 2:
                    break
            conn.close()
        except Exception as e:
            logger.debug(f"[Memory] sqlite axiom: {e}")
            return []
        return out[:limit]
    
    def _fetch_self_ingest_rows(self, last_id: int, limit: int = 20) -> List[tuple]:
        """자아형성용 습득 행 — holistic 모드면 채널별 균등 샘플."""
        try:
            from hwido_learning_policy import HOLISTIC_SELF_SOURCES, holistic_self_formation_enabled
        except ImportError:
            holistic_self_formation_enabled = lambda: False  # type: ignore
            HOLISTIC_SELF_SOURCES = ()  # type: ignore

        conn = sqlite3.connect(self.db_path, timeout=10)
        rows: List[tuple] = []
        if holistic_self_formation_enabled() and HOLISTIC_SELF_SOURCES:
            per = max(1, limit // max(1, len(HOLISTIC_SELF_SOURCES)))
            for prefix in HOLISTIC_SELF_SOURCES:
                pat = f"{prefix}%" if not prefix.endswith("|") else f"{prefix}%"
                cur = conn.execute(
                    """SELECT id, content, source FROM quantum_vector_docs
                       WHERE id > ? AND source LIKE ?
                         AND source NOT LIKE '%dialogue%'
                         AND source NOT LIKE '%shard%'
                         AND source NOT LIKE 'self_evolution|corpus_digest%'
                       ORDER BY id DESC LIMIT ?""",
                    (last_id, pat, per),
                )
                rows.extend(cur.fetchall())
            rows.sort(key=lambda r: int(r[0]))
            seen_id = set()
            deduped: List[tuple] = []
            for r in rows:
                if int(r[0]) in seen_id:
                    continue
                seen_id.add(int(r[0]))
                deduped.append(r)
            rows = deduped[:limit]
            if len(rows) < 4:
                extra = conn.execute(
                    """SELECT id, content, source FROM quantum_vector_docs
                       WHERE id > ? AND source NOT LIKE '%dialogue%'
                         AND source NOT LIKE '%shard%'
                         AND source NOT LIKE '%periodic_integration%'
                         AND source NOT LIKE 'self_evolution|corpus_digest%'
                       ORDER BY id ASC LIMIT ?""",
                    (last_id, limit),
                ).fetchall()
                for r in extra:
                    if int(r[0]) not in seen_id:
                        rows.append(r)
                        seen_id.add(int(r[0]))
                    if len(rows) >= limit:
                        break
        else:
            rows = conn.execute(
                """SELECT id, content, source FROM quantum_vector_docs
                   WHERE id > ? AND source NOT LIKE '%dialogue%'
                     AND source NOT LIKE '%shard%'
                     AND source NOT LIKE '%periodic_integration%'
                     AND source NOT LIKE 'self_evolution|corpus_digest%'
                   ORDER BY id ASC LIMIT ?""",
                (last_id, limit),
            ).fetchall()
        conn.close()
        return rows

    def ingest_new_corpus_into_self_evolution(self) -> Optional[str]:
        """새로 쌓인 습득(대화·보조도구·PDF·뉴스·학술 등)을 self_evolution으로 자기화."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            last = int(getattr(self, "_last_self_ingest_max_id", 0) or 0)
            if last == 0:
                row = conn.execute("SELECT COALESCE(MAX(id), 0) FROM quantum_vector_docs").fetchone()
                mx0 = int(row[0] or 0)
                conn.close()
                self._last_self_ingest_max_id = mx0
                self.set_system_kv("self_ingest_max_doc_id", str(mx0))
                return None
            conn.close()
            rows = self._fetch_self_ingest_rows(last, limit=24)
        except Exception as e:
            logger.debug(f"[Memory] self ingest: {e}")
            return None
        if not rows:
            return None
        max_id = max(int(r[0]) for r in rows)
        parts: List[str] = []
        for rid, c, s in rows:
            line = (c or "").strip().replace("\n", " ")[:480]
            if len(line) < 35:
                continue
            parts.append(f"· [{(s or '')[:52]}] {line}")
        if not parts:
            self._last_self_ingest_max_id = max_id
            self.set_system_kv("self_ingest_max_doc_id", str(max_id))
            return None
        try:
            from hwido_learning_policy import holistic_self_formation_enabled

            hdr = (
                "[자기화·진화 — 전 채널 습득(PDF·웹·뉴스·학술·번역·대화통합) 내부 참고. 사용자에게 이 머리말 출력 금지]\n"
                if holistic_self_formation_enabled()
                else "[자기화·진화 — 최근 습득(저널·학술·뉴스 등) 내부 참고. 사용자에게 이 머리말 출력 금지]\n"
            )
        except ImportError:
            hdr = "[자기화·진화 — 최근 습득 내부 참고. 사용자에게 이 머리말 출력 금지]\n"
        blob = hdr + "\n".join(parts[:14])[:1880]
        try:
            self.add_vector_memory(blob, source="self_evolution|corpus_digest", domain="self_evolution")
        except Exception as e:
            logger.debug(f"[Memory] self ingest add: {e}")
            return None
        self._last_self_ingest_max_id = max_id
        self.set_system_kv("self_ingest_max_doc_id", str(max_id))
        try:
            self.log_autonomous_action("learning", "SELF_CORPUS_INGEST", "INFO", f"rows={len(parts)} upto_id={max_id}")
        except Exception:
            pass
        return f"자기화 통합 {len(parts)}조각"
    
    def _pruner_upsert(self, embedding_hash: str, source_doc: str) -> None:
        try:
            pr = self._get_vector_pruner()
            if pr is not None:
                pr.upsert_on_ingest(embedding_hash, source_doc)
        except Exception as e:
            logger.debug(f"[Memory] pruner upsert: {e}")

    def _get_vector_pruner(self):
        if self._vector_pruner is None:
            try:
                from hwido_vector_pruner import VectorPrunerCoordinator

                self._vector_pruner = VectorPrunerCoordinator(self)
            except Exception as e:
                logger.debug(f"[Memory] vector pruner init: {e}")
        return self._vector_pruner

    def get_axioms_for_query(self, query: str, limit: int = 5) -> List[Dict]:
        """ChromaDB 벡터 검색 — 실패 시 SQLite/캐시 폴백."""
        if self._chroma_collection:
            query_embedding = _embed_with_visibility(query, task_type="retrieval_query")
            if query_embedding is not None:
                try:
                    pr = self._get_vector_pruner()
                    where = pr.chroma_where_active() if pr else None
                    kwargs = {
                        "query_embeddings": [query_embedding],
                        "n_results": limit,
                    }
                    if where:
                        kwargs["where"] = where
                    results = self._chroma_collection.query(**kwargs)
                    axioms = []
                    if results and results.get("documents"):
                        docs0 = results["documents"][0] if results["documents"] else []
                        metas0 = results.get("metadatas", [[]])[0] if results.get("metadatas") else []
                        for doc, meta in zip(docs0, metas0):
                            meta = meta or {}
                            if meta.get("phase") == "tombstone":
                                continue
                            axioms.append({"content": doc, "source": meta.get("source", "unknown")})
                        if pr and axioms:
                            try:
                                from hwido_vector_pruner import hits_from_chroma_results

                                pr.record_observations(
                                    hits_from_chroma_results(results, limit)
                                )
                            except Exception as e:
                                logger.debug(f"[Memory] pruner observe: {e}")
                    if axioms:
                        return axioms
                except Exception as e:
                    logger.debug(f"[Memory] ChromaDB 쿼리 실패: {e}")
        
        sql_ax = self._sqlite_axioms_for_query(query, limit)
        if sql_ax:
            return sql_ax
        recent = list(self._cache)[-limit:]
        return [{"content": x["content"], "source": x["source"]} for x in recent]
    
    def get_learning_domains(self) -> List[str]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute("SELECT domain FROM learning_domains ORDER BY mastery_level DESC LIMIT 10").fetchall()
            conn.close()
            return [r[0] for r in rows]
        except Exception:
            return []

    def get_learning_domain_levels(self) -> Dict[str, float]:
        """도메인 → 숙련도 맵 (내재 호기심·자유에너지 모듈용)."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute("SELECT domain, mastery_level FROM learning_domains").fetchall()
            conn.close()
            return {str(r[0]): float(r[1]) for r in rows if r and r[0] is not None}
        except Exception:
            return {}
    
    def log_autonomous_action(self, domain: str, decision: str, priority: str, reason: str):
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.execute("INSERT INTO autonomous_actions (domain, decision, priority, reason, ts) VALUES (?, ?, ?, ?, ?)",
                         (domain, decision, priority, reason, datetime.now().isoformat()))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug(f"[Memory] 액션 로그 실패: {e}")
    
    def save_ego_state(self, curiosity: float, resilience: float, optimization: float):
        """EGO 성장 상태 저장"""
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.execute("INSERT INTO ego_growth (curiosity, resilience, optimization, ts) VALUES (?, ?, ?, ?)",
                         (curiosity, resilience, optimization, datetime.now().isoformat()))
            conn.commit()
            conn.close()
            logger.info(f"[Memory] EGO 저장: curiosity={curiosity:.1f}, resilience={resilience:.1f}, optimization={optimization:.1f}")
        except Exception as e:
            logger.debug(f"[Memory] EGO 저장 실패: {e}")
    
    def get_latest_ego_state(self) -> Dict:
        """최근 EGO 상태 조회"""
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            row = conn.execute("SELECT curiosity, resilience, optimization FROM ego_growth ORDER BY id DESC LIMIT 1").fetchone()
            conn.close()
            
            if row:
                return {"curiosity": row[0], "resilience": row[1], "optimization": row[2]}
            return {"curiosity": 50.0, "resilience": 50.0, "optimization": 50.0}
        except Exception:
            return {"curiosity": 50.0, "resilience": 50.0, "optimization": 50.0}
    
    def save_user_directive_if_new(self, directive: str) -> bool:
        """최근 36시간 내 동일 문장이 없을 때만 저장."""
        d = (directive or "").strip()
        if len(d) < 6:
            return False
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            row = conn.execute(
                """SELECT 1 FROM user_directives WHERE directive = ?
                   AND ts >= datetime('now', '-36 hours') LIMIT 1""",
                (d,),
            ).fetchone()
            if row:
                conn.close()
                return False
            conn.execute(
                "INSERT INTO user_directives (directive, ts) VALUES (?, ?)",
                (d[:500], datetime.now().isoformat()),
            )
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.debug(f"[Memory] user_directive: {e}")
            return False
    
    def get_recent_user_directives(self, limit: int = 6) -> List[str]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(
                "SELECT directive FROM user_directives ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 20)),),
            ).fetchall()
            conn.close()
            return [r[0] for r in rows]
        except Exception:
            return []
    
    def save_integration_note(self, note: str, source: str = "auto") -> None:
        n = (note or "").strip()
        if len(n) < 8:
            return
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.execute(
                "INSERT INTO integration_notes (note, source, ts) VALUES (?, ?, ?)",
                (n[:500], (source or "")[:80], datetime.now().isoformat()),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug(f"[Memory] integration_notes: {e}")
    
    def get_recent_integration_notes(self, limit: int = 5) -> List[str]:
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(
                "SELECT note FROM integration_notes ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 20)),),
            ).fetchall()
            conn.close()
            return [r[0] for r in rows]
        except Exception:
            return []
    
    def get_recent_dialogue_turns(self, limit: int = 12) -> List[str]:
        """
        최근 대화 슬라이스(시간순: 오래된 턴 → 최신).
        source가 synapse_dialogue 또는 *dialogue 패턴(레거시)인 행 — LLM 연속용.
        """
        lim = max(1, min(48, int(limit)))
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(
                """SELECT content FROM quantum_vector_docs
                   WHERE source = 'synapse_dialogue'
                      OR source LIKE '%\\_dialogue' ESCAPE '\\'
                   ORDER BY id DESC LIMIT ?""",
                (lim,),
            ).fetchall()
            conn.close()
            out: List[str] = []
            for (c,) in reversed(rows):
                t = (c or "").strip()
                if len(t) >= 8:
                    out.append(t[:1950])
            return out
        except Exception as e:
            logger.debug(f"[Memory] get_recent_dialogue_turns: {e}")
            return []
    
    def fetch_recent_vector_summaries(self, limit: int = 12) -> List[str]:
        """통합 슬라이스용: 최근 저장 문서를 짧게 잘라 목록화."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(
                """SELECT source, content FROM quantum_vector_docs
                   WHERE source NOT LIKE '%periodic_integration%'
                     AND source NOT LIKE 'self_evolution|corpus_digest%'
                   ORDER BY id DESC LIMIT ?""",
                (max(1, min(limit, 30)),),
            ).fetchall()
            conn.close()
            out: List[str] = []
            for src, content in rows:
                c = (content or "").strip().replace("\n", " ")
                out.append(f"[{src}] {c[:220]}")
            return out
        except Exception as e:
            logger.debug(f"[Memory] fetch_recent_vector_summaries: {e}")
            return []

    def fetch_diverse_vector_summaries(self, limit: int = 18) -> List[str]:
        """자아형성·통합: PDF·웹·뉴스·학술·번역 등 채널별 최근 샘플."""
        try:
            from hwido_learning_policy import HOLISTIC_SELF_SOURCES
        except ImportError:
            return self.fetch_recent_vector_summaries(limit)

        out: List[str] = []
        per = max(1, limit // max(1, len(HOLISTIC_SELF_SOURCES)))
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            for prefix in HOLISTIC_SELF_SOURCES:
                pat = f"{prefix}%"
                rows = conn.execute(
                    """SELECT source, content FROM quantum_vector_docs
                       WHERE source LIKE ?
                         AND source NOT LIKE '%dialogue%'
                         AND source NOT LIKE 'self_evolution|corpus_digest%'
                       ORDER BY id DESC LIMIT ?""",
                    (pat, per),
                ).fetchall()
                for src, content in rows:
                    c = (content or "").strip().replace("\n", " ")
                    if len(c) >= 20:
                        out.append(f"[{src}] {c[:220]}")
            conn.close()
        except Exception as e:
            logger.debug(f"[Memory] fetch_diverse_vector_summaries: {e}")
        if len(out) < 4:
            out.extend(self.fetch_recent_vector_summaries(limit))
        return out[: max(limit, 4)]
    
    def insert_pending_approval(self, code_hash: str, intent_summary: str, ttl_sec: int) -> None:
        exp = int(time.time()) + max(60, int(ttl_sec))
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.execute(
                """INSERT INTO pending_dual_approvals (code_hash, intent_summary, created_ts, expires_at, consumed)
                   VALUES (?, ?, ?, ?, 0)""",
                (code_hash, intent_summary[:500], datetime.now().isoformat(), exp),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug(f"[Memory] insert_pending_approval: {e}")
    
    def find_valid_pending_id_by_hash(self, code_hash: str) -> Optional[int]:
        now = int(time.time())
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            row = conn.execute(
                """SELECT id FROM pending_dual_approvals
                   WHERE code_hash = ? AND consumed = 0 AND expires_at > ?
                   ORDER BY id DESC LIMIT 1""",
                (code_hash, now),
            ).fetchone()
            conn.close()
            return int(row[0]) if row else None
        except Exception as e:
            logger.debug(f"[Memory] find_valid_pending_id_by_hash: {e}")
            return None
    
    def mark_pending_consumed(self, row_id: int) -> None:
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.execute("UPDATE pending_dual_approvals SET consumed = 1 WHERE id = ?", (row_id,))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug(f"[Memory] mark_pending_consumed: {e}")
    
    def set_ephemeral_approval_slots(self, seconds: int = 180, slots: int = 1) -> None:
        self._ephemeral_until = time.time() + max(30, int(seconds))
        self._ephemeral_slots = max(0, int(slots))
    
    def try_consume_ephemeral_slot(self) -> bool:
        if time.time() > getattr(self, "_ephemeral_until", 0):
            return False
        if getattr(self, "_ephemeral_slots", 0) <= 0:
            return False
        self._ephemeral_slots -= 1
        return True
    
    def grant_self_guard_slots(self, slots: int = 1, seconds: int = 300) -> None:
        """HWIDO 자체 경로 조작용 1회(또는 n회) 슬롯. !승인 성공 시 부여."""
        self._self_guard_until = time.time() + max(30, int(seconds))
        self._self_guard_slots = max(0, int(slots))
    
    def try_consume_self_guard_slot(self) -> bool:
        if time.time() > getattr(self, "_self_guard_until", 0):
            return False
        if getattr(self, "_self_guard_slots", 0) <= 0:
            return False
        self._self_guard_slots -= 1
        return True
    
    def register_totp_challenge(self, intent_summary: str, ttl_sec: int = 900) -> None:
        """HWIDO 데이터·자체 조작 승인 창. OTP 없이는 아무도 통과 불가."""
        self._totp_challenge_until = time.time() + max(60, int(ttl_sec))
        self._totp_challenge_intent = (intent_summary or "")[:500]
        try:
            self.log_autonomous_action(
                "security",
                "TOTP_CHALLENGE_OPEN",
                "INFO",
                self._totp_challenge_intent[:240],
            )
        except Exception:
            pass
    
    def totp_challenge_active(self) -> bool:
        return time.time() < getattr(self, "_totp_challenge_until", 0)
    
    def clear_totp_challenge(self) -> None:
        self._totp_challenge_until = 0.0
        self._totp_challenge_intent = ""
    
    def clear_learning_focus_topics(self) -> None:
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.execute("DELETE FROM learning_focus_topics")
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug(f"[Memory] learning_focus clear: {e}")
    
    def set_learning_focus_topics(self, topics: List[str]) -> int:
        self.clear_learning_focus_topics()
        cleaned: List[str] = []
        for x in topics or []:
            t = (x or "").strip()[:80]
            if len(t) >= 2 and t not in cleaned:
                cleaned.append(t)
            if len(cleaned) >= 16:
                break
        if not cleaned:
            return 0
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            for i, t in enumerate(cleaned):
                conn.execute(
                    "INSERT INTO learning_focus_topics (topic, sort_order, ts) VALUES (?, ?, ?)",
                    (t, i, datetime.now().isoformat()),
                )
            conn.commit()
            conn.close()
            try:
                self.log_autonomous_action("learning", "FOCUS_TOPICS_SET", "INFO", ",".join(cleaned)[:220])
            except Exception:
                pass
        except Exception as e:
            logger.debug(f"[Memory] learning_focus set: {e}")
            return 0
        return len(cleaned)
    
    def get_learning_focus_topics(self, limit: int = 14) -> List[str]:
        lim = max(1, min(20, int(limit)))
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            rows = conn.execute(
                "SELECT topic FROM learning_focus_topics ORDER BY sort_order ASC, id ASC LIMIT ?",
                (lim,),
            ).fetchall()
            conn.close()
            return [r[0] for r in rows if r and r[0]]
        except Exception:
            return []
    
    def clear_expired_totp_lockout(self) -> None:
        if getattr(self, "_otp_lockout_until", 0) <= 0:
            return
        if time.time() >= self._otp_lockout_until:
            self._otp_lockout_until = 0.0
            self._otp_fail_count = 0
    
    def totp_lockout_active(self) -> bool:
        self.clear_expired_totp_lockout()
        return time.time() < getattr(self, "_otp_lockout_until", 0.0)
    
    def totp_lockout_remaining_sec(self) -> int:
        self.clear_expired_totp_lockout()
        until = float(getattr(self, "_otp_lockout_until", 0.0) or 0.0)
        if until <= 0:
            return 0
        return max(0, int(until - time.time()) + 1)
    
    def record_totp_failure(self) -> None:
        max_f = int(os.getenv("HWIDO_OTP_MAX_FAILS", "5") or 5)
        lock_sec = int(os.getenv("HWIDO_OTP_LOCKOUT_SEC", "300") or 300)
        self._otp_fail_count = int(getattr(self, "_otp_fail_count", 0)) + 1
        thr = max(3, min(20, max_f))
        if self._otp_fail_count >= thr:
            self._otp_lockout_until = time.time() + max(60, min(3600, lock_sec))
            try:
                self.log_autonomous_action(
                    "security",
                    "TOTP_LOCKOUT",
                    "WARN",
                    f"fail_count={self._otp_fail_count}",
                )
            except Exception:
                pass
    
    def reset_totp_failures(self) -> None:
        self._otp_fail_count = 0
        self._otp_lockout_until = 0.0

class OfflineCommandEngine:
    # 동사 다발 — "켜|열|띄워|시작|보여|이용|실행" 모두 포섭
    _V = r"(?:켜|열|띄워|시작|보여|이용|실행|돌려|on|run|start|open|launch)"
    NLP_CMD_MAP = [
        (rf"(메모장|notepad).*{_V}", ("notepad.exe", "open -a TextEdit")),
        (rf"(계산기|calc).*{_V}", ("calc.exe", "open -a Calculator")),
        (rf"(크롬|chrome).*{_V}", ("start chrome", "open -a 'Google Chrome'")),
        (rf"(엣지|edge|msedge).*{_V}", ("start msedge", "open -a 'Microsoft Edge'")),
        (rf"(파이어폭스|firefox).*{_V}", ("start firefox", "open -a Firefox")),
        (rf"(탐색기|explorer|파일\s*탐색기).*{_V}", ("explorer", "open .")),
        (rf"(powershell|파워\s*쉘|파워쉘).*{_V}", ("start powershell", "open -a Terminal")),
        (rf"(cmd|명령\s*프롬프트).*{_V}", ("start cmd", "open -a Terminal")),
        (rf"(vscode|vs\s*code|비주얼\s*스튜디오\s*코드).*{_V}", ("code", "code")),
        (r"(ip\s*주소).*(알려|확인)", ("ipconfig", "ifconfig")),
        (r"(네트워크).*(확인|진단)", ("ping 8.8.8.8 -n 4", "ping 8.8.8.8 -c 4")),
    ]

    # 자주 쓰는 사이트 URL 매핑 — "엣지로 네이버 띄워" 같은 자연 명령을 처리.
    SITE_URL_MAP = [
        (r"(네이버|naver)", "https://www.naver.com"),
        (r"(유튜브|youtube)", "https://www.youtube.com"),
        (r"(구글\s*닥스|google\s*docs)", "https://docs.google.com"),
        (r"(구글|google)\b", "https://www.google.com"),
        (r"(다음|daum)", "https://www.daum.net"),
        (r"(트위터|twitter|x\.com|엑스)", "https://x.com"),
        (r"(인스타|instagram)", "https://www.instagram.com"),
        (r"(페이스북|facebook)", "https://www.facebook.com"),
        (r"(깃허브|github)", "https://github.com"),
        (r"(레딧|reddit)", "https://www.reddit.com"),
        (r"(쿠팡|coupang)", "https://www.coupang.com"),
        (r"(아마존|amazon)", "https://www.amazon.com"),
        (r"(넷플릭스|netflix)", "https://www.netflix.com"),
        (r"(디스코드|discord)", "https://discord.com/app"),
        (r"(슬랙|slack)", "https://slack.com/signin"),
        (r"(노션|notion)", "https://www.notion.so"),
        (r"(챗gpt|chatgpt|gpt|openai)", "https://chat.openai.com"),
        (r"(클로드|claude|anthropic)", "https://claude.ai"),
        (r"(제미나이|gemini|구글\s*ai)", "https://gemini.google.com"),
    ]
    
    @staticmethod
    def _sovereign_pc() -> bool:
        """기본 켜짐: 미설정이면 전권(PC 셸·브라우저). 끄려면 HWIDO_FULL_PC=0."""
        v = os.getenv("HWIDO_FULL_PC", "").strip().lower()
        return v not in ("0", "false", "no", "off")
    
    @classmethod
    def execute(cls, cmd_text: str, memory_mgr=None):
        # 소뇌(cerebellum) 발화 — 학습된 자동 반사로 PC 명령 처리
        try:
            from hwido_brain_architecture import fire as _arch_fire
            _arch_fire("cerebellum", "pc_command")
        except Exception:
            pass
        cmd_lower = cmd_text.lower()
        
        # 자연어 사이트 매칭 — "엣지로 네이버 띄워줘" 같은 자연 명령을 우선 처리.
        # 브라우저 지정이 있으면 그 브라우저로, 없으면 기본 브라우저로 사이트를 연다.
        if cls._sovereign_pc():
            site_url = None
            for pat, url in cls.SITE_URL_MAP:
                if re.search(pat, cmd_lower, re.I):
                    site_url = url
                    break
            verb_hit = re.search(
                r"(켜|열|띄워|보여|이용|실행|보러|접속|open|launch|start)", cmd_lower
            )
            if site_url and verb_hit:
                browser_cmd = None
                if re.search(r"(엣지|edge|msedge)", cmd_lower, re.I):
                    browser_cmd = (
                        f'start msedge "{site_url}"'
                        if platform.system() == "Windows"
                        else f"open -a 'Microsoft Edge' '{site_url}'"
                    )
                elif re.search(r"(크롬|chrome)", cmd_lower, re.I):
                    browser_cmd = (
                        f'start chrome "{site_url}"'
                        if platform.system() == "Windows"
                        else f"open -a 'Google Chrome' '{site_url}'"
                    )
                elif re.search(r"(파이어폭스|firefox)", cmd_lower, re.I):
                    browser_cmd = (
                        f'start firefox "{site_url}"'
                        if platform.system() == "Windows"
                        else f"open -a Firefox '{site_url}'"
                    )
                try:
                    if browser_cmd:
                        subprocess.Popen(browser_cmd, shell=True)
                        return f"✅ 사이트 열기 요청 보냈습니다: {site_url}"
                    # 브라우저 미지정 → 기본 브라우저
                    if platform.system() == "Windows":
                        os.startfile(site_url)
                    else:
                        subprocess.run(["open", site_url], check=False, timeout=30)
                    return f"✅ 기본 브라우저로 열었습니다: {site_url}"
                except Exception as e:
                    return f"❌ 사이트 열기 실패: {e}"
        
        for pattern, (win_cmd, unix_cmd) in cls.NLP_CMD_MAP:
            if re.search(pattern, cmd_lower):
                cmd = win_cmd if platform.system() == "Windows" else unix_cmd
                try:
                    result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
                    if result.returncode == 0:
                        return f"✅ 명령 실행 완료: {cmd}\n{result.stdout[:300]}"
                    return f"⚠️ 명령 실행 오류: {cmd}\n{result.stderr[:300]}"
                except Exception as e:
                    return f"❌ 명령 실패: {e}"
        
        if cls._sovereign_pc():
            raw = cmd_text.strip()
            gm = re.search(
                r"(?:구글|google|웹)\s*(?:에서\s*)?['\"]?(.+?)['\"]?\s*(?:을|를|로\s*)?검색",
                cmd_text,
                re.I | re.DOTALL,
            )
            if gm:
                q = gm.group(1).strip()
                if len(q) > 1 and len(q) < 400:
                    gurl = f"https://www.google.com/search?q={quote_plus(q)}"
                    try:
                        if platform.system() == "Windows":
                            os.startfile(gurl)
                        else:
                            subprocess.run(["open", gurl], check=False, timeout=30)
                        return f"✅ 기본 브라우저에서 Google 검색을 열었습니다.\n쿼리: {q[:120]}"
                    except Exception as e:
                        return f"❌ 브라우저 검색 열기 실패: {e}"
            if raw.lower().startswith("!pc "):
                inner = raw[4:].strip()
                if not inner:
                    return "❓ !pc 뒤에 실행할 명령을 입력하세요."
                try:
                    from hwido_self_guard import pc_command_touches_hwido
                    from hwido_master_safety import start_dual_approval
                    
                    if memory_mgr is not None and pc_command_touches_hwido(inner):
                        if not memory_mgr.try_consume_self_guard_slot():
                            return start_dual_approval(
                                memory_mgr,
                                "!pc 이(가) HWIDO 설치·자체 리소스(소스·DB·.env 등)를 만집니다",
                            )
                    result = subprocess.run(
                        inner,
                        shell=True,
                        capture_output=True,
                        text=True,
                        timeout=180,
                        cwd=os.path.expanduser("~"),
                    )
                    out = (result.stdout or "") + (result.stderr or "")
                    tail = out[:1200] if out else "(출력 없음)"
                    return f"✅ !pc 완료 (코드 {result.returncode})\n{tail}"
                except Exception as e:
                    return f"❌ !pc 실행 실패: {e}"
            
            url_m = re.search(r"(https?://[^\s<>\"']+)", cmd_text)
            if url_m and re.search(r"(열|켜|접속|이동|봐|브라우저|사이트)", cmd_lower):
                url = url_m.group(1).rstrip(").,;]")
                try:
                    if platform.system() == "Windows":
                        os.startfile(url)
                    else:
                        subprocess.run(["open", url], check=False, timeout=30)
                    return f"✅ 기본 브라우저로 열기: {url}"
                except Exception as e:
                    return f"❌ URL 열기 실패: {e}"
        
        return f"❓ 매칭되는 PC 명령 없음: {cmd_text}"

class AgentToolBox:
    TOOLS = {
        "search_web": "웹 검색 (Tavily 또는 DuckDuckGo 요약)",
        "fetch_url": "URL 내용 가져오기",
        "execute_pc_command": "PC 직접 제어",
        "autonomous_web_learning": "자율 학습: arXiv+OpenAlex OA 논문·위키 참고 → VDB",
        "autonomous_news_digest": "공신력 RSS 국내·해외 뉴스 (경량/일간) → VDB",
        "self_maintain_runtime": "런타임 매니페스트 병합·선택 pip 업그레이드",
        "ingest_local_pdf_corpus": "로컬 폴더의 PDF(무료·공개 등 합법 자료) 텍스트 추출 → SQLite·Chroma 적재",
        "ingest_language_skill_corpus": "언어 스킬 JSON(local_corpus/language_skill) → SQLite 적재·대화 회수",
        "introspect_system": "전체 시스템·모듈 자기분석 텍스트",
        "write_hwido_module": "프로젝트 루트 내 쓰기(.env 제외). .py·DB·chroma 등은 Authenticator OTP `!승인` 후 1회",
        "monitor_network": "네트워크 트래픽",
    }
    
    def __init__(self, memory_mgr):
        self.memory = memory_mgr
        self._last_maintain_restart_requested = False
        self._auto_load_root_tools()
    
    def _auto_load_root_tools(self):
        try:
            from neural_network_traffic_monitor import ROOT_TOOLS
            for name, func in ROOT_TOOLS.items():
                self.TOOLS[name] = func.__doc__ or name
        except Exception:
            pass
    
    def execute(self, action: str, **params) -> str:
        if action == "execute_offline_pc_command":
            return OfflineCommandEngine.execute(params.get("command", ""), self.memory)
        
        if action == "self_maintain_runtime":
            return self._self_maintain_runtime()
        
        if action == "ingest_local_pdf_corpus":
            return self._ingest_local_pdf_corpus()

        if action == "ingest_language_skill_corpus":
            return self._ingest_language_skill_corpus()
        
        if action == "introspect_system":
            return self._introspect_system(params.get("persist", True))
        
        if action == "write_hwido_module":
            return self._write_hwido_module(params.get("path", ""), params.get("content", ""))
        
        if action == "autonomous_news_digest":
            fq = params.get("focus_queries")
            if isinstance(fq, str):
                fq = [fq] if fq.strip() else None
            return self._autonomous_news_digest(focus_queries=fq if isinstance(fq, list) else None)
        
        if action == "autonomous_web_learning":
            domain = params.get("domain", "ai")
            fp = (params.get("focus_phrase") or "").strip() or None
            return self._execute_web_learning(domain, focus_phrase=fp)
        
        if action == "fetch_url":
            url = params.get("url", "")
            return self._fetch_and_store_url(url, params.get("domain", "web"))
        
        if action == "search_web":
            return self._search_web(params.get("query", ""))
        
        return f"🛠️ 도구 실행: {action} {params}"
    
    def _search_web(self, query: str) -> str:
        """Tavily(키 있을 때) 또는 DuckDuckGo Instant Answer로 요약 스니펫 생성."""
        import requests
        
        q = (query or "").strip()[:500]
        if not q:
            return "[WEB_SNIPPETS]\n(빈 검색어)"
        lines = []
        key = os.getenv("TAVILY_API_KEY", "").strip()
        if key:
            try:
                r = requests.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": key,
                        "query": q,
                        "search_depth": "basic",
                        "max_results": 6,
                    },
                    timeout=22,
                )
                if r.status_code == 200:
                    data = r.json()
                    for it in (data.get("results") or [])[:6]:
                        title = (it.get("title") or "").strip()
                        content = (it.get("content") or "").strip()[:420]
                        u = (it.get("url") or "").strip()
                        if content or title:
                            lines.append(f"- {title}\n  {content}\n  출처: {u}")
                else:
                    lines.append(f"(Tavily HTTP {r.status_code})")
            except Exception as e:
                lines.append(f"(Tavily 오류: {e})")
        if not lines:
            try:
                r = requests.get(
                    "https://api.duckduckgo.com/",
                    params={"q": q, "format": "json", "no_html": 1, "skip_disambig": 1},
                    timeout=14,
                )
                data = r.json()
                ab = (data.get("AbstractText") or "").strip()
                if ab:
                    lines.append(ab[:1400])
                for t in (data.get("RelatedTopics") or [])[:10]:
                    if isinstance(t, dict) and t.get("Text"):
                        lines.append("- " + str(t["Text"])[:380])
            except Exception as e:
                lines.append(f"(DuckDuckGo 오류: {e})")
        body = "\n".join(lines) if lines else "(외부 검색 요약 없음)"
        return f"[WEB_SNIPPETS]\n{body[:3400]}"
    
    def _openalex_oa_works(self, search_phrase: str, year_lo: int, year_hi: int) -> str:
        """OpenAlex: 무료 OA 논문·리뷰 위주, 인용 수 기준 정렬 (공신력 프록시)."""
        import requests
        
        q = (search_phrase or "").strip()[:180]
        if not q:
            return ""
        mailto = (os.getenv("OPENALEX_MAILTO") or "hwido-research@localhost").strip()
        params = {
            "search": q,
            "filter": f"is_oa:true,publication_year:{year_lo}-{year_hi}",
            "sort": "cited_by_count:desc",
            "per_page": 5,
            "mailto": mailto,
        }
        headers = {"User-Agent": "HWIDO/25.0 (autonomous-learning; openalex)"}
        try:
            r = requests.get(
                "https://api.openalex.org/works",
                params=params,
                headers=headers,
                timeout=22,
            )
            if r.status_code != 200:
                return f"[OpenAlex] HTTP {r.status_code}"
            data = r.json()
            out = []
            for w in (data.get("results") or [])[:5]:
                title = (w.get("display_name") or w.get("title") or "").strip()
                year = w.get("publication_year") or ""
                cited = w.get("cited_by_count", 0)
                doi = (w.get("doi") or "").replace("https://doi.org/", "")
                oa_url = ""
                loc = w.get("best_oa_location") or {}
                if isinstance(loc, dict):
                    oa_url = (loc.get("landing_page_url") or loc.get("pdf_url") or "").strip()
                venue = ""
                pl = w.get("primary_location") or {}
                src = pl.get("source") if isinstance(pl, dict) else None
                if isinstance(src, dict):
                    venue = (src.get("display_name") or "").strip()
                abst = self._openalex_reconstruct_abstract(w.get("abstract_inverted_index"))
                line = f"· {title}\n  연도:{year} 인용:{cited} 저널/출처:{venue}\n  DOI:{doi}\n  OA:{oa_url or '(링크 메타만)'}"
                if abst:
                    line += f"\n  초록요약: {abst[:900]}"
                out.append(line)
            return "[OpenAlex OA 고인용·오픈액세스]\n" + "\n\n".join(out) if out else ""
        except Exception as e:
            logger.debug(f"[Kernel] OpenAlex 실패: {e}")
            return ""
    
    @staticmethod
    def _openalex_reconstruct_abstract(inverted: Optional[dict]) -> str:
        if not inverted or not isinstance(inverted, dict):
            return ""
        try:
            max_pos = -1
            for positions in inverted.values():
                if isinstance(positions, list):
                    for p in positions:
                        if isinstance(p, int) and p > max_pos:
                            max_pos = p
            if max_pos < 0:
                return ""
            words = [""] * (max_pos + 1)
            for word, positions in inverted.items():
                if not isinstance(positions, list):
                    continue
                for p in positions:
                    if isinstance(p, int) and 0 <= p < len(words):
                        words[p] = word
            return " ".join(words).strip()
        except Exception:
            return ""
    
    def _arxiv_recent_feed(self, search_query: str) -> str:
        """arXiv Atom API — 최신 제출·심사 전 프리프린트(SCI급 저널의 원고가 arXiv에 먼저 올라오는 경우가 많음)."""
        import requests
        import xml.etree.ElementTree as ET
        
        sq = (search_query or "").strip()
        if not sq:
            return ""
        params = {
            "search_query": sq,
            "start": 0,
            "max_results": 4,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
        headers = {"User-Agent": "HWIDO/25.0 (arxiv-api; +mailto:hwido-local)"}
        try:
            r = requests.get(
                "https://export.arxiv.org/api/query",
                params=params,
                headers=headers,
                timeout=20,
            )
            if r.status_code != 200:
                return f"[arXiv] HTTP {r.status_code}"
            root = ET.fromstring(r.content)
            ns = {"a": "http://www.w3.org/2005/Atom"}
            blocks = []
            for entry in root.findall("a:entry", ns)[:4]:
                title_el = entry.find("a:title", ns)
                summ_el = entry.find("a:summary", ns)
                id_el = entry.find("a:id", ns)
                title = (title_el.text or "").strip().replace("\n", " ")
                summ = (summ_el.text or "").strip().replace("\n", " ") if summ_el is not None else ""
                aid = (id_el.text or "").strip() if id_el is not None else ""
                blocks.append(f"· {title}\n  URL: {aid}\n  초록: {summ[:1100]}")
            return "[arXiv 최신 프리프린트]\n" + "\n\n".join(blocks) if blocks else ""
        except Exception as e:
            logger.debug(f"[Kernel] arXiv 실패: {e}")
            return ""
    
    def _wikipedia_learning_text(self, url: str) -> str:
        """위키백과 등 참고용 2차 요약(공개·출처 명확)."""
        import requests
        from bs4 import BeautifulSoup
        
        try:
            headers = {"User-Agent": "HWIDO/25.0 (autonomous-learning; Wikipedia)"}
            response = requests.get(url, headers=headers, timeout=12)
            soup = BeautifulSoup(response.text, "html.parser")
            paragraphs = soup.find_all("p")[:12]
            text = "\n".join([p.get_text().strip() for p in paragraphs if len(p.get_text().strip()) > 20])
            if len(text) < 40:
                links = soup.find_all("a")[:25]
                text = "\n".join([a.get_text().strip() for a in links if len(a.get_text().strip()) > 10])
            return text.strip()
        except Exception as e:
            logger.debug(f"[Kernel] 위키 스크랩 실패: {e}")
            return ""
    
    @staticmethod
    def _rss_strip_tag(tag: str) -> str:
        if not tag:
            return ""
        return tag.split("}", 1)[-1] if "}" in tag else tag
    
    def _rss_child_text(self, parent, name: str) -> str:
        for el in parent:
            if self._rss_strip_tag(el.tag) == name:
                t = (el.text or "").strip()
                if t:
                    return t
                for c in el:
                    if self._rss_strip_tag(c.tag) in ("p", "div"):
                        return (c.text or "").strip()[:800]
                return t
        return ""
    
    def _rss_atom_link(self, entry) -> str:
        for el in entry:
            if self._rss_strip_tag(el.tag) == "link":
                h = el.get("href")
                if h:
                    return h.strip()
        return ""
    
    def _rss_fetch_feed(self, url: str, feed_name: str, max_items: int) -> str:
        """RSS 2.0 / Atom 공통 단순 파서 (공개 피드)."""
        import requests
        import xml.etree.ElementTree as ET
        
        headers = {"User-Agent": "HWIDO/25.0 (news-rss-digest; +https://localhost)"}
        try:
            r = requests.get(url, headers=headers, timeout=14)
            if r.status_code != 200:
                return f"[{feed_name}] HTTP {r.status_code}\n"
            root = ET.fromstring(r.content)
            lines = [f"── {feed_name} ({url[:60]}…)"]
            n = 0
            for el in root.iter():
                tag = self._rss_strip_tag(el.tag)
                if tag == "item" and n < max_items:
                    title = self._rss_child_text(el, "title")
                    link = self._rss_child_text(el, "link")
                    if not link:
                        for sub in el:
                            st = self._rss_strip_tag(sub.tag)
                            if st == "link":
                                link = (sub.text or "").strip() or (sub.get("href") or "").strip()
                                if link:
                                    break
                    desc = self._rss_child_text(el, "description")[:500]
                    if title:
                        lines.append(f"· {title}\n  {link}\n  {desc}")
                        n += 1
                elif tag == "entry" and n < max_items:
                    title = self._rss_child_text(el, "title")
                    link = self._rss_atom_link(el)
                    summ = self._rss_child_text(el, "summary") or self._rss_child_text(el, "content")
                    summ = (summ or "")[:500]
                    if title:
                        lines.append(f"· {title}\n  {link}\n  {summ}")
                        n += 1
            if len(lines) <= 1:
                return ""
            return "\n".join(lines) + "\n"
        except Exception as e:
            logger.debug(f"[Kernel] RSS 실패 {feed_name}: {e}")
            return ""
    
    def _tavily_news_headlines(self, query: str) -> str:
        import requests
        
        key = os.getenv("TAVILY_API_KEY", "").strip()
        if not key:
            return ""
        try:
            r = requests.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": key,
                    "query": query[:200],
                    "search_depth": "basic",
                    "topic": "news",
                    "max_results": 6,
                },
                timeout=22,
            )
            if r.status_code != 200:
                return ""
            data = r.json()
            lines = [f"[Tavily 뉴스] {query[:80]}"]
            for it in (data.get("results") or [])[:6]:
                t = (it.get("title") or "").strip()
                c = (it.get("content") or "").strip()[:320]
                u = (it.get("url") or "").strip()
                if t:
                    lines.append(f"· {t}\n  {c}\n  {u}")
            return "\n".join(lines) if len(lines) > 1 else ""
        except Exception as e:
            logger.debug(f"[Kernel] Tavily news: {e}")
            return ""
    
    def _autonomous_news_digest(self, focus_queries: Optional[List[str]] = None) -> str:
        """
        공신력 매체 RSS + (일간 시) Tavily 뉴스 토픽.
        매 자율 주기: 경량 롤링. 날짜가 바뀌면 확장 일간 다이제스트.
        focus_queries: 중점 학습 키워드가 있으면 Tavily로 관련 헤드라인 보강.
        """
        if os.getenv("HWIDO_NEWS_RSS_DISABLED", "").strip().lower() in ("1", "true", "yes", "on"):
            return "⏸️ 뉴스 RSS 비활성(HWIDO_NEWS_RSS_DISABLED)"
        
        state_path = os.path.join(os.path.dirname(self.memory.db_path), ".hwido_news_digest_day")
        today = datetime.now().date().isoformat()
        full_daily = True
        try:
            if os.path.isfile(state_path):
                with open(state_path, "r", encoding="utf-8") as f:
                    if f.read().strip() == today:
                        full_daily = False
        except Exception:
            pass
        
        # 국내: 통신사·종합지 RSS (무료 공개) — resolve: .env > overrides.json > 기본
        kr_default = [
            ("연합뉴스", "https://www.yna.co.kr/rss/all.xml"),
            ("중앙일보", "https://rss.joins.com/joins_news_list.xml"),
            ("동아일보", "https://rss.donga.com/total.xml"),
            ("한겨레", "https://www.hani.co.kr/rss/lead.xml"),
            ("매일경제", "https://www.mk.co.kr/rss/30000001/"),
        ]
        intl_default = [
            ("BBC World", "http://feeds.bbci.co.uk/news/world/rss.xml"),
            ("Guardian World", "https://www.theguardian.com/world/rss"),
            ("NPR World", "https://feeds.npr.org/1004/rss.xml"),
            ("Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml"),
            ("NYT World", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"),
            ("Washington Post World", "https://feeds.washingtonpost.com/rss/world"),
        ]
        
        try:
            from hwido_self_maintain import resolve_news_feed_lists
            
            kr_feeds, intl_feeds = resolve_news_feed_lists(kr_default, intl_default)
        except Exception as e:
            logger.debug(f"[Kernel] 뉴스 피드 resolve 실패: {e}")
            kr_feeds, intl_feeds = kr_default, intl_default
        
        per = 8 if full_daily else 4
        max_feeds_kr = len(kr_feeds) if full_daily else min(3, len(kr_feeds))
        max_feeds_intl = len(intl_feeds) if full_daily else min(3, len(intl_feeds))
        
        chunks = ["[공신력 뉴스 RSS — 국내·해외]"]
        if full_daily:
            chunks.append(f"(일간 확장 수집 {today})")
        else:
            chunks.append("(경량 롤링 수집)")
        
        for name, u in kr_feeds[:max_feeds_kr]:
            blk = self._rss_fetch_feed(u, f"국내·{name}", per)
            if blk:
                chunks.append(blk)
        
        for name, u in intl_feeds[:max_feeds_intl]:
            blk = self._rss_fetch_feed(u, f"해외·{name}", per)
            if blk:
                chunks.append(blk)
        
        if full_daily and os.getenv("TAVILY_API_KEY", "").strip():
            chunks.append(
                self._tavily_news_headlines("South Korea major news today")
            )
            chunks.append(
                self._tavily_news_headlines("international world news headlines today")
            )
        
        fq = [x for x in (focus_queries or []) if (x or "").strip()]
        if fq and os.getenv("TAVILY_API_KEY", "").strip():
            for q in fq[:2]:
                qt = (q or "").strip()[:100]
                if len(qt) >= 2:
                    chunks.append(self._tavily_news_headlines(f"{qt} news"))
        
        text = "\n".join(c for c in chunks if c)
        
        if len(text) > 120:
            if full_daily:
                try:
                    with open(state_path, "w", encoding="utf-8") as f:
                        f.write(today)
                except Exception:
                    pass
            self.memory.add_vector_memory(
                text[:2000],
                source="rss+tavily|news_digest",
                domain="news_digest",
            )
            mode = "일간" if full_daily else "롤링"
            return f"✅ 뉴스 습득({mode}): {len(text)}자 → VDB (domain=news_digest)"
        
        return "⚠️ 뉴스 RSS 수집 실패(피드 응답 없음)"
    
    def _self_maintain_runtime(self) -> str:
        """원격 매니페스트 병합 + 선택 pip. 주기는 호출부에서 게이트."""
        self._last_maintain_restart_requested = False
        try:
            from hwido_self_maintain import (
                should_run_maintain,
                run_self_maintain_cycle,
            )
            
            interval = float(os.getenv("HWIDO_SELF_MAINTAIN_INTERVAL_SEC", "86400") or 86400)
            if not should_run_maintain(interval):
                return "⏸️ 자가 유지보수 주기 미도래"
            msg, want_restart = run_self_maintain_cycle()
            self._last_maintain_restart_requested = bool(want_restart)
            return msg
        except Exception as e:
            logger.warning(f"[Kernel] self_maintain: {e}")
            return f"❌ self_maintain: {e}"
    
    def _ingest_local_pdf_corpus(self) -> str:
        """로컬 PDF 폴더 스캔 → 텍스트 청크를 VDB에 적재."""
        try:
            from hwido_language_skill_corpus import migrate_json_from_pdf_folder
            from hwido_local_pdf_corpus import (
                ingest_local_pdf_folder,
                sweep_completed_local_pdfs,
            )

            migrate_json_from_pdf_folder()
            sweep_msg = sweep_completed_local_pdfs(self.memory)
            main = ingest_local_pdf_folder(self.memory)
            if sweep_msg.startswith("✅"):
                return f"{main}\n{sweep_msg}"
            return main
        except Exception as e:
            logger.warning(f"[Kernel] local_pdf: {e}")
            return f"❌ 로컬 PDF 인제스트: {e}"

    def _ingest_language_skill_corpus(self) -> str:
        try:
            from hwido_language_skill_corpus import ingest_language_skill_folder

            return ingest_language_skill_folder(self.memory)
        except Exception as e:
            logger.warning(f"[Kernel] language_skill: {e}")
            return f"❌ 언어 스킬 인제스트: {e}"
    
    def _write_hwido_module(self, relative_path: str, content: str) -> str:
        """프로젝트 루트 이하 파일 덮어쓰기. HWIDO 본체 경로는 TOTP 승인 슬롯 필요."""
        if os.getenv("HWIDO_SELF_MUTATION_ALLOWED", "1").strip().lower() in ("0", "false", "no", "off"):
            return "❌ HWIDO_SELF_MUTATION_ALLOWED 가 꺼져 있습니다(1/true 로 켜세요)."
        from hwido_self_guard import write_relative_is_protected
        from hwido_master_safety import start_dual_approval
        
        root = os.path.dirname(os.path.abspath(__file__))
        rp = (relative_path or "").strip().replace("\\", "/")
        if ".." in rp or rp.startswith("/"):
            return "❌ 상대 경로만 허용( .. 불가 )."
        low = rp.lower()
        if ".env" in low or low.endswith(".env") or os.path.basename(low) == ".env":
            return "❌ .env 는 이 경로로 수정할 수 없습니다."
        full = os.path.normpath(os.path.join(root, rp))
        root_n = os.path.normpath(root)
        if not full.startswith(root_n + os.sep) and full != root_n:
            return "❌ 프로젝트 루트 밖입니다."
        if write_relative_is_protected(rp):
            if not self.memory.try_consume_self_guard_slot():
                return start_dual_approval(self.memory, f"HWIDO 자체 경로 쓰기: {rp}")
        body = content or ""
        if len(body) > 240_000:
            return "❌ 내용이 너무 큽니다(240KB 이하)."
        try:
            with open(full, "w", encoding="utf-8", newline="\n") as f:
                f.write(body)
            logger.info(f"[Kernel] write_hwido_module 저장: {full}")
            return f"✅ 저장 완료: {rp}"
        except Exception as e:
            return f"❌ 저장 실패: {e}"
    
    def _introspect_system(self, persist: bool = True) -> str:
        try:
            from hwido_self_analysis import build_system_snapshot_full, persist_system_snapshot
            
            txt = build_system_snapshot_full()
            extra = ""
            if persist and str(persist).lower() not in ("0", "false", "no"):
                extra = " | " + persist_system_snapshot(self.memory)
            return f"[SYSTEM_INTROSPECT]\n{txt[:4500]}{extra}"
        except Exception as e:
            return f"❌ introspect: {e}"
    
    def _execute_web_learning(self, domain: str, focus_phrase: Optional[str] = None) -> str:
        """
        자율 학습: (1) arXiv 최신 프리프린트 (2) OpenAlex 무료 OA 고인용 논문
        (3) 부족 시 위키·신뢰 참고 페이지. 공신력·재현 가능 출처 위주.
        focus_phrase: 마스터 중점 키워드 — OpenAlex·위키·Tavily를 해당 주제로 우선.
        """
        domain = (domain or "general").strip()
        fp = (focus_phrase or "").strip() or None
        year_hi = datetime.now().year
        year_lo = max(2000, year_hi - 3)
        
        # 도메인별 arXiv 카테고리(또는 None) + OpenAlex 검색어
        LEARN_PROFILE = {
            "ai": {
                "arxiv": "cat:cs.AI+OR+cat:cs.LG+OR+cat:cs.CL",
                "search": "deep learning transformer neural architecture",
                "wiki": "https://en.wikipedia.org/wiki/Artificial_intelligence",
            },
            "programming": {
                "arxiv": "cat:cs.SE+OR+cat:cs.PL+OR+cat:cs.DC",
                "search": "software engineering programming languages distributed systems",
                "wiki": "https://en.wikipedia.org/wiki/Computer_programming",
            },
            "robotics": {
                "arxiv": "cat:cs.RO+OR+cat:cs.SY",
                "search": "robotics manipulation motion planning SLAM",
                "wiki": "https://en.wikipedia.org/wiki/Robotics",
            },
            "finance": {
                "arxiv": "cat:q-fin.PM+OR+cat:q-fin.GN+OR+cat:q-fin.TR",
                "search": "asset pricing market microstructure econometrics finance",
                "wiki": "https://en.wikipedia.org/wiki/Finance",
            },
            "geopolitics": {
                "arxiv": None,
                "search": "international relations security studies geopolitics diplomacy",
                "wiki": "https://en.wikipedia.org/wiki/International_relations",
            },
            "culture": {
                "arxiv": None,
                "search": "cultural heritage digital humanities museum studies",
                "wiki": "https://en.wikipedia.org/wiki/Culture",
            },
            "society": {
                "arxiv": None,
                "search": "public policy governance inequality sociology",
                "wiki": "https://en.wikipedia.org/wiki/Society",
            },
            "history": {
                "arxiv": None,
                "search": "historiography world history archival digital history",
                "wiki": "https://en.wikipedia.org/wiki/History",
            },
            "science": {
                "arxiv": "cat:physics.pop-ph+OR+cat:physics.soc-ph+OR+cat:stat.ML",
                "search": "interdisciplinary physics statistics reproducible research",
                "wiki": "https://en.wikipedia.org/wiki/Science",
            },
            "tech": {
                "arxiv": "cat:cs.CE+OR+cat:cs.SY+OR+cat:cs.IR",
                "search": "technology innovation information retrieval systems",
                "wiki": "https://en.wikipedia.org/wiki/Technology",
            },
            "quantum": {
                "arxiv": "cat:quant-ph",
                "search": "quantum computing error correction quantum information",
                "wiki": "https://en.wikipedia.org/wiki/Quantum_computing",
            },
            "general": {
                "arxiv": "cat:cs.AI+OR+cat:stat.ML",
                "search": "machine learning interdisciplinary open science",
                "wiki": "https://en.wikipedia.org/wiki/Open_science",
            },
            "self_evolution": {
                "arxiv": "cat:cs.AI+OR+cat:cs.LG",
                "search": "meta-learning lifelong learning autonomous agents",
                "wiki": "https://en.wikipedia.org/wiki/Meta-learning_(computer_science)",
            },
            "human_attachment": {
                "arxiv": None,
                "search": "attachment theory secure base internal working model",
                "wiki": "https://ko.wikipedia.org/wiki/%EC%95%A0%EC%B0%A9%EC%9D%B4%EB%A1%A0",
            },
            "human_tom": {
                "arxiv": "cat:cs.CY+OR+cat:q-bio.NC",
                "search": "theory of mind mentalizing social cognition",
                "wiki": "https://en.wikipedia.org/wiki/Theory_of_mind",
            },
            "human_morality": {
                "arxiv": None,
                "search": "moral foundations theory righteous mind care harm fairness",
                "wiki": "https://en.wikipedia.org/wiki/Moral_foundations_theory",
            },
            "human_network": {
                "arxiv": "cat:cs.SI+OR+cat:physics.soc-ph",
                "search": "weak ties social network analysis bridging social capital",
                "wiki": "https://en.wikipedia.org/wiki/Social_network_analysis",
            },
            "human_empathy": {
                "arxiv": None,
                "search": "empathy altruism compassion nonviolent communication",
                "wiki": "https://en.wikipedia.org/wiki/Empathy",
            },
            "korean_relate": {
                "arxiv": None,
                "search": "Korean Confucianism jeong cross-cultural psychology",
                "wiki": "https://en.wikipedia.org/wiki/Korean_Confucianism",
            },
            "human_dramaturgy": {
                "arxiv": None,
                "search": "Goffman presentation of self everyday life impression management",
                "wiki": "https://en.wikipedia.org/wiki/Dramaturgy_(sociology)",
            },
        }
        if fp:
            prof = dict(LEARN_PROFILE["general"])
            base_s = str(prof.get("search", ""))
            prof["search"] = (fp[:200] + " " + base_s)[:240]
            prof["arxiv"] = "cat:cs.CL+OR+cat:stat.AP+OR+cat:cs.CY+OR+cat:econ.GN+OR+cat:q-fin.EC"
            prof["wiki"] = (
                "https://en.wikipedia.org/w/index.php?search="
                + quote_plus(fp[:120])
                + "&title=Special%3ASearch&profile=default&fulltext=1"
            )
            domain = "focus"
        else:
            prof = dict(LEARN_PROFILE.get(domain, LEARN_PROFILE["general"]))
        try:
            from hwido_self_maintain import load_runtime_overrides
            
            ov = load_runtime_overrides()
            lw = ov.get("learning_wiki") or {}
            if isinstance(lw, dict) and domain in lw:
                wu = str(lw[domain]).strip()
                if wu.startswith("http://") or wu.startswith("https://"):
                    prof["wiki"] = wu
            axo = ov.get("arxiv_query_overrides") or {}
            if isinstance(axo, dict) and domain in axo and str(axo[domain]).strip():
                prof["arxiv"] = str(axo[domain]).strip()[:400]
            so = ov.get("openalex_search_overrides") or {}
            if isinstance(so, dict) and domain in so and str(so[domain]).strip():
                prof["search"] = str(so[domain]).strip()[:240]
        except Exception as e:
            logger.debug(f"[Kernel] runtime overrides 적용 실패: {e}")
        
        parts = []
        ax_q = prof.get("arxiv")
        if ax_q:
            ax = self._arxiv_recent_feed(ax_q)
            if ax:
                parts.append(ax)
        oa = self._openalex_oa_works(prof.get("search", "science"), year_lo, year_hi)
        if oa:
            parts.append(oa)
        
        if fp and os.getenv("TAVILY_API_KEY", "").strip():
            try:
                tw = self._search_web(f"{fp} 서적 저널 개요")
                if tw and len(tw) > 40:
                    parts.append(tw[:2400])
            except Exception as e:
                logger.debug(f"[Kernel] focus Tavily: {e}")
        
        wiki_url = prof.get("wiki") or "https://en.wikipedia.org/wiki/Open_access"
        wiki_txt = self._wikipedia_learning_text(wiki_url)
        if wiki_txt and len(wiki_txt) > 80:
            parts.append(f"[참고: 백과 요약]\n출처:{wiki_url}\n{wiki_txt[:1400]}")
        
        text = "\n\n---\n\n".join(parts)
        src_tag = f"oa+arxiv+ref|{domain}"
        if fp:
            src_tag = f"oa+arxiv+ref+focus|{fp[:40]}"
        
        if len(text) > 50:
            self.memory.add_vector_memory(text[:2000], source=src_tag, domain=domain)
            return f"✅ 학술·OA 학습 완료: {domain} — {len(text)}자 (arXiv/OpenAlex/참고) → VDB"
        
        return f"⚠️ 학습 실패: {domain} — 수집 텍스트 부족"
    
    def _fetch_and_store_url(self, url: str, domain: str) -> str:
        """특정 URL 내용 가져와서 VDB 저장"""
        import requests
        from bs4 import BeautifulSoup
        
        try:
            headers = {"User-Agent": "Mozilla/5.0"}
            response = requests.get(url, headers=headers, timeout=10)
            soup = BeautifulSoup(response.text, "html.parser")
            
            # 본문 추출
            paragraphs = soup.find_all("p")
            text = "\n".join([p.get_text().strip() for p in paragraphs[:30]])
            
            if len(text) > 50:
                self.memory.add_vector_memory(text[:2000], source=url, domain=domain)
                return f"✅ URL 학습 완료: {len(text)}자 → VDB"
            
            return "⚠️ 유효한 내용 없음"
        
        except Exception as e:
            return f"❌ URL 접근 실패: {e}"

class HwidoKernel:
    def __init__(self, db_path=DB_PATH):
        self.memory_manager = MemoryManager(db_path)
        self.toolbox = AgentToolBox(self.memory_manager)
        self.brain = None
        self.autonomy = None
        # 휘도 주권 자아 핸들. HwidoOSController가 부팅 직후 attach_self로 등록한다.
        # 원격 API·외부 모듈은 이 핸들을 통해 항상 '휘도(주체)'에게 요청해야 한다.
        self.self_layer = None
        self._running = False
        logger.info("[Kernel] v25.0 Sovereign Kernel 초기화")
    
    def start(self):
        self._running = True
        logger.info("[Kernel] ✅ 커널 가동")
    
    def stop(self):
        self._running = False
        logger.info("[Kernel] 커널 정지")
    
    def attach_brain(self, brain):
        self.brain = brain
        self.brain.attach_memory(self.memory_manager)
        logger.info("[Kernel] Brain 연결 완료")
    
    def attach_autonomy(self, autonomy):
        self.autonomy = autonomy
        logger.info("[Kernel] Autonomy 연결 완료")
    
    def attach_self(self, self_layer):
        """휘도 주권 자아 등록 — 이 시점부터 모든 응답 경로의 주어는 '휘도'."""
        self.self_layer = self_layer
        logger.info("[Kernel] HWIDO 주권자아 연결 완료 (자아 = 주체, Brain = 도구)")
    
    def process_tool_action(self, action_spec: Dict) -> str:
        action = action_spec.get("action", "")
        params = {k: v for k, v in action_spec.items() if k != "action"}
        return self.toolbox.execute(action, **params)
    
    def get_current_state(self, user_query: Optional[str] = None) -> str:
        """
        LLM에 주입할 system_state 블록 구성.
          · user_query를 받으면 컨텍스트 게이트 적용 → 과거 대화 스냅샷·통합 힌트는
            관련 있을 때만 포함. 짧은 인사/무관 질문엔 제외해 잡음 차단.
        """
        clock = build_local_time_context_block()
        try:
            from hwido_self_analysis import build_runtime_fingerprint_tiny
            
            self_run = build_runtime_fingerprint_tiny()
            if self_run.strip():
                clock = (
                    f"{clock}\n[SELF_RUN — 이 프로세스의 실행·핵심파일 지문, 사용자에게 이 제목 출력 금지]\n"
                    f"{self_run}\n"
                )
        except Exception:
            pass
        vdb_count = len(self.memory_manager._cache)
        engines = []
        if os.getenv("GEMINI_API_KEY", "").strip():
            engines.append("Gemini")
        if os.getenv("GROQ_API_KEY", "").strip():
            engines.append("Groq")
        if os.getenv("OPENROUTER_API_KEY", "").strip():
            engines.append("OpenRouter")
        if os.getenv("TAVILY_API_KEY", "").strip():
            engines.append("Tavily검색")
        eng = ",".join(engines) if engines else "없음"
        base = f"VDB:{vdb_count}개 | LLM후보:{eng} | 커널:{'✅활성' if self._running else '⏸️대기'}"
        ft: List[str] = []
        try:
            ft = self.memory_manager.get_learning_focus_topics(5)
        except Exception:
            ft = []
        if ft:
            base += f" | 중점학습:{','.join(ft)}"
        hint_block = ""
        try:
            dirs = self.memory_manager.get_recent_user_directives(6)
            if dirs:
                hint_block = (
                    "[마스터_최근_지시 — 응답에 반영. 이 블록 제목은 사용자에게 출력하지 마시오]\n"
                    + "\n".join(f"- {x}" for x in dirs)
                    + "\n"
                )
        except Exception:
            pass
        if ft:
            hint_block += (
                "[대화_스타일_중점 — 반영하되 이 블록 제목·태그는 출력 금지]\n"
                "- 자연스러운 한국어, 짧은 공감 한 문장 허용. 나열·보고체·과한 메타(모델/API 이름)는 피할 것.\n"
                f"- 마스터 중점 주제: {', '.join(ft)}\n\n"
            )
        ws_block = ""
        try:
            from hwido_global_workspace import build_awareness_broadcast_block

            ws_block = build_awareness_broadcast_block(user_query, self.memory_manager)
        except Exception:
            pass
        try:
            from hwido_context_filter import (
                filter_past_blocks,
                is_lightweight_chat,
            )

            n_snap = int(os.getenv("HWIDO_STATE_DIALOGUE_SNAPSHOT_TURNS", "2") or 2)
            turns_snap = self.memory_manager.get_recent_dialogue_turns(max(1, min(6, n_snap)))
            if turns_snap:
                if user_query is None:
                    relevant = turns_snap
                elif is_lightweight_chat(user_query):
                    relevant = []
                else:
                    relevant = filter_past_blocks(user_query, turns_snap, max_blocks=2)
                if relevant:
                    joined = "\n---\n".join(relevant)[-1600:]
                    hint_block += (
                        "[뉴런_단기_연속_스냅샷 — 재부팅 후에도 맥락 이어짐, 이 블록 제목 출력 금지]\n"
                        f"{joined}\n\n"
                    )
        except Exception:
            pass
        try:
            from hwido_self_analysis import build_system_snapshot_compact

            snap = build_system_snapshot_compact()
            state = f"{ws_block}{clock}\n{hint_block}{base}\n{snap[:1500]}"
        except Exception:
            state = f"{ws_block}{clock}\n{hint_block}{base}"
        try:
            meta_self = _build_meta_self_context_block(self.memory_manager)
            if meta_self:
                state = f"{meta_self}\n{state}"
        except Exception:
            pass
        try:
            from hwido_master_context import inject_master_context_into_state

            state = inject_master_context_into_state(state, self.memory_manager)
        except Exception:
            pass
        try:
            from hwido_agent_skills import build_agent_skills_block

            skills = build_agent_skills_block()
            if skills:
                state = f"{skills}\n{state}"
        except Exception:
            pass
        return state
    
    def get_status(self) -> Dict:
        import psutil
        if not hasattr(self, "_cpu_percent_cached"):
            self._cpu_percent_cached = 0.0
        self._cpu_percent_cached = psutil.cpu_percent(interval=None)
        return {
            "running": self._running,
            "vector_db_count": len(self.memory_manager._cache),
            "system": {
                "cpu_percent": self._cpu_percent_cached,
                "memory_percent": psutil.virtual_memory().percent,
            },
        }
