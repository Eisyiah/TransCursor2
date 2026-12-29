from __future__ import annotations

import os
import sys

# 加快 PaddleX / PaddleOCR 启动，避免阻塞联网检查
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault("DISABLE_MODEL_SOURCE_CHECK", "True")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from anontranslator.ui.app import AnonTranslatorApp


def main() -> int:
    # 启用高 DPI 缩放一致性
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("TransCursor2")
    controller = AnonTranslatorApp(app)
    _ = controller  # 保持引用
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
