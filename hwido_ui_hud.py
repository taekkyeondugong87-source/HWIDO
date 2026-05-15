"""
hwido_ui_hud.py — v25.0 "Quantum HUD"
간소화된 HUD - 핵심 정보만 표시
"""
from PyQt5.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTextEdit,
    QLineEdit,
    QPushButton,
    QLabel,
    QFrame,
)
from PyQt5.QtCore import QObject, pyqtSignal, Qt, QTimer
from typing import List, Optional
import logging

logger = logging.getLogger("HwidoHUD")


class HUDSignals(QObject):
    chat_submitted = pyqtSignal(str)


class TaskQueueBar(QLabel):
    """멀티스텝 작업 큐 상단 바 (28px)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(28)
        self.setTextFormat(Qt.RichText)
        self.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        self.setStyleSheet(
            "background: #0a0f1a; color: #9ca3af; padding: 4px 10px; "
            "border-bottom: 1px solid #1e3a8a; font-size: 12px;"
        )
        self.hide()

    def render_queue(self, steps: list) -> None:
        if not steps:
            self.clear()
            self.hide()
            return
        self.show()
        parts = ['<span style="color:#6b7280;">[작업 큐]</span>']
        for step in steps:
            if not isinstance(step, dict):
                continue
            label = (step.get("label") or step.get("id") or "작업").strip()
            status = (step.get("status") or "pending").strip()
            pct = float(step.get("progress_pct") or 0.0)
            if status == "done":
                parts.append(
                    f'<span style="color:#4ade80;">▸ {label}(완료)</span>'
                )
            elif status == "in_progress":
                p = int(round(max(0.0, min(1.0, pct)) * 100))
                parts.append(
                    f'<span style="color:#facc15;">▸ {label}(진행 {p}%)</span>'
                )
            else:
                parts.append(
                    f'<span style="color:#6b7280;">▸ {label}(대기)</span>'
                )
        self.setText(" ".join(parts))


class HwidoHUD(QMainWindow):
    """HUD 텍스트 갱신은 시그널로 메인 스레드에서만 실행 (워커·자율 스레드에서 호출 안전)."""
    log_append_requested = pyqtSignal(str)
    chat_append_requested = pyqtSignal(str, bool)
    task_queue_update_requested = pyqtSignal(list)
    task_toast_requested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.log_append_requested.connect(self._do_append_learning_log, Qt.QueuedConnection)
        self.chat_append_requested.connect(self._do_append_chat, Qt.QueuedConnection)
        self.task_queue_update_requested.connect(self._do_update_task_queue, Qt.QueuedConnection)
        self.task_toast_requested.connect(self._do_show_task_toast, Qt.QueuedConnection)

        self.signals = HUDSignals()
        self.setWindowTitle("HWIDO v25.0 — Sovereign AGI Nexus")
        self.setGeometry(100, 100, 1000, 700)
        self.setStyleSheet("background: #060810; color: #EDF1F5;")

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.task_queue_bar = TaskQueueBar(central)
        layout.addWidget(self.task_queue_bar)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(8, 8, 8, 8)

        self.status_label = QLabel("시스템 초기화 중...")
        self.status_label.setStyleSheet("font-size: 14px; color: #4D8BFF;")
        body_layout.addWidget(self.status_label)

        self.chat_area = QTextEdit()
        self.chat_area.setReadOnly(True)
        self.chat_area.setStyleSheet(
            "background: #0C1120; border: 1px solid #1E3A8A; padding: 8px;"
        )
        body_layout.addWidget(self.chat_area)

        self.log_area = QTextEdit()
        self.log_area.setReadOnly(True)
        self.log_area.setMaximumHeight(150)
        self.log_area.setStyleSheet(
            "background: #0C1120; border: 1px solid #1E3A8A; padding: 8px;"
        )
        self.log_area.setFont(self.chat_area.font())
        body_layout.addWidget(self.log_area)

        input_layout = QHBoxLayout()
        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("마스터 명령 입력...")
        self.input_field.setStyleSheet(
            "background: #0C1120; border: 1px solid #4D8BFF; padding: 8px; font-size: 14px;"
        )
        self.input_field.returnPressed.connect(self._on_submit)

        submit_btn = QPushButton("전송")
        submit_btn.setStyleSheet("background: #4D8BFF; color: white; padding: 8px 16px;")
        submit_btn.clicked.connect(self._on_submit)

        input_layout.addWidget(self.input_field)
        input_layout.addWidget(submit_btn)
        body_layout.addLayout(input_layout)

        layout.addWidget(body, 1)

        self._toast = QFrame(central)
        self._toast.setStyleSheet(
            "QFrame { background: rgba(30, 58, 138, 0.92); border-radius: 6px; "
            "border: 1px solid #4D8BFF; }"
        )
        self._toast_label = QLabel(self._toast)
        self._toast_label.setStyleSheet("color: #EDF1F5; padding: 10px 14px; font-size: 13px;")
        toast_layout = QVBoxLayout(self._toast)
        toast_layout.setContentsMargins(0, 0, 0, 0)
        toast_layout.addWidget(self._toast_label)
        self._toast.setFixedHeight(44)
        self._toast.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._toast.hide)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        w = self.width()
        self._toast.setGeometry(max(8, (w - 520) // 2), 36, min(520, w - 16), 44)

    def _on_submit(self):
        text = self.input_field.text().strip()
        if text:
            self.signals.chat_submitted.emit(text)
            self.input_field.clear()

    def _do_append_chat(self, message: str, is_user: bool):
        color = "#4D8BFF" if is_user else "#EDF1F5"
        self.chat_area.append(f'<span style="color: {color};">{message}</span>')

    def _do_append_learning_log(self, message: str):
        self.log_area.append(message)

    def _do_update_task_queue(self, steps: list) -> None:
        self.task_queue_bar.render_queue(steps or [])

    def _do_show_task_toast(self, message: str) -> None:
        if not (message or "").strip():
            return
        self._toast_label.setText(message.strip())
        self.resizeEvent(None)
        self._toast.show()
        self._toast.raise_()
        self._toast_timer.start(3000)

    def append_chat(self, message: str, is_user: bool = False):
        self.chat_append_requested.emit(message, is_user)

    def append_learning_log(self, message: str):
        self.log_append_requested.emit(message)

    def update_task_queue_bar(self, steps: list) -> None:
        self.task_queue_update_requested.emit(list(steps or []))

    def show_task_toast(self, message: str) -> None:
        self.task_toast_requested.emit(message)

    def update_system_info(self, status: dict, is_thinking: bool = False, active_domains: list = None):
        cpu = status.get("system", {}).get("cpu_percent", 0)
        ram = status.get("system", {}).get("memory_percent", 0)
        vdb = status.get("vector_db_count", 0)
        engine = status.get("system", {}).get("active_engine", "UNKNOWN")

        state = "🧠 추론 중..." if is_thinking else "✅ 대기"

        self.status_label.setText(
            f"{state} | CPU {cpu:.0f}% | RAM {ram:.0f}% | VDB {vdb:,}개 | 엔진: {engine}"
        )
