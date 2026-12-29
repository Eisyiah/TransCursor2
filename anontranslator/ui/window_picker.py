from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from typing import List, Optional, Tuple

import win32gui
import win32process
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from anontranslator.models import Rect
from anontranslator.screen_capture import physical_to_logical

_DWMWA_EXTENDED_FRAME_BOUNDS = 9


def get_window_logical_rect(hwnd: int) -> Optional[Rect]:
    """获取窗口在 Qt 逻辑坐标系下的精确可见矩形（去除 Win10/11 隐形阴影边框，支持混合 DPI）"""
    if not hwnd or not win32gui.IsWindow(hwnd) or not win32gui.IsWindowVisible(hwnd):
        return None
    if win32gui.IsIconic(hwnd):
        return None

    l = t = r = b = 0
    got_dwm = False
    try:
        rect_c = wintypes.RECT()
        res = ctypes.windll.dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd),
            wintypes.DWORD(_DWMWA_EXTENDED_FRAME_BOUNDS),
            ctypes.byref(rect_c),
            ctypes.sizeof(rect_c),
        )
        if res == 0:
            l, t, r, b = rect_c.left, rect_c.top, rect_c.right, rect_c.bottom
            got_dwm = True
    except Exception:
        pass

    if not got_dwm:
        try:
            l, t, r, b = win32gui.GetWindowRect(hwnd)
        except Exception:
            return None

    pw, ph = r - l, b - t
    if pw < 32 or ph < 32:
        return None
    return physical_to_logical(Rect(l, t, pw, ph))


def list_visible_windows() -> List[Tuple[int, str]]:
    """列出当前可见的顶层窗口 (hwnd, title)，排除自身进程与空标题窗口"""
    my_pid = os.getpid()
    found: List[Tuple[int, str]] = []

    def _cb(hwnd, _extra) -> bool:
        if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
            return True
        title = (win32gui.GetWindowText(hwnd) or "").strip()
        if not title:
            return True
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid == my_pid:
                return True
        except Exception:
            pass
        try:
            l, t, r, b = win32gui.GetWindowRect(hwnd)
            if r - l < 120 or b - t < 80:
                return True
        except Exception:
            return True
        found.append((int(hwnd), title))
        return True

    win32gui.EnumWindows(_cb, None)
    return found


class WindowPickerDialog(QDialog):
    """简洁复古明亮风格窗口选择对话框"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("选择要绑定翻译的窗口")
        self.resize(480, 400)
        self.selected_hwnd: Optional[int] = None
        self.selected_title: str = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        hint = QLabel("双击或选中一个窗口，识别区域会自动跟随该窗口移动和缩放：")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(self._on_accept)
        layout.addWidget(self._list, 1)

        btn_row = QHBoxLayout()
        refresh_btn = QPushButton("刷新列表")
        refresh_btn.clicked.connect(self._populate)
        btn_row.addWidget(refresh_btn)
        btn_row.addStretch()
        cancel_btn = QPushButton("取消")
        ok_btn = QPushButton("绑定窗口")
        ok_btn.setObjectName("primaryBtn")
        cancel_btn.clicked.connect(self.reject)
        ok_btn.clicked.connect(self._on_accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)

        self.setStyleSheet(
            """
            QDialog {
                background-color: #f6f1e6;
                color: #2c241b;
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                font-size: 9.5pt;
            }
            QListWidget {
                background-color: #fffdf8;
                border: 1px solid #c7b99e;
                border-radius: 4px;
                padding: 4px;
                outline: 0;
            }
            QListWidget::item {
                padding: 7px 10px;
                border-radius: 3px;
                color: #2c241b;
            }
            QListWidget::item:hover { background-color: #efe6d4; }
            QListWidget::item:selected {
                background-color: #e6d6bc;
                color: #8f361e;
                font-weight: 600;
            }
            QPushButton {
                background-color: #fffdf8;
                color: #362c22;
                border: 1px solid #bfb095;
                border-radius: 4px;
                padding: 6px 14px;
            }
            QPushButton:hover { background-color: #efe6d4; }
            QPushButton#primaryBtn {
                background-color: #b34a2e;
                border-color: #8f361e;
                color: #fffaf2;
                font-weight: 600;
            }
            QPushButton#primaryBtn:hover { background-color: #c25537; }
            """
        )
        self._populate()

    def _populate(self) -> None:
        self._list.clear()
        for hwnd, title in list_visible_windows():
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, hwnd)
            self._list.addItem(item)
        if self._list.count() > 0:
            self._list.setCurrentRow(0)

    def _on_accept(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        self.selected_hwnd = int(item.data(Qt.ItemDataRole.UserRole))
        self.selected_title = item.text()
        self.accept()
