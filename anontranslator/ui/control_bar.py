from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QByteArray, QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

# 更直观的开源线性纯色图标（一眼识别每个功能，零外部文件依赖）
_ICONS = {
    # 框选区域：虚线选框 + 右下角指针箭头
    "select_box": (
        '<path d="M4 7V5a1 1 0 0 1 1-1h2"/>'
        '<path d="M11 4h2"/>'
        '<path d="M17 4h2a1 1 0 0 1 1 1v2"/>'
        '<path d="M20 11v2"/>'
        '<path d="M4 11v2"/>'
        '<path d="M4 17v2a1 1 0 0 0 1 1h2"/>'
        '<path d="M13 13l7 2.6-3.1 1.3-1.3 3.1L13 13z"/>'
    ),
    # 绑定窗口：应用窗口 + 标题栏三圆点 + 锁链/固定感
    "window_bind": (
        '<rect x="3" y="4" width="18" height="16" rx="2"/>'
        '<line x1="3" y1="9" x2="21" y2="9"/>'
        '<circle cx="6.5" cy="6.5" r="0.6" fill="currentColor"/>'
        '<circle cx="9.5" cy="6.5" r="0.6" fill="currentColor"/>'
        '<path d="M9 14.5h6"/>'
        '<path d="M12 12v5"/>'
    ),
    # 长文本翻译：清晰多行段落文本
    "long_text": (
        '<line x1="4" y1="6" x2="20" y2="6"/>'
        '<line x1="4" y1="10.5" x2="20" y2="10.5"/>'
        '<line x1="4" y1="15" x2="18" y2="15"/>'
        '<line x1="4" y1="19.5" x2="13" y2="19.5"/>'
    ),
    # 全屏识别：显示器屏幕图标
    "monitor": (
        '<rect x="2" y="3" width="20" height="14" rx="2"/>'
        '<line x1="8" y1="21" x2="16" y2="21"/>'
        '<line x1="12" y1="17" x2="12" y2="21"/>'
    ),
    # 立即扫描：刷新箭头
    "scan": (
        '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>'
        '<path d="M3 3v5h5"/>'
        '<path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/>'
        '<path d="M16 16h5v5"/>'
    ),
    # 悬停开关：眼睛 / 闭眼
    "eye": (
        '<path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/>'
        '<circle cx="12" cy="12" r="3"/>'
    ),
    "eye_off": (
        '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 19c-6.5 0-10-7-10-7a18.45 18.45 0 0 1 5.06-5.94"/>'
        '<path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c6.5 0 10 7 10 7a18.5 18.5 0 0 1-2.16 3.19"/>'
        '<line x1="2" y1="2" x2="22" y2="22"/>'
    ),
    # 调试模式：经典小虫子 (Bug) 图标
    "bug": (
        '<path d="M8 2l1.88 1.88"/>'
        '<path d="M14.12 3.88L16 2"/>'
        '<path d="M9 7.13v-1a3 3 0 1 1 6 0v1"/>'
        '<path d="M12 20c-3.3 0-6-2.7-6-6v-3a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v3c0 3.3-2.7 6-6 6z"/>'
        '<path d="M12 20v-9"/>'
        '<path d="M6.53 9C4.6 8.8 3 7.1 3 5"/>'
        '<path d="M6 13H2"/>'
        '<path d="M3 21c0-2.1 1.7-3.9 3.8-4"/>'
        '<path d="M20.97 5c0 2.1-1.6 3.8-3.5 4"/>'
        '<path d="M22 13h-4"/>'
        '<path d="M17.2 17c2.1.1 3.8 1.9 3.8 4"/>'
    ),
    # 翻译历史：时钟回溯图标
    "history": (
        '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/>'
        '<path d="M3 3v5h5"/>'
        '<polyline points="12 7 12 12 15.5 14"/>'
    ),
    # 设置：经典齿轮
    "settings": (
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33'
        ' 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06'
        ' a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06'
        ' a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51'
        ' 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09'
        ' a1.65 1.65 0 0 0-1.51 1z"/>'
    ),
    # 收起与关闭
    "minus": '<line x1="5" y1="12" x2="19" y2="12"/>',
    "close": (
        '<line x1="18" y1="6" x2="6" y2="18"/>'
        '<line x1="6" y1="6" x2="18" y2="18"/>'
    ),
}


