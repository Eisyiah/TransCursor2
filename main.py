from __future__ import annotations

import ctypes
import os
import sys

# 加快 PaddleX / PaddleOCR 启动，避免阻塞联网检查
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault("DISABLE_MODEL_SOURCE_CHECK", "True")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox

from anontranslator.ui.app import AnonTranslatorApp

_ERROR_ALREADY_EXISTS = 183


def _acquire_single_instance_mutex():
    """防止误双击启动多个实例导致浮框重叠与全局热键冲突"""
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "TransCursor2_SingleInstance_Mutex")
        if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
            if handle:
                kernel32.CloseHandle(handle)
            return None
        return handle
    except Exception:
        return True


def main() -> int:
    # 启用高 DPI 缩放一致性
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("TransCursor2")

    mutex = _acquire_single_instance_mutex()
    if mutex is None:
        QMessageBox.information(
            None,
            "TransCursor2",
            "TransCursor2 已经在运行中，请查看屏幕浮框或右下角系统托盘图标。",
        )
        return 0

    controller = AnonTranslatorApp(app)
    _ = controller  # 保持引用
    try:
        return app.exec()
    finally:
        if isinstance(mutex, int):
            try:
                ctypes.windll.kernel32.CloseHandle(mutex)
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
