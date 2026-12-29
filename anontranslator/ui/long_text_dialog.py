from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class LongTextResultDialog(QWidget):
    """手动框选长文本翻译结果卡片（复古明亮纸感、可拖动、可滚动、一键复制）"""

    retranslate_requested = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._drag_offset = None
        self._orig_text = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 12, 12)

        card = QFrame(self)
        card.setObjectName("longCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(10)

        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(14)
        shadow.setOffset(2, 3)
        shadow.setColor(QColor(52, 40, 26, 80))
        card.setGraphicsEffect(shadow)

        # 顶栏
        header = QHBoxLayout()
        title = QLabel("长文本翻译")
        title.setObjectName("cardTitle")
        self._status = QLabel("就绪")
        self._status.setObjectName("cardStatus")
        header.addWidget(title)
        header.addWidget(self._status)
        header.addStretch()

        self._btn_orig = QPushButton("原文")
        self._btn_orig.setCheckable(True)
        self._btn_orig.toggled.connect(self._toggle_orig)
        self._btn_copy = QPushButton("复制译文")
        self._btn_copy.setObjectName("primaryBtn")
        self._btn_copy.clicked.connect(self._copy_translation)
        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.hide)

        for b in (self._btn_orig, self._btn_copy, btn_close):
            header.addWidget(b)
        layout.addLayout(header)

        self._trans_edit = QPlainTextEdit()
        self._trans_edit.setReadOnly(True)
        self._trans_edit.setMinimumSize(460, 180)
        layout.addWidget(self._trans_edit, 1)

        self._orig_edit = QPlainTextEdit()
        self._orig_edit.setReadOnly(True)
        self._orig_edit.setMaximumHeight(110)
        self._orig_edit.setVisible(False)
        self._orig_edit.setObjectName("origEdit")
        layout.addWidget(self._orig_edit)

        outer.addWidget(card)
        self.resize(540, 320)

        self.setStyleSheet(
            """
            QFrame#longCard {
                background-color: #f6f1e6;
                border: 1.5px solid #8f7e67;
                border-radius: 6px;
            }
            QLabel#cardTitle {
                color: #2a2118;
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                font-size: 10.5pt;
                font-weight: 700;
            }
            QLabel#cardStatus {
                color: #70604f;
                background-color: #eae0cc;
                border: 1px solid #c9bba0;
                border-radius: 3px;
                padding: 1px 7px;
                font-size: 8pt;
            }
            QPlainTextEdit {
                background-color: #fffdf8;
                color: #2a2118;
                border: 1px solid #cfc2aa;
                border-radius: 4px;
                padding: 8px 10px;
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                font-size: 11pt;
            }
            QPlainTextEdit#origEdit {
                color: #6b5b4a;
                font-size: 9.5pt;
                background-color: #f2ecde;
            }
            QPushButton {
                background-color: #fffdf8;
                color: #362c22;
                border: 1px solid #bfb095;
                border-radius: 4px;
                padding: 4px 10px;
                font-size: 8.5pt;
            }
            QPushButton:hover { background-color: #efe6d4; }
            QPushButton:checked {
                background-color: #2f6f4e;
                border-color: #24573c;
                color: #fffdf8;
            }
            QPushButton#primaryBtn {
                background-color: #b34a2e;
                border-color: #8f361e;
                color: #fffaf2;
                font-weight: 600;
            }
            QPushButton#primaryBtn:hover { background-color: #c25537; }
            """
        )

    def _toggle_orig(self, checked: bool) -> None:
        self._orig_edit.setVisible(checked)
        self.adjustSize()

    def _copy_translation(self) -> None:
        text = self._trans_edit.toPlainText().strip()
        if text:
            QGuiApplication.clipboard().setText(text)
            self._status.setText("已复制")

    def show_loading(self, status_text: str = "正在识别并翻译长文本...") -> None:
        self._status.setText(status_text)
        self._trans_edit.setPlainText("")
        self._orig_edit.setPlainText("")
        if not self.isVisible():
            self.show()
        self.raise_()
        self.activateWindow()

    def show_result(self, orig_text: str, translated: str, source: str = "", error: str = "") -> None:
        self._orig_text = orig_text
        self._orig_edit.setPlainText(orig_text)
        if error:
            self._status.setText("失败")
            self._trans_edit.setPlainText(f"翻译失败：{error}")
        else:
            self._status.setText(source or "已完成")
            self._trans_edit.setPlainText(translated)
        if not self.isVisible():
            self.show()
        self.raise_()
        self.activateWindow()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        self._drag_offset = None