def _svg_icon(name: str, color: str = "#362c22", size: int = 16) -> QIcon:
    body = _ICONS[name].replace("currentColor", color)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(dpr)
    return QIcon(pm)


class FloatingControlBar(QWidget):
    """极简纯图标复古明亮置顶浮框（暖纸米白 + 直观纯色矢量图标）"""

    select_region_clicked = pyqtSignal()
    bind_window_clicked = pyqtSignal()
    long_text_clicked = pyqtSignal()
    fullscreen_scan_clicked = pyqtSignal()
    scan_now_clicked = pyqtSignal()
    toggle_enabled_clicked = pyqtSignal(bool)
    toggle_boxes_clicked = pyqtSignal(bool)
    history_clicked = pyqtSignal()
    settings_clicked = pyqtSignal()
    hide_to_tray_clicked = pyqtSignal()
    close_clicked = pyqtSignal()
    position_changed = pyqtSignal(int, int)

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._drag_offset: Optional[QPoint] = None

        outer = QHBoxLayout(self)
        outer.setContentsMargins(8, 6, 10, 10)

        self._bar = QFrame(self)
        self._bar.setObjectName("controlBar")
        layout = QHBoxLayout(self._bar)
        layout.setContentsMargins(9, 5, 6, 5)
        layout.setSpacing(4)

        shadow = QGraphicsDropShadowEffect(self._bar)
        shadow.setBlurRadius(10)
        shadow.setOffset(2, 3)
        shadow.setColor(QColor(58, 44, 28, 70))
        self._bar.setGraphicsEffect(shadow)

        # 状态墨点（兼作拖动把手）
        self._status_dot = QLabel("●", self._bar)
        self._status_dot.setObjectName("statusDot")
        self._status_dot.setToolTip("就绪（按住此处拖动浮框）")
        self._status_dot.setContentsMargins(2, 0, 3, 0)
        layout.addWidget(self._status_dot)

        self._btn_region = self._make_icon_btn("select_box", "框选识别区域 (Ctrl+Shift+O)", color="#fffaf2", cls="primaryBtn")
        self._btn_window = self._make_icon_btn("window_bind", "绑定窗口跟随翻译", checkable=True)
        self._btn_long = self._make_icon_btn("long_text", "手动框选长文本翻译 (Ctrl+Shift+L)")
        self._btn_fullscreen = self._make_icon_btn("monitor", "全屏识别模式")
        self._btn_scan = self._make_icon_btn("scan", "立即扫描 OCR (Ctrl+Shift+S)")

        layout.addWidget(self._btn_region)
        layout.addWidget(self._btn_window)
        layout.addWidget(self._btn_long)
        layout.addWidget(self._btn_fullscreen)
        layout.addWidget(self._btn_scan)

        layout.addWidget(self._make_divider())

        self._btn_toggle = self._make_icon_btn("eye", "暂停 / 开启悬停翻译 (Ctrl+Shift+T)", checkable=True)
        self._btn_toggle.setChecked(True)
        self._btn_toggle.setIcon(_svg_icon("eye", "#fffdf8", 16))

        self._btn_boxes = self._make_icon_btn("bug", "调试模式：全屏显示识别框 (Ctrl+Shift+B)", checkable=True)
        self._btn_boxes.setChecked(False)

        self._btn_history = self._make_icon_btn("history", "翻译历史与手动改错译")
        self._btn_settings = self._make_icon_btn("settings", "设置中心")
        self._btn_hide = self._make_icon_btn("minus", "收起到系统托盘")
        self._btn_close = self._make_icon_btn("close", "退出 TransCursor2", color="#8f361e", cls="closeBtn")

        for btn in (self._btn_toggle, self._btn_boxes, self._btn_history, self._btn_settings, self._btn_hide, self._btn_close):
            layout.addWidget(btn)

        outer.addWidget(self._bar)

        self._btn_region.clicked.connect(self.select_region_clicked.emit)
        self._btn_window.clicked.connect(self.bind_window_clicked.emit)
        self._btn_long.clicked.connect(self.long_text_clicked.emit)
        self._btn_fullscreen.clicked.connect(self.fullscreen_scan_clicked.emit)
        self._btn_scan.clicked.connect(self.scan_now_clicked.emit)
        self._btn_toggle.toggled.connect(self._on_toggle)
        self._btn_boxes.toggled.connect(self._on_boxes_toggled)
        self._btn_history.clicked.connect(self.history_clicked.emit)
        self._btn_settings.clicked.connect(self.settings_clicked.emit)
        self._btn_hide.clicked.connect(self.hide_to_tray_clicked.emit)
        self._btn_close.clicked.connect(self.close_clicked.emit)

        self.setStyleSheet(
            """
            QFrame#controlBar {
                background-color: #f6f1e6;
                border: 1px solid #9c8a72;
                border-radius: 6px;
            }
            QFrame#divider {
                background-color: #d0c3ab;
                max-width: 1px;
                min-width: 1px;
                margin: 5px 2px;
            }
            QLabel#statusDot {
                color: #2f7d57;
                font-size: 9pt;
                background: transparent;
            }
            QPushButton {
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 4px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #eae0cc;
                border-color: #c4b498;
            }
            QPushButton:pressed {
                background-color: #dfd2b8;
            }
            QPushButton[role="primaryBtn"] {
                background-color: #b34a2e;
                border: 1px solid #8f361e;
            }
            QPushButton[role="primaryBtn"]:hover {
                background-color: #c25537;
            }
            QPushButton:checked {
                background-color: #2f6f4e;
                border-color: #24573c;
            }
            QPushButton[role="closeBtn"]:hover {
                background-color: #f3dfd8;
                border-color: #d69c8a;
            }
            """
        )
        self.adjustSize()

    @staticmethod
    def _make_divider() -> QFrame:
        line = QFrame()
        line.setObjectName("divider")
        line.setFrameShape(QFrame.Shape.VLine)
        return line

    @staticmethod
    def _make_icon_btn(
        icon_name: str,
        tooltip: str,
        color: str = "#362c22",
        checkable: bool = False,
        cls: str = "",
    ) -> QPushButton:
        btn = QPushButton()
        btn.setIcon(_svg_icon(icon_name, color, 16))
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 28)
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if cls:
            btn.setProperty("role", cls)
        return btn

    def _on_toggle(self, checked: bool) -> None:
        self._btn_toggle.setIcon(
            _svg_icon("eye" if checked else "eye_off", "#fffdf8" if checked else "#6b5b49", 16)
        )
        self.toggle_enabled_clicked.emit(checked)

    def _on_boxes_toggled(self, checked: bool) -> None:
        self._btn_boxes.setIcon(_svg_icon("bug", "#fffdf8" if checked else "#362c22", 16))
        self.toggle_boxes_clicked.emit(checked)

    def set_enabled_state(self, enabled: bool) -> None:
        self._btn_toggle.blockSignals(True)
        self._btn_toggle.setChecked(enabled)
        self._btn_toggle.setIcon(
            _svg_icon("eye" if enabled else "eye_off", "#fffdf8" if enabled else "#6b5b49", 16)
        )
        self._btn_toggle.blockSignals(False)

    def set_boxes_state(self, visible: bool) -> None:
        self._btn_boxes.blockSignals(True)
        self._btn_boxes.setChecked(visible)
        self._btn_boxes.setIcon(_svg_icon("bug", "#fffdf8" if visible else "#362c22", 16))
        self._btn_boxes.blockSignals(False)

    def set_window_bound_state(self, bound: bool, title: str = "") -> None:
        self._btn_window.blockSignals(True)
        self._btn_window.setChecked(bound)
        self._btn_window.setIcon(_svg_icon("window_bind", "#fffdf8" if bound else "#362c22", 16))
        self._btn_window.setToolTip(
            f"已绑定窗口：{title}（点击切换/解除）" if bound and title else "绑定窗口跟随翻译"
        )
        self._btn_window.blockSignals(False)

    def set_badge(self, text: str) -> None:
        self._status_dot.setToolTip(text)

    def set_status(self, state: str, message: str = "", badge: Optional[str] = None) -> None:
        """state: idle / busy / paused / error"""
        colors = {
            "idle": "#2f7d57",
            "busy": "#c4821a",
            "paused": "#8c7f6e",
            "error": "#b83b2a",
        }
        color = colors.get(state, "#2f7d57")
        self._status_dot.setStyleSheet(f"color: {color}; font-size: 9pt; background: transparent;")
        tip = message or (badge or "")
        if tip:
            self._status_dot.setToolTip(tip)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_offset is not None:
            self._drag_offset = None
            pos = self.pos()
            self.position_changed.emit(pos.x(), pos.y())
            event.accept()
