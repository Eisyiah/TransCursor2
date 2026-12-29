from __future__ import annotations

import html
from typing import List, Optional

from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from anontranslator.models import Rect, TextBlock
from config import AppConfig


class HoverTooltipWindow(QWidget):
    """简洁复古明亮纸卡悬浮译文窗（点击穿透、自动避让屏幕边缘）"""

    def __init__(self, cfg: AppConfig) -> None:
        super().__init__(
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self._cfg = cfg
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 12, 12)

        self._card = QFrame(self)
        self._card.setObjectName("tooltipCard")

        body = QVBoxLayout(self._card)
        body.setContentsMargins(12, 8, 12, 8)
        body.setSpacing(5)

        # 顶部轻量元信息行（仅在 show_source_badge 开启时显示）
        self._meta_widget = QWidget(self._card)
        meta_row = QHBoxLayout(self._meta_widget)
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(6)

        self._granularity_badge = QLabel(self._meta_widget)
        self._granularity_badge.setObjectName("granularityBadge")
        meta_row.addWidget(self._granularity_badge)

        self._meta_label = QLabel(self._meta_widget)
        self._meta_label.setObjectName("metaText")
        meta_row.addWidget(self._meta_label)
        meta_row.addStretch()

        self._hint_label = QLabel("Alt 单行 · Shift 整段", self._meta_widget)
        self._hint_label.setObjectName("hintText")
        meta_row.addWidget(self._hint_label)

        body.addWidget(self._meta_widget)

        self._trans_label = QLabel(self._card)
        self._trans_label.setWordWrap(True)
        self._trans_label.setTextFormat(Qt.TextFormat.RichText)
        self._trans_label.setObjectName("transText")
        body.addWidget(self._trans_label)

        self._orig_label = QLabel(self._card)
        self._orig_label.setWordWrap(True)
        self._orig_label.setObjectName("origText")
        body.addWidget(self._orig_label)

        self._body_layout = body

        shadow = QGraphicsDropShadowEffect(self._card)
        shadow.setBlurRadius(12)
        shadow.setOffset(2, 3)
        shadow.setColor(QColor(52, 40, 26, 78))
        self._card.setGraphicsEffect(shadow)

        outer.addWidget(self._card)
        self.apply_config(cfg)

    def apply_config(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        alpha = max(140, min(255, int(round(cfg.tooltip_opacity * 255))))
        font_sz = max(9, min(28, int(cfg.tooltip_font_size)))
        orig_sz = max(8, font_sz - 3)
        max_w = max(220, int(cfg.tooltip_max_width))

        self._trans_label.setMaximumWidth(max_w)
        self._orig_label.setMaximumWidth(max_w)

        show_meta = bool(self._cfg.show_source_badge)
        show_orig = bool(self._cfg.show_original_text)
        if not show_meta and not show_orig:
            self._body_layout.setContentsMargins(12, 8, 12, 8)
            self._body_layout.setSpacing(0)
        else:
            self._body_layout.setContentsMargins(13, 9, 13, 9)
            self._body_layout.setSpacing(5)

        self.setStyleSheet(
            f"""
            QFrame#tooltipCard {{
                background-color: rgba(251, 247, 238, {alpha});
                border: 1px solid #9c8a72;
                border-radius: 5px;
            }}
            QLabel#granularityBadge {{
                color: #5a4633;
                background-color: #eae0cc;
                border: 1px solid #c9bba0;
                border-radius: 3px;
                padding: 0px 5px;
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                font-size: 7.5pt;
                font-weight: 600;
            }}
            QLabel#metaText {{
                color: #7c6852;
                font-family: "Segoe UI", "Microsoft YaHei UI", sans-serif;
                font-size: 7.5pt;
                font-weight: 500;
                background: transparent;
            }}
            QLabel#hintText {{
                color: #9e8d78;
                font-family: "Segoe UI", "Microsoft YaHei UI", sans-serif;
                font-size: 7pt;
                background: transparent;
            }}
            QLabel#transText {{
                color: #2a2118;
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                font-size: {font_sz}pt;
                font-weight: 500;
                line-height: 1.42;
                background: transparent;
            }}
            QLabel#origText {{
                color: #6b5b4a;
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                font-size: {orig_sz}pt;
                padding-top: 5px;
                border-top: 1px solid #dfd3bd;
                background: transparent;
            }}
            """
        )

    def show_block(
        self,
        block: TextBlock,
        cursor_pos: QPoint,
        loading: bool = False,
        mode_label: str = "智能",
    ) -> None:
        if loading:
            self._trans_label.setText('<span style="color:#8f5e10;">正在翻译...</span>')
            meta = "请求中"
        elif block.error:
            err_html = html.escape(block.error)
            self._trans_label.setText(f'<span style="color:#9e2f20;">翻译失败：{err_html}</span>')
            meta = "请检查网络或设置"
        else:
            src = block.translation_source or ""
            trans_html = html.escape(block.translation or "").replace("\n", "<br/>")
            self._trans_label.setText(trans_html)
            meta = src

        show_meta = bool(self._cfg.show_source_badge)
        self._meta_widget.setVisible(show_meta)
        if show_meta:
            self._granularity_badge.setText(mode_label)
            self._meta_label.setText(meta)
            self._meta_label.setVisible(bool(meta))
            self._hint_label.setVisible(True)

        if self._cfg.show_original_text and block.normalized_text:
            self._orig_label.setText(block.normalized_text)
            self._orig_label.setVisible(True)
        else:
            self._orig_label.setVisible(False)

        self.adjustSize()
        self.move_near_cursor(cursor_pos)
        if not self.isVisible():
            self.show()

    def move_near_cursor(self, cursor_pos: QPoint) -> None:
        """固定显示在鼠标指针右下角，遇到屏幕边缘自动向左上避让"""
        ox = int(self._cfg.tooltip_offset_x)
        oy = int(self._cfg.tooltip_offset_y)
        w = self.width()
        h = self.height()

        screen = QGuiApplication.screenAt(cursor_pos) or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            # 小屏 / 高 DPI 缩放下自动限制最大宽度，避免弹窗占满屏幕
            dynamic_max_w = max(200, min(int(self._cfg.tooltip_max_width), int(avail.width() * 0.68)))
            if self._trans_label.maximumWidth() != dynamic_max_w:
                self._trans_label.setMaximumWidth(dynamic_max_w)
                self._orig_label.setMaximumWidth(dynamic_max_w)
                self.adjustSize()
                w = self.width()
                h = self.height()
            x = cursor_pos.x() + ox
            y = cursor_pos.y() + oy
            if x + w > avail.right() - 4:
                x = cursor_pos.x() - w - max(12, ox // 2)
            if y + h > avail.bottom() - 4:
                y = cursor_pos.y() - h - max(12, oy // 2)
            x = max(avail.left() + 4, min(x, avail.right() - w - 4))
            y = max(avail.top() + 4, min(y, avail.bottom() - h - 4))
        else:
            x = cursor_pos.x() + ox
            y = cursor_pos.y() + oy

        self.move(x, y)


class HighlightOverlayWindow(QWidget):
    """全屏透明点击穿透高亮层：绘制当前悬停框及复古明亮调试面板"""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._active_rect: Optional[Rect] = None
        self._debug_blocks: List[TextBlock] = []
        self._debug_mode: bool = False
        self._debug_info_lines: List[str] = []
        self._pending_texts: set = set()
        self._region_rect: Optional[Rect] = None
        self._show_region: bool = False
        self._sync_virtual_geometry()

    def _sync_virtual_geometry(self) -> None:
        screens = QGuiApplication.screens()
        if not screens:
            return
        geo = screens[0].geometry()
        for s in screens[1:]:
            geo = geo.united(s.geometry())
        self.setGeometry(geo)

    def update_state(
        self,
        active_rect: Optional[Rect],
        all_rects: Optional[List[Rect]] = None,
        show_all: bool = False,
        region_rect: Optional[Rect] = None,
        show_region: bool = False,
        debug_blocks: Optional[List[TextBlock]] = None,
        debug_info_lines: Optional[List[str]] = None,
        pending_texts: Optional[set] = None,
        force_repaint: bool = False,
    ) -> None:
        changed = (
            force_repaint
            or active_rect != self._active_rect
            or show_all != self._debug_mode
            or region_rect != self._region_rect
            or show_region != self._show_region
            or (debug_blocks is not None and debug_blocks != self._debug_blocks)
            or (debug_info_lines is not None and debug_info_lines != self._debug_info_lines)
        )
        if not changed:
            return

        self._active_rect = active_rect
        if debug_blocks is not None:
            self._debug_blocks = debug_blocks
        if debug_info_lines is not None:
            self._debug_info_lines = debug_info_lines
        if pending_texts is not None:
            self._pending_texts = set(pending_texts)
        self._debug_mode = show_all
        self._region_rect = region_rect
        self._show_region = show_region

        need_show = bool(active_rect) or self._debug_mode or (show_region and bool(region_rect))
        if need_show:
            self._sync_virtual_geometry()
            if not self.isVisible():
                self.show()
            self.update()
        else:
            if self.isVisible():
                self.hide()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        origin = self.geometry().topLeft()

        if self._show_region and self._region_rect is not None:
            r = self._region_rect
            pen = QPen(QColor(179, 74, 46, 175), 1.8, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRect(r.left - origin.x(), r.top - origin.y(), r.width, r.height))

        if self._debug_mode:
            badge_font = QFont("Microsoft YaHei UI", 8, QFont.Weight.DemiBold)
            painter.setFont(badge_font)
            fm = painter.fontMetrics()

            for idx, blk in enumerate(self._debug_blocks, start=1):
                r = blk.bbox
                rect = QRect(r.left - origin.x(), r.top - origin.y(), r.width, r.height)

                if blk.error:
                    border = QColor(184, 59, 42, 225)
                    fill = QColor(184, 59, 42, 26)
                    tag = f"#{idx} 失败 {blk.score:.2f}"
                elif blk.translation is not None:
                    src = blk.translation_source or ""
                    is_cached = "缓存" in src or "近似" in src or "术语" in src
                    border = QColor(47, 111, 78, 220) if is_cached else QColor(179, 74, 46, 220)
                    fill = QColor(47, 111, 78, 20) if is_cached else QColor(179, 74, 46, 18)
                    state_txt = "术语" if "术语" in src else ("缓存" if is_cached else "已译")
                    preview = blk.translation.replace("\n", " ")[:16]
                    tag = f"#{idx} {state_txt} {blk.score:.2f} | {preview}"
                elif blk.normalized_text in self._pending_texts:
                    border = QColor(196, 130, 26, 225)
                    fill = QColor(196, 130, 26, 22)
                    tag = f"#{idx} 翻译中 {blk.score:.2f}"
                else:
                    border = QColor(122, 102, 78, 195)
                    fill = QColor(140, 120, 92, 16)
                    tag = f"#{idx} 待翻 {blk.score:.2f}"

                painter.setPen(QPen(border, 1.5))
                painter.setBrush(fill)
                painter.drawRoundedRect(rect, 3, 3)

                tw = fm.horizontalAdvance(tag) + 12
                th = fm.height() + 4
                bx = rect.left()
                by = rect.top() - th - 2
                if by < 4:
                    by = rect.top() + 2
                painter.setPen(QPen(border, 1.0))
                painter.setBrush(QColor(250, 245, 234, 240))
                painter.drawRoundedRect(bx, by, tw, th, 3, 3)
                painter.setPen(border.darker(115))
                painter.drawText(QRect(bx + 6, by, tw - 12, th), Qt.AlignmentFlag.AlignVCenter, tag)

            # 左上角复古纸卡调试信息面板
            if self._debug_info_lines:
                panel_font = QFont("Microsoft YaHei UI", 9)
                painter.setFont(panel_font)
                pfm = painter.fontMetrics()
                line_h = pfm.height() + 5
                max_lw = max(pfm.horizontalAdvance(line) for line in self._debug_info_lines)
                pw = min(700, max_lw + 32)
                ph = len(self._debug_info_lines) * line_h + 20
                px, py = 16, 16

                painter.setPen(QPen(QColor(143, 126, 103, 220), 1.5))
                painter.setBrush(QColor(248, 242, 230, 244))
                painter.drawRoundedRect(px, py, pw, ph, 6, 6)

                ty = py + 11
                for i, line in enumerate(self._debug_info_lines):
                    if i == 0:
                        painter.setPen(QColor(169, 68, 42))
                    elif "错误" in line or "失败" in line:
                        painter.setPen(QColor(168, 42, 28))
                    else:
                        painter.setPen(QColor(46, 37, 28))
                    painter.drawText(
                        QRect(px + 16, ty, pw - 32, line_h),
                        Qt.AlignmentFlag.AlignVCenter,
                        line,
                    )
                    ty += line_h

        if self._active_rect is not None:
            r = self._active_rect
            pad = 2
            pen = QPen(QColor(179, 74, 46, 225), 1.8)
            painter.setPen(pen)
            painter.setBrush(QColor(179, 74, 46, 24))
            painter.drawRoundedRect(
                QRect(
                    r.left - origin.x() - pad,
                    r.top - origin.y() - pad,
                    r.width + pad * 2,
                    r.height + pad * 2,
                ),
                4,
                4,
            )
