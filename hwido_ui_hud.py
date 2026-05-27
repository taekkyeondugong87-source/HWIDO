"""
hwido_ui_hud.py — v25.1 "Quantum HUD EX" (3D Tilt Edition)
상태·대화(HUD)·입력 — Deep Space Glassmorphism + Dynamic 3D Perspective
성능 최적화: 60fps Throttled Mouse Tracking · GPU-Friendly Transform · Zero-Lag Signal Path

Typography: Windows 맑은 고딕(카톡과 동일 계열), 대화 10pt·입력 11pt 컴팩트.
HWIDO_HUD_FONT_SCALE(기본 1.0), HWIDO_HUD_FONT 로 폰트 강제.
"""
from PyQt5.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QLabel,
    QFrame,
    QScrollArea,
    QSizePolicy,
    QGraphicsDropShadowEffect,
)
from PyQt5.QtCore import (
    QObject,
    pyqtSignal,
    Qt,
    QTimer,
    QEvent,
    QPoint,
)
from PyQt5.QtGui import QFontDatabase, QInputMethodEvent, QColor, QFont, QTransform
from typing import Any, Callable, List, Optional
import html
import logging
import os
import queue
import time
import time

MAX_LOG_LINES = 500

# 레이아웃 비율 (글자 클리핑 방지)
_HUD_OUTER_MARGIN = 14
_HUD_SECTION_GAP = 10
_HUD_STATUS_MIN_H = 52
_HUD_STATUS_MAX_H = 96
_HUD_QUOTIENT_STRIP_H = 38
_HUD_LEARNING_STRIP_H = 38
_HUD_INPUT_MIN_H = 96
_HUD_CHAT_STRETCH = 7
_HUD_INPUT_STRETCH = 2
_HUD_TOAST_MIN_H = 68
_HUD_TOAST_MAX_H = 148

# 🌌 Refined Deep Space Design Tokens
_BG_WINDOW = "#05070A"
_BG_GRADIENT = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #080B12, stop:1 #030407)"

_GLASS_BG = "rgba(16, 22, 38, 160)"
_GLASS_BG_HOVER = "rgba(22, 30, 48, 180)"
_GLASS_BG_STRONG = "rgba(12, 16, 28, 220)"

_GLASS_BORDER = "rgba(255, 255, 255, 15)"
_GLASS_BORDER_TOP = "rgba(255, 255, 255, 35)" # 조명 반사 효과 (Fake Glassmorphism)
_GLASS_BORDER_HI = "rgba(0, 240, 255, 60)"
_PANEL_OUTPUT_BG = "rgba(8, 12, 22, 220)"
_PANEL_INPUT_BG = "rgba(10, 16, 30, 240)"
_DIVIDER_COLOR = "rgba(77, 139, 255, 70)"

_ACCENT = "#3B82F6"          # Blue
_ACCENT_CYAN = "#06B6D4"     # Cyan
_ACCENT_PURPLE = "#8B5CF6"   # Purple
_TEXT = "#F3F4F6"
_TEXT_MUTED = "#9CA3AF"
_COLOR_TREND_UP = "#34D399"
_COLOR_TREND_DOWN = "#F87171"
_COLOR_METRIC_ACTIVE = _ACCENT_CYAN
_COLOR_METRIC_DONE = "#6EE7B7"
_COLOR_METRIC_WARN = "#F59E0B"

logger = logging.getLogger("HwidoHUD")

# 카톡(맑은 고딕) 대화 목록·본문에 맞춘 컴팩트 타이포 (pt)
_FONT_PT = {
    "base": 9,
    "status": 9,
    "header": 9,
    "chat": 10,
    "input": 11,
    "button": 10,
    "toast": 10,
    "queue": 9,
}
_resolved_font_family: Optional[str] = None
_installed_families_cache: Optional[set] = None


def _font_scale() -> float:
    try:
        return max(0.85, min(1.35, float(os.getenv("HWIDO_HUD_FONT_SCALE", "1.0") or 1.0)))
    except (TypeError, ValueError):
        return 1.0


def _pt(role: str) -> int:
    base = _FONT_PT.get(role, _FONT_PT["base"])
    return max(8, int(round(base * _font_scale())))


def _font_candidate_list() -> tuple:
    """Windows: 맑은 고딕 힌팅 우선. HWIDO_HUD_FONT 로 강제 지정 가능."""
    custom = (os.getenv("HWIDO_HUD_FONT", "") or "").strip()
    if custom:
        return (custom,)
    if os.name == "nt":
        return ("Malgun Gothic", "맑은 고딕", "Segoe UI")
    return (
        "Pretendard",
        "Pretendard Variable",
        "Pretendard Std",
        "Apple SD Gothic Neo",
        "Malgun Gothic",
        "맑은 고딕",
        "Segoe UI",
    )


