from __future__ import annotations

import ctypes
import math
import re
import threading
import time
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
from PyQt6.QtCore import QObject, QPoint, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QCursor, QGuiApplication, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

VK_CONTROL = 0x11  # Ctrl
VK_MENU = 0x12     # Alt
VK_SHIFT = 0x10    # Shift

_WORD_CHAR_RE = re.compile(r"[A-Za-z0-9'\-]")


def _extract_word_block_at(line_block: TextBlock, pos: QPoint) -> Optional[TextBlock]:
    """根据鼠标横向位置，从单行 TextBlock 中精确提取鼠标正下方的单个英文词"""
    text = line_block.normalized_text
    if not text or len(text) <= 1:
        return line_block
    bw = max(1, line_block.bbox.width)
    ratio = max(0.0, min(0.999, (pos.x() - line_block.bbox.left) / float(bw)))
    idx = int(ratio * len(text))

    # 若正好点在空格上，尝试向左右各偏移 1 格找最近的词
    if not _WORD_CHAR_RE.match(text[idx]):
        if idx > 0 and _WORD_CHAR_RE.match(text[idx - 1]):
            idx -= 1
        elif idx + 1 < len(text) and _WORD_CHAR_RE.match(text[idx + 1]):
            idx += 1
        else:
            return line_block

    start = idx
    while start > 0 and _WORD_CHAR_RE.match(text[start - 1]):
        start -= 1
    end = idx + 1
    while end < len(text) and _WORD_CHAR_RE.match(text[end]):
        end += 1

    word = text[start:end].strip("'-")
    if not word:
        return line_block

    wx = line_block.bbox.left + int(round((start / len(text)) * bw))
    ww = max(8, int(round(((end - start) / len(text)) * bw)))
    return TextBlock(
        text=word,
        bbox=Rect(wx, line_block.bbox.top, ww, line_block.bbox.height),
        score=line_block.score,
        line_count=1,
    )


def _is_key_down(vk: int) -> bool:
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return False


def _distance_to_rect(pos: QPoint, rect: Rect) -> float:
    """计算点到矩形的最短欧氏距离（点在矩形内返回 0.0）"""
    px, py = pos.x(), pos.y()
    dx = max(rect.left - px, 0, px - rect.right)
    dy = max(rect.top - py, 0, py - rect.bottom)
    return math.hypot(dx, dy)

from anontranslator.hotkeys import GlobalHotkeyManager
from anontranslator.models import Rect, TextBlock
from anontranslator.ocr_engine import PaddleOCREngine
from anontranslator.screen_capture import (
    capture_region_bgr,
    clamp_rect_to_bounds,
    compute_changed_subrect,
    compute_image_diff,
    get_primary_logical_rect,
    get_virtual_logical_rect,
)
from anontranslator.translator import TranslatorService
from anontranslator.uia_reader import UIATextReader
from anontranslator.ui.control_bar import FloatingControlBar
from anontranslator.ui.history_dialog import HistoryDialog
from anontranslator.ui.long_text_dialog import LongTextResultDialog
from anontranslator.ui.overlay_tooltip import HighlightOverlayWindow, HoverTooltipWindow
from anontranslator.ui.region_selector import RegionSelectorOverlay
from anontranslator.ui.settings_dialog import SettingsDialog
from anontranslator.ui.window_picker import WindowPickerDialog, get_window_logical_rect
from config import CONFIG_DIR, AppConfig, load_config, save_config


def _log(msg: str) -> None:
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%H:%M:%S")
        with (CONFIG_DIR / "runtime.log").open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


def _create_app_icon() -> QIcon:
    """绘制简洁复古砖红印章风格图标"""
    pm = QPixmap(64, 64)
    pm.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(QColor(179, 74, 46))
    painter.setPen(QColor(246, 241, 230))
    painter.drawRoundedRect(4, 4, 56, 56, 10, 10)
    painter.setPen(QColor(255, 250, 242))
    font = painter.font()
    font.setPointSize(24)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pm.rect(), 0x0084, "译")  # AlignCenter
    painter.end()
    return QIcon(pm)


