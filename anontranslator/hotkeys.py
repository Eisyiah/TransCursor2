from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Callable, Dict, Tuple

from PyQt6.QtCore import QAbstractNativeEventFilter, QObject, pyqtSignal

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_VK_MAP: Dict[str, int] = {
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): ord(str(d)) for d in range(10)},
    **{f"F{i}": 0x70 + (i - 1) for i in range(1, 13)},
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "ESC": 0x1B,
}


def parse_hotkey(spec: str) -> Tuple[int, int]:
    """将 'Ctrl+Shift+O' 解析为 (modifiers, vk_code)"""
    mods = MOD_NOREPEAT
    vk = 0
    for part in spec.split("+"):
        token = part.strip().upper()
        if token in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif token == "SHIFT":
            mods |= MOD_SHIFT
        elif token == "ALT":
            mods |= MOD_ALT
        elif token in ("WIN", "META", "SUPER"):
            mods |= MOD_WIN
        elif token in _VK_MAP:
            vk = _VK_MAP[token]
    if vk == 0:
        raise ValueError(f"无法解析热键: {spec}")
    return mods, vk


class _HotkeyEventFilter(QAbstractNativeEventFilter):
    def __init__(self, manager: "GlobalHotkeyManager") -> None:
        super().__init__()
        self._manager = manager

    def nativeEventFilter(self, event_type, message):  # type: ignore[override]
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY:
                hotkey_id = int(msg.wParam)
                self._manager._dispatch(hotkey_id)
                return True, 0
        return False, 0


class GlobalHotkeyManager(QObject):
    """基于 Win32 RegisterHotKey 的全局热键管理器（无需管理员权限）"""

    hotkey_triggered = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._user32 = ctypes.windll.user32
        self._next_id = 100
        self._id_to_name: Dict[int, str] = {}
        self._name_to_id: Dict[str, int] = {}
        self._filter = _HotkeyEventFilter(self)
        self._installed = False

    def install(self, app) -> None:
        if not self._installed:
            app.installNativeEventFilter(self._filter)
            self._installed = True

    def register(self, name: str, spec: str) -> bool:
        self.unregister(name)
        try:
            mods, vk = parse_hotkey(spec)
        except ValueError:
            return False
        hk_id = self._next_id
        self._next_id += 1
        ok = bool(self._user32.RegisterHotKey(None, hk_id, mods, vk))
        if ok:
            self._id_to_name[hk_id] = name
            self._name_to_id[name] = hk_id
        return ok

    def unregister(self, name: str) -> None:
        hk_id = self._name_to_id.pop(name, None)
        if hk_id is not None:
            self._id_to_name.pop(hk_id, None)
            self._user32.UnregisterHotKey(None, hk_id)

    def unregister_all(self) -> None:
        for name in list(self._name_to_id.keys()):
            self.unregister(name)

    def _dispatch(self, hk_id: int) -> None:
        name = self._id_to_name.get(hk_id)
        if name:
            self.hotkey_triggered.emit(name)