def _hud_fast_font_probe() -> bool:
    """Windows 부팅 시 QFontDatabase().families() 전수 스캔 생략(수 초·qt 노이즈)."""
    if os.getenv("HWIDO_HUD_FAST_FONT", "1" if os.name == "nt" else "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return True
    return False


def _installed_font_families() -> set:
    """QApplication 생성 후에만 QFontDatabase 조회 (미생성 시 크래시·노이즈 방지)."""
    global _installed_families_cache
    if _installed_families_cache is not None:
        return _installed_families_cache
    if _hud_fast_font_probe():
        _installed_families_cache = set(_font_candidate_list()) | {
            "Malgun Gothic",
            "맑은 고딕",
            "Segoe UI",
        }
        return _installed_families_cache
    try:
        from PyQt5.QtWidgets import QApplication

        if QApplication.instance() is None:
            return set()
        _installed_families_cache = set(QFontDatabase().families())
    except Exception:
        _installed_families_cache = set()
    return _installed_families_cache


def _resolve_font_family() -> str:
    global _resolved_font_family
    if _resolved_font_family is not None:
        return _resolved_font_family
    if _hud_fast_font_probe():
        for name in _font_candidate_list():
            _resolved_font_family = name
            return name
        _resolved_font_family = "Malgun Gothic"
        return _resolved_font_family
    installed = _installed_font_families()
    for name in _font_candidate_list():
        if name in installed:
            _resolved_font_family = name
            return name
    _resolved_font_family = "Malgun Gothic"
    return _resolved_font_family


def get_quantum_hud_font_family() -> str:
    """외부 모듈·진단용 — 현재 HUD에 적용된 주 폰트 패밀리."""
    return _resolve_font_family()


def _ui_font(point_size: Optional[int] = None, weight: int = QFont.Normal) -> QFont:
    pt = point_size if point_size is not None else _pt("base")
    font = QFont(_resolve_font_family(), pt)
    font.setWeight(weight)
    font.setStyleStrategy(QFont.PreferAntialias | QFont.PreferQuality)
    font.setStyleHint(QFont.SansSerif)
    try:
        font.setHintingPreference(QFont.PreferFullHinting)
    except Exception:
        pass
    return font


_FONT_FAMILY_CSS: Optional[str] = None


def _get_global_font_family() -> str:
    global _FONT_FAMILY_CSS
    if _FONT_FAMILY_CSS is None:
        primary = _resolve_font_family()
        _FONT_FAMILY_CSS = (
            f'"{primary}", "Pretendard", "Apple SD Gothic Neo", '
            f'"Malgun Gothic", "맑은 고딕", "Segoe UI", sans-serif'
        )
    return _FONT_FAMILY_CSS


def _global_typography_qss() -> str:
    """색·레이아웃만 QSS — 글자 크기는 QFont(pt)로 통일 (px/pt 충돌 방지)."""
    fam = _get_global_font_family()
    return (
        f"QLabel, QLineEdit, QPushButton {{ font-family: {fam}; }}"
        f"QMainWindow, QWidget {{ font-family: {fam}; }}"
    )


class SectionHeader(QLabel):
    """출력/입력 영역 구분용 소형 헤더 (박스 상단 라벨)."""

    def __init__(self, title: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(title, parent)
        self.setFont(_ui_font(_pt("header"), QFont.Normal))
        self.setMinimumHeight(26)
        self.setStyleSheet(
            f"color: {_TEXT_MUTED}; padding: 6px 14px 4px 14px; "
            f"background: rgba(255,255,255,6); "
            f"border: none; border-bottom: 1px solid {_DIVIDER_COLOR};"
        )


class BorderedPanel(QFrame):
    """대화·입력 패널 — 테두리로 영역 구분 + 동적 3D 그림자 대응."""

    def __init__(
        self,
        object_name: str,
        *,
        bg: str = _PANEL_OUTPUT_BG,
        accent_border: str = _GLASS_BORDER,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self._base_bg = bg
        self._accent_border = accent_border
        self._tilt_shadow = QGraphicsDropShadowEffect(self)
        self._tilt_shadow.setBlurRadius(20)
        self._tilt_shadow.setOffset(0, 4)
        self._tilt_shadow.setColor(QColor(0, 120, 255, 80))
        self.setGraphicsEffect(self._tilt_shadow)
        self._last_tilt_style_key: Optional[tuple] = None
        self._apply_panel_style(bg, accent_border)

    def _apply_panel_style(self, bg: str, border: str) -> None:
        name = self.objectName()
        self.setStyleSheet(
            f"QFrame#{name} {{"
            f"background-color: {bg};"
            f"border: 1px solid {border};"
            f"border-radius: 12px;"
            f"}}"
        )


def _hud_3d_tilt_enabled() -> bool:
    try:
        from hwido_resource_governor import hud_3d_tilt_enabled as _gov_tilt

        return _gov_tilt()
    except Exception:
        return os.getenv("HWIDO_HUD_3D_TILT", "1").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )


def _install_quantum_typography(*roots: QWidget) -> str:
    """윈도우·자식 위젯에 동일 타이포그래피 적용 (QFont pt 기준)."""
    base = _ui_font(_pt("base"))
    family = _resolve_font_family()
    try:
        from PyQt5.QtWidgets import QApplication

        inst = QApplication.instance()
        if inst is not None:
            inst.setFont(base)
    except Exception:
        pass
    for w in roots:
        if w is not None:
            w.setFont(base)
    return family

def _glass_qss(
    *,
    radius: int = 14,
    bg: str = _GLASS_BG,
    border: str = _GLASS_BORDER,
    padding: str = "12px 16px",
) -> str:
    """고급 글래스모피즘 QSS 제너레이터"""
    return (
        f"background-color: {bg};"
        f"border: 1px solid {border};"
        f"border-top: 1px solid {_GLASS_BORDER_TOP};"
        f"border-radius: {radius}px;"
        f"padding: {padding};"
        f"color: {_TEXT};"
    )

class HUDSignals(QObject):
    chat_submitted = pyqtSignal(str)


class FloatingGlassOverlay(QFrame):
    """토스트·작업 큐 — DropShadow + 선택적 Blur(표시 시만)."""
    def __init__(self, parent: Optional[QWidget] = None, *, radius: int = 12) -> None:
        super().__init__(parent)
        self.setObjectName("FloatingGlass")
        self.setStyleSheet(
            f"QFrame#FloatingGlass {{ {_glass_qss(radius=radius, bg=_GLASS_BG_STRONG, border=_GLASS_BORDER_HI)} }}"
        )
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(30)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 150))
        self.setGraphicsEffect(shadow)

    def set_blur_active(self, active: bool) -> None:
        del active


class TaskQueueBar(FloatingGlassOverlay):
    """멀티스텝 작업 큐 — 대화 패널 상단 박스."""
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, radius=10)
        self.setMinimumHeight(36)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        self._label = QLabel(self)
        self._label.setTextFormat(Qt.RichText)
        self._label.setWordWrap(True)
        self._label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._label.setOpenExternalLinks(False)
        self._label.setFont(_ui_font(_pt("queue")))
        self._label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._label.setStyleSheet(
            f"color: {_TEXT_MUTED}; border: none; background: transparent;"
        )
        lay.addWidget(self._label, 1)
        self.hide()

    def render_queue(self, steps: list) -> None:
        if not steps:
            self._label.clear()
            self.set_blur_active(False)
            self.hide()
            return
        self.show()
        self.raise_()
        self.set_blur_active(True)
        parts = [f'<span style="color:{_ACCENT_CYAN}; font-weight:bold;">[QUEUE]</span>']
        for step in steps:
            if not isinstance(step, dict):
                continue
            label = (step.get("label") or step.get("id") or "작업").strip()
            status = (step.get("status") or "pending").strip()
            pct = float(step.get("progress_pct") or 0.0)
            if status == "done":
                parts.append(f'<span style="color:#10B981;">▸ {html.escape(label)}(완료)</span>')
            elif status == "in_progress":
                p = int(round(max(0.0, min(1.0, pct)) * 100))
                parts.append(f'<span style="color:#F59E0B;">▸ {html.escape(label)}(진행 {p}%)</span>')
            else:
                parts.append(f'<span style="color:#6B7280;">▸ {html.escape(label)}(대기)</span>')
        self._label.setText("  ".join(parts))