class AnonTranslatorApp(QObject):
    """主控制器：整合托盘、控制栏、全局热键、后台 OCR 监控、按需翻译与悬停检测"""

    ocr_finished = pyqtSignal(int, list, list, object)  # (generation, line_blocks, merged_blocks, partial_rect)
    ocr_failed = pyqtSignal(str)
    ocr_started = pyqtSignal()
    translation_finished = pyqtSignal(int, str, str, str, str)  # (gen, orig_text, translated, source, error)
    long_text_finished = pyqtSignal(str, str, str, str)  # (orig, translated, source, error)
    uia_queried = pyqtSignal(int, object)  # (seq, Optional[TextBlock])

    def __init__(self, qt_app: QApplication) -> None:
        super().__init__()
        self._app = qt_app
        self._app.setQuitOnLastWindowClosed(False)
        self._icon = _create_app_icon()
        self._app.setWindowIcon(self._icon)

        self._cfg: AppConfig = load_config()
        self._enabled: bool = True
        raw_region = (
            Rect(*self._cfg.last_region)
            if self._cfg.restore_last_region
            and self._cfg.last_region
            and len(self._cfg.last_region) == 4
            else None
        )
        # 不同机型/分辨率/拔掉副屏时自动裁剪或丢弃越界区域
        self._region: Optional[Rect] = (
            clamp_rect_to_bounds(raw_region, get_virtual_logical_rect())
            if raw_region is not None
            else None
        )

        self._blocks: List[TextBlock] = []
        self._line_blocks: List[TextBlock] = []
        self._merged_blocks: List[TextBlock] = []
        self._active_mode: str = "smart"  # line / merged / smart
        self._selector_mode: str = "region"  # region / long_text
        self._bound_hwnd: Optional[int] = None
        self._bound_title: str = ""
        self._generation: int = 0
        self._ocr_busy: bool = False
        self._last_frame: Optional[np.ndarray] = None
        self._last_scan_ts: float = 0.0
        self._last_ocr_ms: int = 0
        self._last_error: str = ""
        self._last_cursor_pos: QPoint = QPoint(0, 0)
        self._pending_translations: Set[str] = set()

        # 悬停状态
        self._hovered_block: Optional[TextBlock] = None
        self._hover_candidate: Optional[TextBlock] = None
        self._hover_enter_ts: float = 0.0

        # 核心服务
        self._ocr_engine = PaddleOCREngine(lang=self._cfg.ocr_lang, backend=self._cfg.ocr_engine)
        self._translator = TranslatorService(self._cfg)
        self._uia = UIATextReader()
        self._uia_block: Optional[TextBlock] = None
        self._uia_seq: int = 0
        self._uia_last_query_pos: QPoint = QPoint(-99999, -99999)
        self._uia_last_query_mode: str = ""

        # 动态按指针距离排序 + 防饿死(aging)的后台翻译队列（3 个轻量工作线程）
        self._stopping: bool = False
        self._queue_cond = threading.Condition()
        # orig_text -> (gen, bbox, urgent, enqueue_ts, bypass_cache)
        self._trans_queue: Dict[str, Tuple[int, Rect, bool, float, bool]] = {}
        self._in_flight: Set[str] = set()
        self._workers: List[threading.Thread] = []
        for idx in range(3):
            t = threading.Thread(
                target=self._translation_worker, daemon=True, name=f"trans-worker-{idx}"
            )
            t.start()
            self._workers.append(t)

        # UI 组件
        self._tooltip = HoverTooltipWindow(self._cfg)
        self._highlight = HighlightOverlayWindow()
        self._selector = RegionSelectorOverlay()
        self._long_dialog = LongTextResultDialog()
        self._control_bar = FloatingControlBar()
        self._control_bar.set_boxes_state(self._cfg.show_all_boxes)

        placed = False
        if self._cfg.control_bar_pos and len(self._cfg.control_bar_pos) == 2:
            bx, by = int(self._cfg.control_bar_pos[0]), int(self._cfg.control_bar_pos[1])
            pt = QPoint(bx + 20, by + 20)
            # 确保浮框位置在当前任意可见屏幕范围内（防止拔掉副屏后跑出屏幕）
            if any(s.availableGeometry().contains(pt) for s in QGuiApplication.screens()):
                self._control_bar.move(bx, by)
                placed = True
        if not placed:
            screen = QGuiApplication.primaryScreen()
            if screen is not None:
                avail = screen.availableGeometry()
                self._control_bar.move(avail.right() - self._control_bar.width() - 24, avail.top() + 24)

        self._init_tray()
        self._connect_signals()
        self._init_hotkeys()

        # 25 FPS 悬停检测定时器（轻量）
        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(40)
        self._hover_timer.timeout.connect(self._on_hover_tick)
        self._hover_timer.start()

        # 监控循环定时器
        self._monitor_timer = QTimer(self)
        self._monitor_timer.setInterval(250)
        self._monitor_timer.timeout.connect(self._on_monitor_tick)
        self._monitor_timer.start()

        if not self._cfg.start_minimized_to_tray:
            self._control_bar.show()

        if self._region is not None:
            self._control_bar.set_status("idle", "已加载上次识别区域，点击“扫描”或等待自动识别")
            QTimer.singleShot(300, lambda: self.trigger_ocr(force=True))
        else:
            self._control_bar.set_status("idle", "点击“框选”或按 Ctrl+Shift+O 选择屏幕文字区域")

    def _init_tray(self) -> None:
        self._tray = QSystemTrayIcon(self._icon, self._app)
        self._tray.setToolTip("TransCursor2 - 鼠标悬停 OCR 翻译器")

        menu = QMenu()
        self._act_show_bar = QAction("显示 / 隐藏控制栏", menu)
        act_select = QAction("框选 OCR 区域 (Ctrl+Shift+O)", menu)
        act_window = QAction("绑定窗口跟随翻译...", menu)
        act_long = QAction("框选长文本翻译 (Ctrl+Shift+L)", menu)
        act_full = QAction("设为全屏区域", menu)
        act_scan = QAction("立即扫描 OCR (Ctrl+Shift+S)", menu)
        self._act_toggle = QAction("启用悬停翻译 (Ctrl+Shift+T)", menu)
        self._act_toggle.setCheckable(True)
        self._act_toggle.setChecked(True)
        self._act_boxes = QAction("调试模式 (Ctrl+Shift+B)", menu)
        self._act_boxes.setCheckable(True)
        self._act_boxes.setChecked(self._cfg.show_all_boxes)
        self._act_hl_box = QAction("悬停时显示识别框", menu)
        self._act_hl_box.setCheckable(True)
        self._act_hl_box.setChecked(self._cfg.show_highlight_box)
        act_history = QAction("翻译历史与纠错...", menu)
        act_settings = QAction("设置...", menu)
        act_quit = QAction("退出", menu)

        self._act_show_bar.triggered.connect(self._toggle_control_bar)
        act_select.triggered.connect(self.start_region_selection)
        act_window.triggered.connect(self.open_window_picker)
        act_long.triggered.connect(self.start_long_text_selection)
        act_full.triggered.connect(self.use_fullscreen_region)
        act_scan.triggered.connect(lambda: self.trigger_ocr(force=True))
        self._act_toggle.triggered.connect(self.set_enabled)
        self._act_boxes.triggered.connect(self.set_show_all_boxes)
        self._act_hl_box.triggered.connect(self.set_show_highlight_box)
        act_history.triggered.connect(self.open_history)
        act_settings.triggered.connect(self.open_settings)
        act_quit.triggered.connect(self.quit)

        menu.addAction(self._act_show_bar)
        menu.addSeparator()
        menu.addAction(act_select)
        menu.addAction(act_window)
        menu.addAction(act_long)
        menu.addAction(act_full)
        menu.addAction(act_scan)
        menu.addSeparator()
        menu.addAction(self._act_toggle)
        menu.addAction(self._act_hl_box)
        menu.addAction(self._act_boxes)
        menu.addAction(act_history)
        menu.addAction(act_settings)
        menu.addSeparator()
        menu.addAction(act_quit)

        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _connect_signals(self) -> None:
        self._control_bar.select_region_clicked.connect(self.start_region_selection)
        self._control_bar.bind_window_clicked.connect(self.open_window_picker)
        self._control_bar.long_text_clicked.connect(self.start_long_text_selection)
        self._control_bar.fullscreen_scan_clicked.connect(self.use_fullscreen_region)
        self._control_bar.scan_now_clicked.connect(lambda: self.trigger_ocr(force=True))
        self._control_bar.toggle_enabled_clicked.connect(self.set_enabled)
        self._control_bar.toggle_boxes_clicked.connect(self.set_show_all_boxes)
        self._control_bar.history_clicked.connect(self.open_history)
        self._control_bar.settings_clicked.connect(self.open_settings)
        self._control_bar.hide_to_tray_clicked.connect(self._control_bar.hide)
        self._control_bar.close_clicked.connect(self.quit)
        self._control_bar.position_changed.connect(self._on_bar_moved)

        self._selector.region_selected.connect(self._on_region_selected)
        self._selector.selection_cancelled.connect(lambda: setattr(self, "_selector_mode", "region"))

        self.ocr_started.connect(self._on_ocr_started)
        self.ocr_finished.connect(self._on_ocr_finished)
        self.ocr_failed.connect(self._on_ocr_failed)
        self.translation_finished.connect(self._on_translation_finished)
        self.long_text_finished.connect(self._on_long_text_finished)
        self.uia_queried.connect(self._on_uia_queried)

    def _init_hotkeys(self) -> None:
        self._hotkeys = GlobalHotkeyManager(self)
        self._hotkeys.install(self._app)
        self._hotkeys.hotkey_triggered.connect(self._on_hotkey)
        for name, spec in self._cfg.hotkeys.items():
            self._hotkeys.register(name, spec)

    def _on_hotkey(self, name: str) -> None:
        if name == "select_region":
            self.start_region_selection()
        elif name == "scan_now":
            self.trigger_ocr(force=True)
        elif name == "toggle_enabled":
            self.set_enabled(not self._enabled)
        elif name == "toggle_boxes":
            self.set_show_all_boxes(not self._cfg.show_all_boxes)
        elif name == "copy_translation":
            self.copy_hovered_translation()
        elif name == "retranslate_hovered":
            self.retranslate_hovered_block()
        elif name == "translate_long_region":
            self.start_long_text_selection()

    def copy_hovered_translation(self) -> None:
        blk = self._hovered_block
        if blk is None or not blk.translation:
            return
        QGuiApplication.clipboard().setText(blk.translation)
        self._control_bar.set_status("idle", f"已复制译文：{blk.translation[:36]}", badge="已复制")
        QTimer.singleShot(
            1500,
            lambda: self._control_bar.set_status("idle", badge=f"{len(self._blocks)} 块")
            if self._enabled and not self._ocr_busy
            else None,
        )

    def retranslate_hovered_block(self) -> None:
        blk = self._hovered_block
        if blk is None:
            return
        key = blk.normalized_text
        targets = list(self._line_blocks) + list(self._merged_blocks)
        if self._uia_block is not None:
            targets.append(self._uia_block)
        for b in targets:
            if b.normalized_text == key:
                b.translation = None
                b.translation_source = ""
                b.error = ""
        self._tooltip.show_block(blk, QCursor.pos(), loading=True, mode_label=self._mode_label())
        self._request_translation(self._generation, blk, urgent=True, bypass_cache=True)

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._toggle_control_bar()

    def _toggle_control_bar(self) -> None:
        if self._control_bar.isVisible():
            self._control_bar.hide()
        else:
            self._control_bar.show()
            self._control_bar.raise_()

    def _on_bar_moved(self, x: int, y: int) -> None:
        self._cfg.control_bar_pos = [x, y]
        save_config(self._cfg)

    def start_region_selection(self) -> None:
        self._selector_mode = "region"
        self._tooltip.hide()
        self._highlight.hide()
        self._selector.start_selection()

    def start_long_text_selection(self) -> None:
        self._selector_mode = "long_text"
        self._tooltip.hide()
        self._highlight.hide()
        self._selector.start_selection()

    def open_window_picker(self) -> None:
        if self._bound_hwnd is not None:
            # 已绑定状态下再次点击按钮，弹出选择器可更换，取消则保持/或解除
            dlg = WindowPickerDialog(parent=None)
            if dlg.exec() and dlg.selected_hwnd:
                self._bind_window(dlg.selected_hwnd, dlg.selected_title)
            else:
                self._unbind_window()
            return
        dlg = WindowPickerDialog(parent=None)
        if dlg.exec() and dlg.selected_hwnd:
            self._bind_window(dlg.selected_hwnd, dlg.selected_title)

    def _bind_window(self, hwnd: int, title: str) -> None:
        rect = get_window_logical_rect(hwnd)
        if rect is None:
            self._control_bar.set_status("error", "无法获取该窗口区域（可能已最小化）", badge="无效窗口")
            return
        self._bound_hwnd = hwnd
        self._bound_title = title
        self._region = rect
        self._last_frame = None
        self._control_bar.set_window_bound_state(True, title)
        self._control_bar.set_status("idle", f"已绑定窗口：{title}", badge="窗口模式")
        self.trigger_ocr(force=True)

    def _unbind_window(self) -> None:
        self._bound_hwnd = None
        self._bound_title = ""
        self._control_bar.set_window_bound_state(False)
        self._control_bar.set_status("idle", "已解除窗口绑定", badge=f"{len(self._blocks)} 块")

    def use_fullscreen_region(self) -> None:
        self._unbind_window()
        rect = get_primary_logical_rect()
        self._on_region_selected(rect)

    def _on_region_selected(self, rect: Rect) -> None:
        mode = self._selector_mode
        self._selector_mode = "region"
        if mode == "long_text":
            self._run_long_text_translation(rect)
            return
        self._bound_hwnd = None
        self._bound_title = ""
        self._control_bar.set_window_bound_state(False)
        self._region = rect
        self._cfg.last_region = list(rect.as_tuple())
        save_config(self._cfg)
        self._last_frame = None
        self.trigger_ocr(force=True)

    def _run_long_text_translation(self, rect: Rect) -> None:
        self._long_dialog.show_loading("正在识别框选区域...")
        try:
            frame_bgr, dpr = capture_region_bgr(rect)
        except Exception as exc:
            self.long_text_finished.emit("", "", "", f"截图失败: {exc}")
            return

        def _worker() -> None:
            try:
                line_blocks, _ = self._ocr_engine.recognize_dual(
                    frame_bgr,
                    region_origin=(rect.left, rect.top),
                    dpr=dpr,
                    min_score=float(self._cfg.ocr_min_score),
                )
                if not line_blocks:
                    self.long_text_finished.emit("", "", "", "未在框选区域内识别到文字")
                    return
                avg_h = max(1.0, sum(b.bbox.height for b in line_blocks) / len(line_blocks))
                ordered = sorted(
                    line_blocks, key=lambda b: (round(b.bbox.top / (avg_h * 0.6)), b.bbox.left)
                )
                from anontranslator.ocr_engine import _join_lines
                full_text = ""
                for b in ordered:
                    full_text = _join_lines(full_text, b.text)
                full_text = full_text.strip()
                if not full_text:
                    self.long_text_finished.emit("", "", "", "识别结果为空")
                    return
                translated, source = self._translator.translate(full_text, bypass_cache=False)
                if not translated:
                    self.long_text_finished.emit(full_text, full_text, "原文(跳过)", "")
                else:
                    self.long_text_finished.emit(full_text, translated, source, "")
            except Exception as exc:
                self.long_text_finished.emit("", "", "", str(exc))

        threading.Thread(target=_worker, daemon=True, name="long-text-worker").start()

    def _on_long_text_finished(self, orig: str, translated: str, source: str, error: str) -> None:
        self._long_dialog.show_result(orig, translated, source, error)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self._control_bar.set_enabled_state(self._enabled)
        self._act_toggle.setChecked(self._enabled)
        if not self._enabled:
            self._hovered_block = None
            self._hover_candidate = None
            self._tooltip.hide()
            self._highlight.update_state(None, [], show_all=False, show_region=False)
            self._control_bar.set_status("paused", "悬停翻译已暂停")
        else:
            self._control_bar.set_status("idle", "悬停翻译已开启")

    def set_show_all_boxes(self, show: bool) -> None:
        self._cfg.show_all_boxes = bool(show)
        save_config(self._cfg)
        self._control_bar.set_boxes_state(self._cfg.show_all_boxes)
        self._act_boxes.setChecked(self._cfg.show_all_boxes)
        self._refresh_highlight(force_repaint=True)

    def set_show_highlight_box(self, show: bool) -> None:
        self._cfg.show_highlight_box = bool(show)
        save_config(self._cfg)
        self._act_hl_box.setChecked(self._cfg.show_highlight_box)
        self._refresh_highlight(force_repaint=True)

    def open_history(self) -> None:
        dlg = HistoryDialog(self._translator, parent=None)
        dlg.translation_updated.connect(self._on_history_edited)
        dlg.exec()

    def _on_history_edited(self, orig_text: str, new_translated: str) -> None:
        targets = list(self._line_blocks) + list(self._merged_blocks)
        if self._uia_block is not None:
            targets.append(self._uia_block)
        for b in targets:
            if b.normalized_text == orig_text.strip():
                b.translation = new_translated
                b.translation_source = "手动修正"
                b.error = ""

    def open_settings(self) -> None:
        dlg = SettingsDialog(self._cfg, translator=self._translator, parent=None)
        dlg.clear_cache_requested.connect(self._on_clear_cache)
        if dlg.exec():
            save_config(self._cfg)
            self._ocr_engine.set_backend(self._cfg.ocr_engine)
            self._ocr_engine.set_lang(self._cfg.ocr_lang)
            self._translator.update_config(self._cfg)
            self._tooltip.apply_config(self._cfg)
            self._control_bar.set_boxes_state(self._cfg.show_all_boxes)
            self._act_boxes.setChecked(self._cfg.show_all_boxes)
            self._act_hl_box.setChecked(self._cfg.show_highlight_box)
            # 清空当前块上的旧译文，下次悬停按新设置重新翻译
            for b in (self._line_blocks + self._merged_blocks):
                b.translation = None
                b.error = ""
                b.translation_source = ""
            with self._queue_cond:
                self._trans_queue.clear()
            self._pending_translations.clear()
            self._refresh_highlight(force_repaint=True)

    def _on_clear_cache(self) -> None:
        self._translator.clear_cache()
        for b in self._blocks:
            b.translation = None
            b.error = ""
            b.translation_source = ""

    # ---------------- OCR 监控与执行 ----------------

    def _on_monitor_tick(self) -> None:
        if not self._enabled or not self._cfg.auto_monitor or self._ocr_busy:
            return
        if self._selector.isVisible():
            return
        # 窗口绑定模式：自动跟随窗口移动和缩放，最小化时暂停
        if self._bound_hwnd is not None:
            wrect = get_window_logical_rect(self._bound_hwnd)
            if wrect is None:
                return
            if self._region != wrect:
                self._region = wrect
                self._last_frame = None
        if self._region is None:
            return
        interval_s = max(0.4, float(self._cfg.monitor_interval_ms) / 1000.0)
        if time.monotonic() - self._last_scan_ts < interval_s:
            return
        self.trigger_ocr(force=False)

    def trigger_ocr(self, force: bool = False) -> None:
        if self._region is None:
            self.start_region_selection()
            return
        if self._ocr_busy:
            return

        region = self._region
        self._last_scan_ts = time.monotonic()

        try:
            frame_bgr, dpr = capture_region_bgr(region)
        except Exception as exc:
            self.ocr_failed.emit(f"截图失败: {exc}")
            return

        prev_frame = self._last_frame
        partial_logical_rect: Optional[Rect] = None
        crop_bgr = frame_bgr
        crop_origin = (region.left, region.top)

        if not force:
            diff = compute_image_diff(prev_frame, frame_bgr)
            if diff < float(self._cfg.change_threshold):
                return
            # 局部变化增量 OCR：若仅局部画面变化且已有上一帧结果，只裁剪变化区做 OCR
            if prev_frame is not None and (self._line_blocks or self._merged_blocks):
                sub = compute_changed_subrect(prev_frame, frame_bgr)
                if sub is None:
                    return
                fh, fw = frame_bgr.shape[:2]
                if sub.width < fw or sub.height < fh:
                    crop_bgr = frame_bgr[sub.top : sub.bottom, sub.left : sub.right].copy()
                    inv_dpr = 1.0 / dpr if dpr > 0 else 1.0
                    ox = region.left + int(round(sub.left * inv_dpr))
                    oy = region.top + int(round(sub.top * inv_dpr))
                    ow = max(1, int(round(sub.width * inv_dpr)))
                    oh = max(1, int(round(sub.height * inv_dpr)))
                    crop_origin = (ox, oy)
                    partial_logical_rect = Rect(ox, oy, ow, oh)

        self._last_frame = frame_bgr
        self._ocr_busy = True
        self._generation += 1
        gen = self._generation
        self.ocr_started.emit()
        self._refresh_highlight(force_repaint=self._cfg.show_all_boxes)

        def _worker() -> None:
            t0 = time.monotonic()
            try:
                line_blocks, merged_blocks = self._ocr_engine.recognize_dual(
                    crop_bgr,
                    region_origin=crop_origin,
                    dpr=dpr,
                    min_score=float(self._cfg.ocr_min_score),
                )
                self._last_ocr_ms = int((time.monotonic() - t0) * 1000)
                tag = "增量OCR" if partial_logical_rect is not None else "OCR"
                _log(
                    f"{tag} OK ({self._ocr_engine.model_info}): "
                    f"lines={len(line_blocks)}, merged={len(merged_blocks)} in {self._last_ocr_ms}ms"
                )
                self.ocr_finished.emit(gen, line_blocks, merged_blocks, partial_logical_rect)
            except Exception as exc:
                self._last_ocr_ms = int((time.monotonic() - t0) * 1000)
                _log(f"OCR FAIL: {exc}")
                self.ocr_failed.emit(str(exc))

        threading.Thread(target=_worker, daemon=True, name="ocr-worker").start()

    def _on_ocr_started(self) -> None:
        msg = "正在加载轻量 OCR 模型并识别..." if not self._ocr_engine.is_loaded else "正在识别屏幕文字..."
        self._control_bar.set_status("busy", msg, badge="识别中")

    @staticmethod
    def _rects_intersect(a: Rect, b: Rect) -> bool:
        return not (a.right < b.left or a.left > b.right or a.bottom < b.top or a.top > b.bottom)

    def _on_ocr_finished(
        self,
        gen: int,
        line_blocks: List[TextBlock],
        merged_blocks: List[TextBlock],
        partial_rect: Optional[Rect] = None,
    ) -> None:
        self._ocr_busy = False
        if gen != self._generation:
            return
        self._last_error = ""

        # 过滤掉纯数字/符号以及（目标为中文时的）中文文本，不发请求也不弹窗
        line_blocks = [b for b in line_blocks if not self._translator.should_skip(b.normalized_text)]
        merged_blocks = [b for b in merged_blocks if not self._translator.should_skip(b.normalized_text)]

        # 局部增量更新：保留未变化区域的原有文字块及译文，仅替换变化区域内的文字块
        if partial_rect is not None:
            kept_lines = [b for b in self._line_blocks if not self._rects_intersect(b.bbox, partial_rect)]
            kept_merged = [b for b in self._merged_blocks if not self._rects_intersect(b.bbox, partial_rect)]
            line_blocks = kept_lines + line_blocks
            merged_blocks = kept_merged + merged_blocks

        # 先从本帧保留 + 本地 SQLite 缓存直接导入（零网络请求）
        old_map = {
            b.normalized_text: (b.translation, b.translation_source)
            for b in (self._line_blocks + self._merged_blocks)
            if b.translation
        }
        all_blocks = line_blocks + merged_blocks
        for b in all_blocks:
            if b.normalized_text in old_map:
                b.translation, b.translation_source = old_map[b.normalized_text]
            else:
                cached = self._translator.get_cached_only(b.normalized_text)
                if cached is not None:
                    b.translation, b.translation_source = cached

        self._line_blocks = line_blocks
        self._merged_blocks = merged_blocks
        self._blocks = merged_blocks if self._cfg.merge_paragraphs else line_blocks
        cache_hits = sum(1 for b in self._blocks if b.translation is not None)
        need_fetch = sum(1 for b in self._blocks if b.translation is None)

        self._pending_translations.clear()

        # 若当前正在阅读的文字块未受局部刷新影响（且文本仍在），保持弹窗不闪烁
        keep_hover = False
        if self._hovered_block is not None:
            if self._hovered_block is self._uia_block:
                keep_hover = True
            elif partial_rect is not None and not self._rects_intersect(self._hovered_block.bbox, partial_rect):
                keep_hover = True
            else:
                prev_txt = self._hovered_block.normalized_text
                for b in self._blocks:
                    if b.normalized_text == prev_txt and self._rects_intersect(b.bbox, self._hovered_block.bbox):
                        self._hovered_block = b
                        keep_hover = True
                        break
        if not keep_hover:
            self._hovered_block = None
            self._hover_candidate = None
            self._tooltip.hide()
        self._control_bar.set_status(
            "idle",
            f"已识别 {len(self._blocks)} 块（单行 {len(line_blocks)} · 缓存直导 {cache_hits} · 待翻 {need_fetch}）",
            badge=f"{len(self._blocks)} 块",
        )

        if self._cfg.prefetch_translations:
            cursor = QCursor.pos()
            pending_blocks = [b for b in self._blocks if b.translation is None]
            # 按距离当前鼠标指针从近到远排序
            pending_blocks.sort(key=lambda b: _distance_to_rect(cursor, b.bbox))
            seen: Set[str] = set()
            for b in pending_blocks:
                if b.normalized_text not in seen:
                    seen.add(b.normalized_text)
                    self._request_translation(gen, b, urgent=False)

        self._refresh_highlight(force_repaint=True)

    def _on_ocr_failed(self, err: str) -> None:
        self._ocr_busy = False
        self._last_error = err
        self._control_bar.set_status("error", f"OCR 错误: {err}", badge="错误")
        self._refresh_highlight(force_repaint=True)

    # ---------------- 按距离指针近远排序的后台翻译 ----------------

    def _translation_worker(self) -> None:
        while True:
            with self._queue_cond:
                while not self._stopping and not self._trans_queue:
                    self._queue_cond.wait(timeout=0.5)
                if self._stopping:
                    return

                # 每次出队按 (urgent 优先, 距离指针 - 等待秒数*120 防饿死) 选择一条
                cursor = self._last_cursor_pos
                now = time.monotonic()
                best_key = min(
                    self._trans_queue.keys(),
                    key=lambda k: (
                        0 if self._trans_queue[k][2] else 1,
                        _distance_to_rect(cursor, self._trans_queue[k][1])
                        - max(0.0, now - self._trans_queue[k][3]) * 120.0,
                    ),
                )
                gen, _bbox, _urgent, _enq_ts, bypass = self._trans_queue.pop(best_key)
                if gen != self._generation:
                    continue
                self._in_flight.add(best_key)

            try:
                translated, source = self._translator.translate(best_key, bypass_cache=bypass)
                self.translation_finished.emit(gen, best_key, translated, source, "")
            except Exception as exc:
                self.translation_finished.emit(gen, best_key, "", "", str(exc))
            finally:
                with self._queue_cond:
                    self._in_flight.discard(best_key)

    def _request_translation(
        self, gen: int, block: TextBlock, urgent: bool = True, bypass_cache: bool = False
    ) -> None:
        key = block.normalized_text
        if not key:
            return
        with self._queue_cond:
            if key in self._in_flight:
                return
            existing = self._trans_queue.get(key)
            if existing is not None:
                # 若已在队列中但本次是鼠标悬停紧急请求/强制重译，提升为 urgent 插队
                if (urgent and not existing[2]) or (bypass_cache and not existing[4]):
                    self._trans_queue[key] = (gen, block.bbox, True, existing[3], bypass_cache or existing[4])
                    self._queue_cond.notify()
                return
            self._trans_queue[key] = (gen, block.bbox, urgent, time.monotonic(), bypass_cache)
            self._pending_translations.add(key)
            self._queue_cond.notify()

    def _on_translation_finished(
        self, gen: int, orig_text: str, translated: str, source: str, error: str
    ) -> None:
        self._pending_translations.discard(orig_text)
        if gen != self._generation:
            return
        all_targets = list(self._line_blocks) + list(self._merged_blocks)
        if self._uia_block is not None:
            all_targets.append(self._uia_block)
        if self._hovered_block is not None:
            all_targets.append(self._hovered_block)
        for b in all_targets:
            if b.normalized_text == orig_text:
                if error:
                    b.error = error
                else:
                    b.translation = translated
                    b.translation_source = source
                    b.error = ""
        if self._hovered_block is not None and self._hovered_block.normalized_text == orig_text:
            self._tooltip.show_block(
                self._hovered_block,
                QCursor.pos(),
                loading=False,
                mode_label=self._mode_label(),
            )
        if error:
            self._last_error = f"翻译失败: {error}"
            _log(f"TRANS FAIL: {orig_text[:30]} -> {error}")
        self._refresh_highlight(force_repaint=self._cfg.show_all_boxes)

    def _on_uia_queried(self, seq: int, block: Optional[TextBlock]) -> None:
        if seq != self._uia_seq or not self._enabled or not self._cfg.uia_enabled:
            return
        if block is None or self._translator.should_skip(block.normalized_text):
            self._uia_block = None
            return
        # 复用已翻译结果或本地 SQLite 缓存
        if (
            self._uia_block is not None
            and self._uia_block.normalized_text == block.normalized_text
            and self._uia_block.translation is not None
        ):
            block.translation = self._uia_block.translation
            block.translation_source = self._uia_block.translation_source
        else:
            cached = self._translator.get_cached_only(block.normalized_text)
            if cached is not None:
                block.translation, block.translation_source = cached
        self._uia_block = block

    # ---------------- 悬停检测与显示 ----------------

    def _current_blocks_and_mode(self) -> Tuple[List[TextBlock], str]:
        if _is_key_down(VK_CONTROL):  # Ctrl：单词级精准查词
            return self._line_blocks, "word"
        if _is_key_down(VK_MENU):  # Alt：强制单行/小段
            return self._line_blocks, "line"
        if _is_key_down(VK_SHIFT):  # Shift：强制智能整段
            return self._merged_blocks, "merged"
        if self._cfg.merge_paragraphs:
            return self._merged_blocks, "smart"
        return self._line_blocks, "line"

    def _mode_label(self) -> str:
        if self._active_mode == "word":
            return "词"
        if self._active_mode == "line":
            return "行"
        if self._active_mode == "merged":
            return "段"
        return "段" if (self._hovered_block and self._hovered_block.line_count > 1) else "行"

    def _find_block_at(self, pos: QPoint, blocks: List[TextBlock]) -> Optional[TextBlock]:
        pad = int(self._cfg.hit_padding_px)
        x, y = pos.x(), pos.y()
        best: Optional[TextBlock] = None
        best_area = 10**18
        for b in blocks:
            if b.bbox.contains(x, y, padding=pad):
                area = b.bbox.width * b.bbox.height
                if area < best_area:
                    best_area = area
                    best = b
        return best

    def _on_hover_tick(self) -> None:
        pos = QCursor.pos()
        cursor_moved = pos != self._last_cursor_pos
        self._last_cursor_pos = pos

        active_blocks, mode = self._current_blocks_and_mode()
        mode_changed = mode != self._active_mode
        if mode_changed:
            self._active_mode = mode
            self._blocks = active_blocks

        if not self._enabled or self._selector.isVisible():
            if self._tooltip.isVisible():
                self._tooltip.hide()
            if self._cfg.show_all_boxes and (cursor_moved or mode_changed):
                self._refresh_highlight(force_repaint=True)
            return

        # 优先尝试 Windows UI Automation 免 OCR 直读（若已框选区域则仅在区域内生效）
        in_region = (
            self._region is None
            or self._region.contains(pos.x(), pos.y(), padding=int(self._cfg.hit_padding_px))
        )
        if self._cfg.uia_enabled and self._uia.is_available and in_region:
            if pos != self._uia_last_query_pos or mode != self._uia_last_query_mode:
                self._uia_last_query_pos = QPoint(pos)
                self._uia_last_query_mode = mode
                self._uia_seq = self._uia.query_async(
                    pos.x(),
                    pos.y(),
                    mode,
                    lambda s, b: self.uia_queried.emit(s, b),
                )
        else:
            self._uia_block = None

        hit: Optional[TextBlock] = None
        if (
            self._cfg.uia_enabled
            and self._uia_block is not None
            and in_region
            and self._uia_block.bbox.contains(pos.x(), pos.y(), padding=int(self._cfg.hit_padding_px))
        ):
            hit = self._uia_block
        elif active_blocks:
            hit = self._find_block_at(pos, active_blocks)
            if hit is not None and mode == "word":
                word_blk = _extract_word_block_at(hit, pos)
                if word_blk is not None:
                    # 复用已有单词缓存/译文
                    if (
                        self._hovered_block is not None
                        and self._hovered_block.normalized_text == word_blk.normalized_text
                        and self._hovered_block.translation is not None
                    ):
                        hit = self._hovered_block
                    else:
                        cached = self._translator.get_cached_only(word_blk.normalized_text)
                        if cached is not None:
                            word_blk.translation, word_blk.translation_source = cached
                        hit = word_blk

        if hit is None:
            self._hover_candidate = None
            if self._hovered_block is not None:
                self._hovered_block = None
                self._tooltip.hide()
                self._refresh_highlight(force_repaint=True)
            elif self._cfg.show_all_boxes and (cursor_moved or mode_changed):
                self._refresh_highlight(force_repaint=True)
            return

        # 仍在同一个文字块上：直接跟随指针右下角移动
        if self._hovered_block is hit and not mode_changed:
            if self._tooltip.isVisible():
                self._tooltip.move_near_cursor(pos)
            if self._cfg.show_all_boxes and cursor_moved:
                self._refresh_highlight(force_repaint=True)
            return

        # 新进入某个文字块：应用悬停延迟防抖（按键切换粒度时立即响应）
        now = time.monotonic()
        if self._hover_candidate is not hit:
            self._hover_candidate = hit
            self._hover_enter_ts = now

        delay_s = 0.0 if mode_changed else max(0.0, float(self._cfg.hover_delay_ms) / 1000.0)
        if now - self._hover_enter_ts < delay_s:
            return

        # 触发显示
        self._hovered_block = hit
        self._refresh_highlight(force_repaint=True)

        if hit.translation is not None or hit.error:
            self._tooltip.show_block(hit, pos, loading=False, mode_label=self._mode_label())
        else:
            self._tooltip.show_block(hit, pos, loading=True, mode_label=self._mode_label())
            self._request_translation(self._generation, hit)

    def _build_debug_lines(self) -> List[str]:
        total = len(self._blocks)
        done_cnt = sum(1 for b in self._blocks if b.translation is not None)
        fail_cnt = sum(1 for b in self._blocks if b.error)
        pend_cnt = len(self._pending_translations)
        reg = f"{self._region.left},{self._region.top} ({self._region.width}x{self._region.height})" if self._region else "未框选"
        hit_idx = "无"
        if self._hovered_block is not None:
            for i, b in enumerate(self._blocks, start=1):
                if b is self._hovered_block:
                    hit_idx = f"#{i} ({b.normalized_text[:18]})"
                    break
        state = "识别中..." if self._ocr_busy else ("已暂停" if not self._enabled else "监控中")
        uia_state = "开" if (self._cfg.uia_enabled and self._uia.is_available) else "关"
        lines = [
            "TransCursor2 调试模式  (Ctrl+Shift+B 开关 · 点击穿透)",
            f"状态：{state}  |  UI直读：{uia_state}  |  OCR：{self._ocr_engine.model_info} ({self._last_ocr_ms}ms)",
            f"区域：{reg}",
            f"统计：共 {total} 块  ·  已译 {done_cnt}  ·  翻译中 {pend_cnt}  ·  失败 {fail_cnt}",
            f"鼠标：({self._last_cursor_pos.x()}, {self._last_cursor_pos.y()})  |  命中：{hit_idx}",
        ]
        if self._last_error:
            lines.append(f"最近错误：{self._last_error[:90]}")
        return lines

    def _refresh_highlight(self, force_repaint: bool = False) -> None:
        active_rect = (
            self._hovered_block.bbox
            if (self._cfg.show_highlight_box and self._hovered_block is not None)
            else None
        )
        show_debug = bool(self._cfg.show_all_boxes)
        show_region = bool(show_debug and self._region is not None)
        debug_lines = self._build_debug_lines() if show_debug else []
        self._highlight.update_state(
            active_rect=active_rect,
            show_all=show_debug,
            region_rect=self._region,
            show_region=show_region,
            debug_blocks=self._blocks if show_debug else [],
            debug_info_lines=debug_lines,
            pending_texts=self._pending_translations if show_debug else set(),
            force_repaint=force_repaint,
        )

    def quit(self) -> None:
        self._hover_timer.stop()
        self._monitor_timer.stop()
        self._hotkeys.unregister_all()
        self._uia.stop()
        self._ocr_engine.close()
        self._translator.flush_cache()
        with self._queue_cond:
            self._stopping = True
            self._trans_queue.clear()
            self._queue_cond.notify_all()
        self._tooltip.hide()
        self._highlight.hide()
        self._long_dialog.hide()
        self._control_bar.hide()
        self._tray.hide()
        self._app.quit()
