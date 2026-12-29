from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from anontranslator.models import Rect


class RegionSelectorOverlay(QWidget):
    """全屏柔和框选 OCR 区域遮罩（复古纸感提示条 + 砖红选框，支持多显示器）"""

    region_selected = pyqtSignal(object)  # Rect
    selection_cancelled = pyqtSignal()

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)

        self._origin: Optional[QPoint] = None
        self._current: Optional[QPoint] = None
        self._virtual_geo = QRect()

    def start_selection(self) -> None:
        screens = QGuiApplication.screens()
        if not screens:
            return
        geo = screens[0].geometry()
        for s in screens[1:]:
            geo = geo.united(s.geometry())
        self._virtual_geo = geo
        self.setGeometry(geo)
        self._origin = None
        self._current = None
        self.show()
        self.raise_()
        self.activateWindow()

    def _selection_rect_local(self) -> Optional[QRect]:
        if self._origin is None or self._current is None:
            return None
        return QRect(self._origin, self._current).normalized()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.RightButton:
            self.hide()
            self.selection_cancelled.emit()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.position().toPoint()
            self._current = self._origin
            self.update()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._origin is not None:
            self._current = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and self._origin is not None:
            self._current = event.position().toPoint()
            local_rect = self._selection_rect_local()
            self.hide()
            if local_rect is not None and local_rect.width() >= 16 and local_rect.height() >= 16:
                gx = self._virtual_geo.x() + local_rect.x()
                gy = self._virtual_geo.y() + local_rect.y()
                self.region_selected.emit(Rect(gx, gy, local_rect.width(), local_rect.height()))
            else:
                self.selection_cancelled.emit()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            self.selection_cancelled.emit()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 柔和暖灰遮罩
        painter.fillRect(self.rect(), QColor(42, 34, 24, 72))

        sel = self._selection_rect_local()
        if sel is not None and sel.width() > 1 and sel.height() > 1:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.fillRect(sel, Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

            painter.setPen(QPen(QColor(179, 74, 46, 245), 2))
            painter.drawRect(sel)

            badge_text = f" {sel.width()} × {sel.height()} "
            font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(badge_text) + 10
            th = fm.height() + 6
            bx = sel.left()
            by = sel.top() - th - 6
            if by < 4:
                by = sel.top() + 6
            painter.setPen(QPen(QColor(143, 126, 103), 1))
            painter.setBrush(QColor(246, 241, 230, 245))
            painter.drawRoundedRect(bx, by, tw, th, 3, 3)
            painter.setPen(QColor(44, 36, 27))
            painter.drawText(QRect(bx, by, tw, th), Qt.AlignmentFlag.AlignCenter, badge_text)
        else:
            hint = "拖拽框选要识别翻译的屏幕区域  ·  右键 / Esc 取消"
            font = QFont("Microsoft YaHei UI", 10, QFont.Weight.Medium)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(hint) + 32
            th = fm.height() + 14
            cx = (self.width() - tw) // 2
            cy = 36
            painter.setPen(QPen(QColor(143, 126, 103), 1.5))
            painter.setBrush(QColor(248, 243, 232, 245))
            painter.drawRoundedRect(cx, cy, tw, th, 5, 5)
            painter.setPen(QColor(44, 36, 27))
            painter.drawText(QRect(cx, cy, tw, th), Qt.AlignmentFlag.AlignCenter, hint)