class ChatBubble(QWidget):
    """Generative UI를 위한 개별 채팅 말풍선 컨테이너"""
    def __init__(self, message: str, is_user: bool, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        
        self.bubble_label = QLabel(self)
        self.bubble_label.setWordWrap(True)
        self.bubble_label.setTextFormat(Qt.RichText)
        self.bubble_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.bubble_label.setFont(_ui_font(_pt("chat")))
        self.bubble_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        safe_msg = html.escape(message or "").replace("\n", "<br/>")

        if is_user:
            # User Bubble: 오른쪽 정렬, 약간 더 밝은 배경, 파란색 포인트
            layout.addStretch(1)
            layout.addWidget(self.bubble_label, 5)
            self.bubble_label.setStyleSheet(
                f"QLabel {{ background: rgba(30, 41, 59, 180); border: 1px solid rgba(59,130,246,50); "
                f"border-right: 2px solid {_ACCENT}; border-radius: 10px; padding: 8px 11px; color: {_TEXT}; }}"
            )
            self.bubble_label.setText(f'<span style="color:{_TEXT};">{safe_msg}</span>')
        else:
            # AI Bubble: 왼쪽 정렬, 어두운 글래스 배경, 보라/시안 포인트
            layout.addWidget(self.bubble_label, 5)
            layout.addStretch(1)
            self.bubble_label.setStyleSheet(
                f"QLabel {{ background: rgba(15, 23, 42, 160); border: 1px solid rgba(139,92,246,40); "
                f"border-left: 2px solid {_ACCENT_PURPLE}; border-radius: 10px; padding: 8px 11px; color: {_TEXT}; }}"
            )
            self.bubble_label.setText(f'<span style="color:rgba(255,255,255,0.95);">{safe_msg}</span>')


class ChatFeedView(QScrollArea):
    """대화 피드 — 최신 메시지가 아래에 쌓이고 자동으로 맨 아래로 스크롤."""
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setStyleSheet(
            f"QScrollArea {{ background: transparent; border: none; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0px; }}"
            f"QScrollBar::handle:vertical {{ background: rgba(255,255,255,30); border-radius: 3px; min-height: 30px; }}"
            f"QScrollBar::handle:vertical:hover {{ background: rgba(255,255,255,60); }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}"
            f"QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}"
        )

        self._auto_follow_bottom = True
        self._container = QWidget()
        self._container.setStyleSheet("background: transparent;")
        self._container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.MinimumExpanding)
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(14, 12, 14, 14)
        self._layout.setSpacing(10)
        self.setMinimumHeight(120)
        # 상단 여백 — 말풍선은 아래로 쌓임 (메신저 방식)
        self._layout.addStretch(1)
        self._bottom_anchor = QWidget(self._container)
        self._bottom_anchor.setFixedHeight(1)
        self._bottom_anchor.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._layout.addWidget(self._bottom_anchor)
        self.setWidget(self._container)
        self._bubbles: List[QWidget] = []
        self._scroll_pending = False

        bar = self.verticalScrollBar()
        if bar is not None:
            bar.rangeChanged.connect(self._on_scroll_range_changed)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._schedule_scroll_to_end()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._auto_follow_bottom and not getattr(self, "_scroll_pending", False):
            self._schedule_scroll_to_end()

    def _on_scroll_range_changed(self, _minimum: int, maximum: int) -> None:
        if not self._auto_follow_bottom or maximum <= 0:
            return
        bar = self.verticalScrollBar()
        if bar is not None:
            bar.setValue(maximum)

    def _insert_bubble(self, widget: QWidget) -> None:
        """stretch(0) 다음, bottom_anchor 직전에 삽입."""
        idx = max(1, self._layout.count() - 1)
        self._layout.insertWidget(idx, widget)
        self._bubbles.append(widget)

    def append_message(self, message: str, is_user: bool) -> None:
        self._auto_follow_bottom = True
        self.setUpdatesEnabled(False)
        try:
            bubble = ChatBubble(message, is_user, self._container)
            self._insert_bubble(bubble)
            self._trim_overflow()
        finally:
            self.setUpdatesEnabled(True)
        self._schedule_scroll_to_end()

    def append_widget(self, widget: QWidget) -> None:
        """Generative 컴포넌트 삽입점"""
        self._auto_follow_bottom = True
        self._insert_bubble(widget)
        self._trim_overflow()
        self._schedule_scroll_to_end()

    def _trim_overflow(self) -> None:
        while len(self._bubbles) > MAX_LOG_LINES:
            old = self._bubbles.pop(0)
            self._layout.removeWidget(old)
            old.deleteLater()

    def _schedule_scroll_to_end(self) -> None:
        if getattr(self, "_scroll_pending", False):
            return
        self._scroll_pending = True
        QTimer.singleShot(32, self._scroll_to_end)

    def _scroll_to_end(self) -> None:
        self._scroll_pending = False
        self._container.updateGeometry()
        self._container.adjustSize()
        bar = self.verticalScrollBar()
        if bar is None:
            return
        bar.setValue(bar.maximum())
        target = self._bubbles[-1] if self._bubbles else self._bottom_anchor
        try:
            self.ensureWidgetVisible(target, 0, 32)
        except Exception:
            pass


class ChatInputLineEdit(QLineEdit):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._composing = False
        self.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.setFrame(False)
        self.setFont(_ui_font(_pt("input")))

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:
        self._composing = bool(event.preeditString())
        super().inputMethodEvent(event)


class InputCapsule(QWidget):
    """입력 캡슐 — 포커스/추론 시 정적 QSS만 (애니메이션 없음, 입력 렉 방지)."""

    _BTN_STYLE_IDLE = (
        f"QPushButton {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, "
        f"stop:0 {_ACCENT_CYAN}, stop:1 {_ACCENT}); color: #FFFFFF; font-weight: bold; "
        f"border: none; border-radius: 18px; }}"
        f"QPushButton:hover {{ background: {_ACCENT_CYAN}; }}"
        f"QPushButton:disabled {{ background: rgba(255,255,255,20); color: #6B7280; }}"
    )
    _BTN_STYLE_THINK = (
        f"QPushButton {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, "
        f"stop:0 {_ACCENT_PURPLE}, stop:1 {_ACCENT_CYAN}); color: #FFFFFF; font-weight: bold; "
        f"border: none; border-radius: 18px; }}"
        f"QPushButton:disabled {{ background: rgba(255,255,255,20); color: #6B7280; }}"
    )

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("InputCapsule")
        self._focused = False
        self._thinking = False

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 6, 6)
        lay.setSpacing(10)

        self.input_field = ChatInputLineEdit(self)
        self.input_field.setPlaceholderText("명령을 입력하거나 질문하세요...")
        self.input_field.setFocusPolicy(Qt.StrongFocus)
        self.input_field.setEnabled(True)
        self.input_field.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: none; color: {_TEXT}; }}"
            f"QLineEdit:disabled {{ color: #6B7280; }}"
        )

        self.submit_btn = QPushButton("전송", self)
        self.submit_btn.setCursor(Qt.PointingHandCursor)
        self.submit_btn.setFixedSize(64, 30)
        self.submit_btn.setFont(_ui_font(_pt("button"), QFont.Normal))
        self.submit_btn.setStyleSheet(self._BTN_STYLE_IDLE)

        lay.addWidget(self.input_field, 1)
        lay.addWidget(self.submit_btn)
        self._apply_chrome()

    def set_focused(self, focused: bool) -> None:
        if focused == self._focused:
            return
        self._focused = focused
        self._apply_chrome()

    def set_thinking(self, thinking: bool) -> None:
        if thinking == self._thinking:
            return
        self._thinking = thinking
        self._apply_chrome()

    def _apply_chrome(self) -> None:
        if self._thinking:
            border = f"2px solid {_ACCENT_PURPLE}"
            bg = "rgba(18, 12, 40, 230)"
            self.submit_btn.setStyleSheet(self._BTN_STYLE_THINK)
        elif self._focused:
            border = f"2px solid {_ACCENT_CYAN}"
            bg = "rgba(14, 24, 44, 230)"
            self.submit_btn.setStyleSheet(self._BTN_STYLE_IDLE)
        else:
            border = f"1px solid {_DIVIDER_COLOR}"
            bg = "rgba(14, 20, 36, 220)"
            self.submit_btn.setStyleSheet(self._BTN_STYLE_IDLE)
        self.setStyleSheet(
            f"QWidget#InputCapsule {{ background-color: {bg}; border: {border}; border-radius: 14px; }}"
        )


def _hud_metric_colors(
    state: str,
    *,
    trend: str = "flat",
    is_strong: bool = False,
    is_weak: bool = False,
) -> tuple:
    """(value_color, border_css) — 상승·학습중 색 우선."""
    if trend == "up" or state == "up":
        return _COLOR_TREND_UP, f"1px solid {_COLOR_TREND_UP}"
    if trend == "down" or state == "down":
        return _COLOR_TREND_DOWN, "1px solid rgba(248, 113, 113, 90)"
    if state == "active":
        return _COLOR_METRIC_ACTIVE, f"1px solid {_COLOR_METRIC_ACTIVE}"
    if state == "done":
        return _COLOR_METRIC_DONE, f"1px solid rgba(110, 231, 183, 70)"
    if state == "warn":
        return _COLOR_METRIC_WARN, "1px solid rgba(245, 158, 11, 90)"
    if is_strong and not is_weak:
        return _ACCENT_CYAN, f"1px solid {_ACCENT_CYAN}"
    if is_weak and not is_strong:
        return _COLOR_METRIC_WARN, "1px solid rgba(245, 158, 11, 90)"
    return _TEXT, f"1px solid {_DIVIDER_COLOR}"


class _MetricCellStrip(QWidget):
    """상태창 공통 — 라벨·수치·색 상태."""

    def __init__(
        self,
        object_name: str,
        fixed_height: int,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(fixed_height)
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(10, 0, 10, 4)
        self._lay.setSpacing(5)
        self._cells: dict = {}
        self.hide()

    def _add_cell(self, cell_id: str, abbr: str) -> tuple:
        cell = QWidget(self)
        cell.setObjectName("MetricCell")
        cell.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        cell_lay = QVBoxLayout(cell)
        cell_lay.setContentsMargins(4, 2, 4, 2)
        cell_lay.setSpacing(0)
        title = QLabel(abbr, cell)
        title.setAlignment(Qt.AlignCenter)
        title.setFont(_ui_font(max(8, _pt("status") - 1), QFont.Normal))
        title.setStyleSheet(
            f"color: {_TEXT_MUTED}; background: transparent; border: none;"
        )
        value = QLabel("—", cell)
        value.setAlignment(Qt.AlignCenter)
        value.setFont(_ui_font(_pt("status"), QFont.DemiBold))
        value.setStyleSheet(f"color: {_TEXT}; background: transparent; border: none;")
        cell_lay.addWidget(title)
        cell_lay.addWidget(value)
        self._lay.addWidget(cell, 1)
        self._cells[cell_id] = (title, value, cell)
        return title, value, cell

    def _paint_cell(
        self,
        cell_id: str,
        value_text: str,
        tooltip: str,
        *,
        trend: str = "flat",
        metric_state: str = "idle",
        is_strong: bool = False,
        is_weak: bool = False,
    ) -> None:
        if cell_id not in self._cells:
            return
        _title, value_lbl, cell = self._cells[cell_id]
        prefix = ""
        if trend == "up" or metric_state == "up":
            prefix = "▲ "
        elif trend == "down" or metric_state == "down":
            prefix = "▼ "
        elif metric_state == "active":
            prefix = "◆ "
        value_lbl.setText(f"{prefix}{value_text}")
        value_lbl.setToolTip(tooltip or "")
        accent, border = _hud_metric_colors(
            metric_state,
            trend=trend,
            is_strong=is_strong,
            is_weak=is_weak,
        )
        value_lbl.setStyleSheet(
            f"color: {accent}; background: transparent; border: none;"
        )
        bg = "rgba(10, 14, 26, 210)"
        if trend == "up" or metric_state == "up":
            bg = "rgba(8, 28, 22, 220)"
        elif metric_state == "active":
            bg = "rgba(8, 20, 36, 220)"
        cell.setStyleSheet(
            f"QWidget#MetricCell {{ background: {bg}; border: {border}; "
            f"border-radius: 8px; }}"
        )


class SixQuotientStrip(_MetricCellStrip):
    """6대 지수(IQ~FQ) — OS 상태 패널 하단에 지표별 수치 분리 표시."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("SixQuotientStrip", _HUD_QUOTIENT_STRIP_H, parent)
        self._kor: dict = {}
        try:
            from hwido_six_quotients import QUOTIENT_HUD_ORDER

            order = QUOTIENT_HUD_ORDER
        except Exception:
            order = (
                ("iq", "IQ", "인지"),
                ("eq", "EQ", "감정"),
                ("aq", "AQ", "역경"),
                ("cq", "CQ", "문화"),
                ("mq", "MQ", "메타인지"),
                ("fq", "FQ", "금융"),
            )
        for key, abbr, kor in order:
            self._add_cell(key, abbr)
            self._kor[key] = kor

    def set_quotients(
        self,
        quotients: Optional[dict],
        trends: Optional[dict] = None,
    ) -> None:
        if not quotients:
            self.hide()
            return

        try:
            from hwido_six_quotients import (
                format_quotient_hud_value,
                quotient_hud_cell_tooltip,
            )
        except Exception:
            format_quotient_hud_value = lambda s: f"{float(s):.0f}"  # type: ignore
            quotient_hud_cell_tooltip = lambda k, kor, s: f"{kor} {s:.1f}"  # type: ignore

        scores: dict = {}
        for key in self._cells:
            try:
                scores[key] = float(quotients.get(key, 0) or 0)
            except (TypeError, ValueError):
                scores[key] = 0.0

        if not scores:
            self.hide()
            return

        weak_key = min(scores, key=scores.get)
        strong_key = max(scores, key=scores.get)
        trend_map = trends or {}

        for key in self._cells:
            raw = scores.get(key, 0.0)
            kor = self._kor.get(key, key.upper())
            trend = trend_map.get(key, "flat")
            tip = quotient_hud_cell_tooltip(key, kor, raw)
            if trend == "up":
                tip += " · ▲ 쌓이는 중"
            elif trend == "down":
                tip += " · ▼ 하락"
            self._paint_cell(
                key,
                format_quotient_hud_value(raw),
                tip,
                trend=trend,
                is_strong=(key == strong_key and key != weak_key),
                is_weak=(key == weak_key and key != strong_key),
            )

        self.show()


class LearningPipelineStrip(_MetricCellStrip):
    """학습 지표 1행 — 동적 셀."""

    def __init__(
        self,
        row_id: int,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(f"LearningStrip{row_id}", _HUD_LEARNING_STRIP_H, parent)
        self._row_id = row_id

    def set_metrics(self, metrics: Optional[list]) -> None:
        row_metrics = [
            m for m in (metrics or []) if int(m.get("row", 0)) == self._row_id
        ]
        if not row_metrics:
            self.hide()
            return
        seen = set()
        for m in row_metrics:
            mid = str(m.get("id", ""))
            if not mid:
                continue
            label = str(m.get("label", mid.upper()))[:6]
            if mid not in self._cells:
                self._add_cell(mid, label)
            seen.add(mid)
            self._paint_cell(
                mid,
                str(m.get("value", "—")),
                str(m.get("tooltip", "")),
                metric_state=str(m.get("state", "idle")),
            )
        for mid in self._cells:
            if mid not in seen:
                self._paint_cell(mid, "—", "", metric_state="idle")
        self.show()


class LearningMetricsPanel(QWidget):
    """학습 수치 2행 — 작업큐·PDF·임베딩·자율·번역·VDB / 언어·JSON·추론·엣지."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("LearningMetricsPanel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.strip_row0 = LearningPipelineStrip(0, self)
        self.strip_row1 = LearningPipelineStrip(1, self)
        lay.addWidget(self.strip_row0)
        lay.addWidget(self.strip_row1)
        self.hide()

    def set_metrics(self, metrics: Optional[list]) -> None:
        if not metrics:
            self.hide()
            return
        self.show()
        self.strip_row0.set_metrics(metrics)
        self.strip_row1.set_metrics(metrics)


class StatusAmbientBar(QWidget):
    """상단 상태 헤더 — 정적 스타일만."""
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(_HUD_STATUS_MIN_H)
        self.setMaximumHeight(_HUD_STATUS_MAX_H)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._thinking = False

        self._label = QLabel(self)
        self._label.setTextFormat(Qt.RichText)
        self._label.setWordWrap(True)
        self._label.setFont(_ui_font(_pt("status"), QFont.Normal))
        self._label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._label.setStyleSheet(
            f"color: {_TEXT}; background: transparent; border: none; "
            f"padding: 2px 0;"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.addWidget(self._label)
        self._apply_chrome()

    def set_text(self, text: str, tooltip: str = "") -> None:
        esc = html.escape(text or "")
        esc = esc.replace(
            "·",
            '<span style="color:rgba(255,255,255,0.25);"> · </span>',
        )
        esc = esc.replace(
            "◉ 추론 중",
            f'<span style="color:{_ACCENT_PURPLE}; font-weight:bold;">◉ 추론 중</span>',
        )
        esc = esc.replace(
            "◎ 대기",
            f'<span style="color:{_ACCENT_CYAN};">◎ 대기</span>',
        )
        self._label.setText(esc)
        self._label.setToolTip(tooltip or text)
        self._reflow_height()

    def _reflow_height(self) -> None:
        w = max(self._label.width(), self.width() - 24, 200)
        if w > 0:
            h = self._label.heightForWidth(w)
            total = max(_HUD_STATUS_MIN_H, min(_HUD_STATUS_MAX_H, h + 20))
            self.setMinimumHeight(total)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow_height()

    def set_thinking(self, thinking: bool) -> None:
        if thinking == self._thinking:
            return
        self._thinking = thinking
        self._apply_chrome()

    def _apply_chrome(self) -> None:
        accent = _ACCENT_PURPLE if self._thinking else "transparent"
        self.setStyleSheet(
            f"QWidget {{ background: transparent; border: none; "
            f"border-left: 3px solid {accent}; }}"
        )


class HwidoHUD(QMainWindow):
    """
    HUD 메인 윈도우.
    hwido_main.py 와의 통신 규약(Signal, Method Name) 100% 호환 유지.
    """
    chat_append_requested = pyqtSignal(str, bool)
    task_queue_update_requested = pyqtSignal(list)
    task_toast_requested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        # Signals binding for Zero-Lag operations
        self.chat_append_requested.connect(self._do_append_chat, Qt.QueuedConnection)
        self.task_queue_update_requested.connect(self._do_update_task_queue, Qt.QueuedConnection)
        self.task_toast_requested.connect(self._do_show_task_toast, Qt.QueuedConnection)

        self.signals = HUDSignals()
        try:
            from hwido_version_registry import short_runtime_version

            window_title = short_runtime_version() + " — Quantum HUD EX"
        except Exception:
            window_title = "HWIDO v25.1 — Quantum HUD EX (3D Tilt)"
        self.setWindowTitle(window_title)
        self.setGeometry(100, 100, 1120, 820)
        self.setMinimumSize(880, 640)

        # Deep Space Background Gradient directly on main window
        self.setStyleSheet(
            f"QMainWindow {{ background: {_BG_GRADIENT}; color: {_TEXT}; }}"
            + _global_typography_qss()
        )

        central = QWidget()
        central.setStyleSheet("background: transparent;")
        self.setCentralWidget(central)

        # ── 외곽 프레임 (전체 UI 골격) ──
        self.root_frame = BorderedPanel(
            "HudRootFrame",
            bg="rgba(6, 10, 18, 200)",
            accent_border=_GLASS_BORDER_HI,
            parent=central,
        )
        layout = QVBoxLayout(central)
        layout.setContentsMargins(_HUD_OUTER_MARGIN, _HUD_OUTER_MARGIN, _HUD_OUTER_MARGIN, _HUD_OUTER_MARGIN)
        layout.setSpacing(0)
        layout.addWidget(self.root_frame, 1)

        root_layout = QVBoxLayout(self.root_frame)
        root_layout.setContentsMargins(12, 12, 12, 12)
        root_layout.setSpacing(_HUD_SECTION_GAP)

        # 1. 상태 박스
        self.status_panel = BorderedPanel(
            "StatusPanel",
            bg="rgba(10, 14, 26, 230)",
            accent_border=_DIVIDER_COLOR,
            parent=self.root_frame,
        )
        status_panel_layout = QVBoxLayout(self.status_panel)
        status_panel_layout.setContentsMargins(0, 0, 0, 0)
        status_panel_layout.setSpacing(0)
        status_panel_layout.addWidget(
            SectionHeader("시스템 · 상태 · 학습", self.status_panel)
        )
        self.status_bar = StatusAmbientBar(self.status_panel)
        self.status_label = self.status_bar._label
        status_panel_layout.addWidget(self.status_bar)
        self.quotient_strip = SixQuotientStrip(self.status_panel)
        status_panel_layout.addWidget(self.quotient_strip)
        self.learning_panel = LearningMetricsPanel(self.status_panel)
        status_panel_layout.addWidget(self.learning_panel)
        root_layout.addWidget(self.status_panel)

        # 2. 본문 박스 (대화 + 입력)
        self.body_frame = BorderedPanel(
            "BodyFrame",
            bg="rgba(8, 12, 22, 210)",
            accent_border=_DIVIDER_COLOR,
            parent=self.root_frame,
        )
        body_layout = QVBoxLayout(self.body_frame)
        body_layout.setContentsMargins(10, 10, 10, 10)
        body_layout.setSpacing(_HUD_SECTION_GAP)

        self.chat_panel = BorderedPanel(
            "ChatOutputPanel",
            bg=_PANEL_OUTPUT_BG,
            accent_border=_DIVIDER_COLOR,
            parent=self.body_frame,
        )
        chat_panel_layout = QVBoxLayout(self.chat_panel)
        chat_panel_layout.setContentsMargins(0, 0, 0, 6)
        chat_panel_layout.setSpacing(0)
        chat_panel_layout.addWidget(SectionHeader("출력 · 대화", self.chat_panel))
        self.chat_feed = ChatFeedView(self.chat_panel)
        self.chat_area = self.chat_feed
        chat_panel_layout.addWidget(self.chat_feed, 1)
        body_layout.addWidget(self.chat_panel, _HUD_CHAT_STRETCH)

        self._io_divider = QFrame(self.body_frame)
        self._io_divider.setFixedHeight(3)
        self._io_divider.setStyleSheet(
            f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0, "
            f"stop:0 transparent, stop:0.2 {_ACCENT}, stop:0.5 {_ACCENT_CYAN}, "
            f"stop:0.8 {_ACCENT}, stop:1 transparent);"
            f"border-radius: 2px;"
        )
        body_layout.addWidget(self._io_divider)

        self.input_panel = BorderedPanel(
            "ChatInputPanel",
            bg=_PANEL_INPUT_BG,
            accent_border=_ACCENT_CYAN,
            parent=self.body_frame,
        )
        self.input_panel.setMinimumHeight(_HUD_INPUT_MIN_H)
        input_panel_layout = QVBoxLayout(self.input_panel)
        input_panel_layout.setContentsMargins(0, 0, 0, 8)
        input_panel_layout.setSpacing(6)
        input_panel_layout.addWidget(SectionHeader("입력 · 명령", self.input_panel))

        self.input_capsule = InputCapsule(self.input_panel)
        self.input_capsule.setMinimumHeight(44)
        self.input_field = self.input_capsule.input_field
        self.input_field.returnPressed.connect(self._on_submit)
        self.input_capsule.submit_btn.clicked.connect(self._on_submit)
        input_panel_layout.addWidget(self.input_capsule)
        body_layout.addWidget(self.input_panel, _HUD_INPUT_STRETCH)

        root_layout.addWidget(self.body_frame, 1)

        # 토스트 (대화 위 플로팅 — 높이 동적)
        self._toast = FloatingGlassOverlay(central, radius=12)
        self._toast_label = QLabel(self._toast)
        self._toast_label.setWordWrap(True)
        self._toast_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._toast_label.setFont(_ui_font(_pt("toast")))
        self._toast_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._toast_label.setStyleSheet(
            f"color: {_TEXT}; background: transparent; border: none; "
            f"padding: 10px 14px; line-height: 1.35;"
        )
        toast_layout = QVBoxLayout(self._toast)
        toast_layout.setContentsMargins(4, 4, 4, 4)
        toast_layout.addWidget(self._toast_label)
        self._toast.hide()
        
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._hide_toast)

        self._ui_queue: queue.Queue = queue.Queue()
        self._typing_until = 0.0
        self._ui_poll = QTimer(self)
        self._ui_poll.timeout.connect(self._drain_ui_queue)
        try:
            from hwido_resource_governor import hud_ui_poll_ms

            poll_ms = hud_ui_poll_ms()
        except Exception:
            poll_ms = 150
        self._ui_poll.start(poll_ms)

        self._status_timer: Optional[QTimer] = None
        self._status_normal_ms = 3000
        self._status_slow_ms = 2000
        self._fep_warn_since = 0.0
        self._fep_diag_tooltip = ""
        self._is_thinking = False

        # 🎮 3D Tilt Effect Engine (v25.1)
        # 마우스 위치 추적 (주기적 업데이트용 캐시)
        self._mouse_pos = QPoint(540, 380)  # 초기: 윈도우 중앙 근처
        self._tilt_angle_x = 0.0  # X축 회전 각도 (-5.0 ~ 5.0)
        self._tilt_angle_y = 0.0  # Y축 회전 각도 (-5.0 ~ 5.0)
        self._tilt_target_x = 0.0  # 목표 각도 (부드러운 감속)
        self._tilt_target_y = 0.0
        self._tilt_smoothing = 0.15  # 감속계수 (낮을수록 부드러움)
        self._enable_tilt = _hud_3d_tilt_enabled()
        self._tilt_paused = False

        self._tilt_update_timer = QTimer(self)
        self._tilt_update_timer.timeout.connect(self._update_3d_tilt_effect)
        if self._enable_tilt:
            try:
                from hwido_resource_governor import hud_tilt_interval_ms

                tilt_ms = hud_tilt_interval_ms()
            except Exception:
                tilt_ms = 33
            self._tilt_update_timer.start(tilt_ms)

        self.status_bar.set_text("시스템 초기화 중...")

        family = _install_quantum_typography(
            central,
            self.root_frame,
            self.body_frame,
            self.status_panel,
            self.status_bar,
            self.chat_panel,
            self.input_panel,
            self.input_capsule,
        )
        logger.info(
            "[HUD] typography: %s · scale=%.2f · chat=%dpt input=%dpt status=%dpt",
            family,
            _font_scale(),
            _pt("chat"),
            _pt("input"),
            _pt("status"),
        )
        if self._enable_tilt:
            logger.info("[HUD] 3D Tilt: ON (33ms tick, 입력 포커스 시 일시정지)")
        else:
            logger.info("[HUD] 3D Tilt: OFF (HWIDO_HUD_3D_TILT=0)")
        self._sync_floating_geometry()

    def _toast_content_height(self, toast_w: int) -> int:
        text = self._toast_label.text() or ""
        if not text.strip():
            return _HUD_TOAST_MIN_H
        fm = self._toast_label.fontMetrics()
        pad = 28
        inner_w = max(120, toast_w - pad)
        rect = fm.boundingRect(0, 0, inner_w, _HUD_TOAST_MAX_H, Qt.TextWordWrap, text)
        return max(_HUD_TOAST_MIN_H, min(_HUD_TOAST_MAX_H, rect.height() + pad))

    def _sync_floating_geometry(self) -> None:
        """토스트 플로팅 — 본문 박스 안쪽, 텍스트 높이에 맞춤."""
        w = max(self.width(), 400)
        toast_w = min(640, w - 2 * (_HUD_OUTER_MARGIN + 24))
        top_y = self.status_panel.height() + _HUD_OUTER_MARGIN + 24 if hasattr(self, "status_panel") else 72
        th = self._toast_content_height(toast_w)
        self._toast.setGeometry((w - toast_w) // 2, top_y, toast_w, th)

    def bind_status_timer(self, timer: QTimer, slow_interval_ms: int = 2000) -> None:
        self._status_timer = timer
        self._status_normal_ms = max(500, int(timer.interval()))
        self._status_slow_ms = max(self._status_normal_ms, int(slow_interval_ms))
        self.input_field.installEventFilter(self)
        self.chat_feed.installEventFilter(self)
        try:
            self.input_field.textChanged.connect(self._on_input_text_changed)
        except Exception:
            pass

    def _on_input_text_changed(self, _text: str = "") -> None:
        """타이핑 중 3D 틸트·상태 폴링만 억제 (ui_poll은 유지 — 입력 재활성화 큐 처리)."""
        self._typing_until = time.time() + 0.85
        if not self._tilt_paused:
            self._tilt_paused = True
            self._pause_heavy_timers()

    def is_typing_or_focused(self) -> bool:
        if self.input_field.hasFocus():
            return True
        return time.time() < getattr(self, "_typing_until", 0.0)

    def eventFilter(self, obj: Any, event: Any) -> bool:
        """v39 — 입력·채팅 포커스 시 폴링·틸트 정지."""
        et = event.type()
        if obj is self.input_field:
            if et == QEvent.FocusIn:
                self.input_capsule.set_focused(True)
                self._tilt_paused = True
                self._pause_heavy_timers()
            elif et == QEvent.FocusOut:
                self.input_capsule.set_focused(False)
                if time.time() >= self._typing_until:
                    self._tilt_paused = False
                    self._resume_heavy_timers()
            elif et in (QEvent.KeyPress, QEvent.KeyRelease):
                self._on_input_text_changed()
        elif obj is self.chat_feed and et in (
            QEvent.MouseButtonPress,
            QEvent.MouseButtonRelease,
        ):
            self._typing_until = time.time() + 0.5
            self._pause_heavy_timers()
            QTimer.singleShot(600, self._resume_heavy_timers_if_idle)
        return super().eventFilter(obj, event)

    def _resume_heavy_timers_if_idle(self) -> None:
        if self.input_field.hasFocus() or time.time() < self._typing_until:
            return
        self._tilt_paused = False
        self._resume_heavy_timers()

    def _pause_heavy_timers(self) -> None:
        """상태·3D 틸트만 정지. _ui_poll은 입력 재활성·채팅 갱신용으로 계속 동작."""
        if self._status_timer is not None and self._status_timer.isActive():
            self._status_timer.stop()
        if self._enable_tilt and self._tilt_update_timer.isActive():
            self._tilt_update_timer.stop()
        logger.debug("[HUD] 입력 포커스 — heavy 타이머 정지")

    def _resume_heavy_timers(self) -> None:
        if self._status_timer is not None:
            slow_ms = int(os.getenv("HWIDO_HUD_STATUS_SLOW_MS", "2500") or 2500)
            self._status_timer.start(slow_ms)
        if (
            self._enable_tilt
            and not self._tilt_paused
            and not self._tilt_update_timer.isActive()
        ):
            try:
                from hwido_resource_governor import hud_tilt_interval_ms

                self._tilt_update_timer.start(hud_tilt_interval_ms())
            except Exception:
                self._tilt_update_timer.start(50)
        logger.debug("[HUD] 입력 종료 — heavy 타이머 재개")

    def _ensure_ui_poll_running(self) -> None:
        if not self._ui_poll.isActive():
            try:
                from hwido_resource_governor import hud_ui_poll_ms

                self._ui_poll.start(hud_ui_poll_ms())
            except Exception:
                self._ui_poll.start(150)

    def ui_call(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        try:
            self._ui_queue.put_nowait((fn, args, kwargs))
        except Exception:
            pass

    def _drain_ui_queue(self) -> None:
        for _ in range(32):
            try:
                fn, args, kwargs = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn(*args, **kwargs)
            except Exception as e:
                logger.warning("[HUD] ui_call failed: %s", e)

    def _set_thinking_ambient(self, is_thinking: bool) -> None:
        if is_thinking == self._is_thinking:
            return
        self._is_thinking = is_thinking
        self.status_bar.set_thinking(is_thinking)
        self.input_capsule.set_thinking(is_thinking)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_floating_geometry()
        if self._toast.isVisible():
            self._toast.raise_()

    def mouseMoveEvent(self, event) -> None:
        """마우스 위치 추적 (3D Tilt 계산용 캐시만 업데이트, 계산은 타이머에서 수행)."""
        if self._enable_tilt:
            # 글로벌 좌표를 로컬 좌표로 변환
            local_pos = self.mapFromGlobal(event.globalPos())
            self._mouse_pos = local_pos
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        """마우스가 윈도우를 나갔을 때 각도를 부드럽게 초기화."""
        if self._enable_tilt:
            self._tilt_target_x = 0.0
            self._tilt_target_y = 0.0
        super().leaveEvent(event)

    def _update_3d_tilt_effect(self) -> None:
        """마우스 추적 3D 틸트 — 입력 포커스·비활성 시 스킵, 그림자/QSS 재생성 최소화."""
        if not self._enable_tilt or self._tilt_paused or self.input_field.hasFocus():
            return

        w, h = self.width(), self.height()
        if w < 100 or h < 100:  # 윈도우가 너무 작으면 무시
            return

        # 마우스가 윈도우 중앙에서 벗어난 거리 (정규화: -1.0 ~ 1.0)
        center_x, center_y = w / 2, h / 2
        dx = (self._mouse_pos.x() - center_x) / (w / 2)
        dy = (self._mouse_pos.y() - center_y) / (h / 2)

        # 최대 ±5도 제한
        self._tilt_target_x = max(-5.0, min(5.0, dy * 5.0))  # Y 마우스 → X축 회전
        self._tilt_target_y = max(-5.0, min(5.0, -dx * 5.0))  # X 마우스 → Y축 회전

        # 부드러운 감속 (ease-out)
        self._tilt_angle_x += (self._tilt_target_x - self._tilt_angle_x) * self._tilt_smoothing
        self._tilt_angle_y += (self._tilt_target_y - self._tilt_angle_y) * self._tilt_smoothing

        # 그림자 오프셋 업데이트 (마우스 방향 반대로)
        shadow_offset_x = int(self._tilt_angle_y * 2)  # -10 ~ 10px
        shadow_offset_y = int(self._tilt_angle_x * 2)

        # 패널에 그림자 적용 (채팅 & 입력 영역)
        self._apply_tilt_shadow(self.chat_panel, shadow_offset_x, shadow_offset_y)
        self._apply_tilt_shadow(self.input_panel, shadow_offset_x, shadow_offset_y)

        # 색상 밝기 미묘하게 조정 (조명 효과)
        self._apply_tilt_lighting(self.chat_panel, self._tilt_angle_x, self._tilt_angle_y)
        self._apply_tilt_lighting(self.input_panel, self._tilt_angle_x, self._tilt_angle_y)

    def _apply_tilt_shadow(self, panel: BorderedPanel, offset_x: int, offset_y: int) -> None:
        shadow = getattr(panel, "_tilt_shadow", None)
        if isinstance(shadow, QGraphicsDropShadowEffect):
            cur = shadow.offset()
            if int(cur.x()) == offset_x and int(cur.y()) == offset_y:
                return
            shadow.setOffset(offset_x, offset_y)

    def _apply_tilt_lighting(self, panel: BorderedPanel, angle_x: float, angle_y: float) -> None:
        tilt_magnitude = (abs(angle_x) + abs(angle_y)) / 10.0
        brightness_delta = int(tilt_magnitude * 8)
        border_alpha = 60 + int(tilt_magnitude * 20)
        style_key = (brightness_delta, border_alpha)
        if getattr(panel, "_last_tilt_style_key", None) == style_key:
            return
        panel._last_tilt_style_key = style_key

        if panel.objectName() == "ChatOutputPanel":
            adjusted_bg = f"rgba(8, 12, 22, {220 + brightness_delta})"
        else:
            adjusted_bg = f"rgba(10, 16, 30, {240 + brightness_delta})"
        border = f"rgba(100, 200, 255, {border_alpha})"
        if isinstance(panel, BorderedPanel):
            panel._apply_panel_style(adjusted_bg, border)

    def _on_submit(self) -> None:
        text = self.input_field.text().strip()
        if not text:
            return
        self.input_field.setEnabled(False)
        self.input_capsule.submit_btn.setEnabled(False)
        self.signals.chat_submitted.emit(text)
        self.input_field.clear()

    def set_input_enabled(self, enabled: bool) -> None:
        def _apply() -> None:
            self.input_field.setEnabled(enabled)
            self.input_capsule.submit_btn.setEnabled(enabled)
            if enabled:
                self.input_field.setReadOnly(False)
                self._ensure_ui_poll_running()
                if not self.input_field.hasFocus():
                    self.input_field.setFocus(Qt.OtherFocusReason)

        try:
            from PyQt5.QtCore import QThread
            from PyQt5.QtWidgets import QApplication

            app = QApplication.instance()
            if app is not None and QThread.currentThread() is app.thread():
                _apply()
            else:
                self.ui_call(_apply)
        except Exception:
            self.ui_call(_apply)

    def _do_append_chat(self, message: str, is_user: bool) -> None:
        self.chat_feed.append_message(message, is_user)
        self.chat_feed._auto_follow_bottom = True

    def _do_update_task_queue(self, steps: list) -> None:
        """작업 큐는 채팅 [QUEUE] 대신 상태창 학습 패널에만 표시."""
        del steps

    def set_learning_metrics(self, metrics: Optional[list]) -> None:
        def _apply() -> None:
            self.learning_panel.set_metrics(metrics)

        self.ui_call(_apply)

    def _hide_toast(self) -> None:
        self._toast.set_blur_active(False)
        self._toast.hide()

    def _do_show_task_toast(self, message: str) -> None:
        if not (message or "").strip():
            return
        self._toast_label.setText(message.strip())
        self._sync_floating_geometry()
        self._toast.set_blur_active(True)
        self._toast.show()
        self._toast.raise_()
        self._toast_timer.start(4000)

    # ==============================================================
    # hwido_main.py Public API 호환 레이어 (변경 금지 구역)
    # ==============================================================
    
    def append_chat(self, message: str, is_user: bool = False):
        self.chat_append_requested.emit(message, is_user)

    def append_learning_log(self, message: str):
        # Policy: 학습 로그는 UI에 띄우지 않음 (터미널/파일 로그용)
        del message

    def update_task_queue_bar(self, steps: list) -> None:
        """호환 API — 큐는 상태창으로만 (채팅 중복 제거)."""
        self.task_queue_update_requested.emit(list(steps or []))

    def show_task_toast(self, message: str) -> None:
        self.task_toast_requested.emit(message)

    def update_system_info(self, status: dict, is_thinking: bool = False, active_domains: list = None):
        cpu = status.get("system", {}).get("cpu_percent", 0)
        ram = status.get("system", {}).get("memory_percent", 0)
        vdb = status.get("vector_db_count", 0)
        engine = status.get("system", {}).get("active_engine", "UNKNOWN")
        cloud_n = int(status.get("system", {}).get("cloud_provider_count", 0) or 0)
        cloud_list = status.get("system", {}).get("cloud_providers") or []
        restore_left = status.get("system", {}).get("engine_restore_sec_left")
        
        if restore_left is not None and "(복원" in str(engine):
            engine = f"{engine} (잔여 {int(restore_left)}초)"

        state = "◉ 추론 중" if is_thinking else "◎ 대기"

        fep = status.get("fep") or {}
        phi = float(fep.get("phi") or 0.0)
        surprise = float(fep.get("surprise") or 0.0)
        fail_pct = float(fep.get("fail_pct") or 0.0)
        
        fep_suffix = ""
        bad = (phi > 0.0 and phi < 0.4) or surprise > 1.5
        now = time.time()
        
        if bad:
            if self._fep_warn_since <= 0:
                self._fep_warn_since = now
            elif now - self._fep_warn_since >= 30.0:
                fep_suffix = " · ⚠ 예측불일치"
                self._fep_diag_tooltip = (
                    f"φ={phi:.2f} surprise={surprise:.2f} — "
                    f"최근 입력 예측 실패 추정 {fail_pct:.0f}%"
                )
        else:
            self._fep_warn_since = 0.0
            self._fep_diag_tooltip = ""

        line = (
            f"{state} · CPU {cpu:.0f}% · RAM {ram:.0f}% · VDB {vdb:,} · "
            f"{engine}{fep_suffix}"
        )
        if cloud_n >= 4:
            line += f" · 클라우드×{cloud_n}"
        if phi > 0 or surprise > 0:
            line += f" · φ {phi:.2f} · s {surprise:.2f}"

        try:
            from hwido_local_embeddings import get_status as _embed_status
            be = (_embed_status() or {}).get("backend", "")
            if be == "hashing":
                line += " · ⚠ 임베딩폴백"
            elif be == "sentence-transformers":
                line += " · ST"
            elif be == "onnxruntime":
                line += " · ONNX"
        except Exception:
            pass

        try:
            if (os.getenv("HWIDO_REASONING_CORE", "1") or "1").strip().lower() in ("1", "true", "yes", "on"):
                line += " · 자체추론"
        except Exception:
            pass

        neural = (status.get("neural") or "").strip()
        if neural:
            line += f" · {neural}"

        quotients = status.get("quotients") or {}
        quotient_trends = status.get("quotient_trends") or {}
        learning_metrics = status.get("learning_metrics") or []

        def _apply():
            tip_parts = []
            if self._fep_diag_tooltip:
                tip_parts.append(self._fep_diag_tooltip)
            elif phi or surprise:
                tip_parts.append(
                    f"의식통합 φ={phi:.2f} · surprise={surprise:.2f}"
                )
            if cloud_list:
                tip_parts.append("클라우드: " + ", ".join(cloud_list))
            if quotients:
                try:
                    from hwido_six_quotients import QUOTIENT_HUD_ORDER, quotient_hud_cell_tooltip

                    q_lines = []
                    for key, abbr, kor in QUOTIENT_HUD_ORDER:
                        try:
                            raw = float(quotients.get(key, 0) or 0)
                        except (TypeError, ValueError):
                            raw = 0.0
                        extra = ""
                        tr = quotient_trends.get(key, "")
                        if tr == "up":
                            extra = " ▲"
                        elif tr == "down":
                            extra = " ▼"
                        q_lines.append(
                            f"{abbr} {quotient_hud_cell_tooltip(key, kor, raw)}{extra}"
                        )
                    tip_parts.append("6대 지수 (▲=쌓이는 중)\n" + "\n".join(q_lines))
                except Exception:
                    pass
            if learning_metrics:
                tip_parts.append(
                    "학습 파이프라인\n"
                    + "\n".join(
                        f"{m.get('label')}: {m.get('value')} — {m.get('tooltip', '')[:80]}"
                        for m in learning_metrics
                    )
                )
            self.status_bar.set_text(line, " · ".join(tip_parts))
            self.quotient_strip.set_quotients(
                quotients if quotients else None,
                quotient_trends if quotients else None,
            )
            self.learning_panel.set_metrics(
                learning_metrics if learning_metrics else None
            )
            self._set_thinking_ambient(is_thinking)

        self.ui_call(_apply)
    # ==============================================================
    # 3D Tilt Effect Control (v25.1) — 선택사항
    # ==============================================================

    def set_tilt_enabled(self, enabled: bool) -> None:
        """3D Tilt 효과 활성화/비활성화."""
        self._enable_tilt = bool(enabled)
        if not self._enable_tilt:
            self._tilt_angle_x = 0.0
            self._tilt_angle_y = 0.0
            self._tilt_target_x = 0.0
            self._tilt_target_y = 0.0
            self._tilt_update_timer.stop()
            for panel in (self.chat_panel, self.input_panel):
                if isinstance(panel, BorderedPanel):
                    panel._tilt_shadow.setOffset(0, 4)
                    panel._apply_panel_style(panel._base_bg, panel._accent_border)
            logger.info("[HUD] 3D Tilt disabled")
        else:
            if not self._tilt_update_timer.isActive():
                try:
                    from hwido_resource_governor import hud_tilt_interval_ms

                    self._tilt_update_timer.start(hud_tilt_interval_ms())
                except Exception:
                    self._tilt_update_timer.start(50)
            logger.info("[HUD] 3D Tilt enabled")

    def set_tilt_smoothing(self, smoothing: float) -> None:
        """감속 계수 조정 (0.05 ~ 0.30, 낮을수록 부드러움)."""
        self._tilt_smoothing = max(0.05, min(0.30, smoothing))
        logger.info("[HUD] 3D Tilt smoothing: %.2f", self._tilt_smoothing)
