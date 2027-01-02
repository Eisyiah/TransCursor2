from __future__ import annotations

import time
from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)


class HistoryDialog(QDialog):
    """简洁复古明亮风翻译历史与纠错写回窗口"""

    translation_updated = pyqtSignal(str, str)  # (orig_text, new_translated)

    def __init__(self, translator, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("TransCursor2 翻译历史与纠错")
        self.resize(740, 520)
        self._translator = translator
        self._rows: list = []
        self._current_row: Optional[tuple] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # 搜索栏
        top_row = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("搜索原文或译文...")
        self._search.textChanged.connect(self._reload)
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self._reload)
        top_row.addWidget(self._search, 1)
        top_row.addWidget(refresh_btn)
        root.addLayout(top_row)

        # 主体：左列表 + 右编辑区
        body = QHBoxLayout()
        body.setSpacing(12)

        self._list = QListWidget()
        self._list.currentRowChanged.connect(self._on_select)
        body.addWidget(self._list, 5)

        right = QVBoxLayout()
        right.setSpacing(8)

        self._meta = QLabel("点击左侧任意一条记录即可查看或手动修正译文")
        self._meta.setObjectName("metaLbl")
        right.addWidget(self._meta)

        right.addWidget(QLabel("原文："))
        self._orig_edit = QPlainTextEdit()
        self._orig_edit.setReadOnly(True)
        self._orig_edit.setMaximumHeight(110)
        self._orig_edit.setObjectName("origBox")
        right.addWidget(self._orig_edit)

        right.addWidget(QLabel("译文（可直接修改并写回缓存）："))
        self._trans_edit = QPlainTextEdit()
        right.addWidget(self._trans_edit, 1)

        action_row = QHBoxLayout()
        del_btn = QPushButton("删除该条")
        del_btn.clicked.connect(self._on_delete)
        save_btn = QPushButton("保存并写回缓存")
        save_btn.setObjectName("primaryBtn")
        save_btn.clicked.connect(self._on_save)
        action_row.addWidget(del_btn)
        action_row.addStretch()
        action_row.addWidget(save_btn)
        right.addLayout(action_row)

        body.addLayout(right, 6)
        root.addLayout(body, 1)

        self.setStyleSheet(
            """
            QDialog {
                background-color: #f6f1e6;
                color: #2c241b;
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
                font-size: 9.5pt;
            }
            QLabel#metaLbl { color: #70604f; font-size: 8.5pt; }
            QLineEdit, QPlainTextEdit, QListWidget {
                background-color: #fffdf8;
                color: #2c241b;
                border: 1px solid #c7b99e;
                border-radius: 4px;
                padding: 5px 8px;
                outline: 0;
            }
            QPlainTextEdit#origBox { background-color: #f1eadb; color: #5b4c3d; }
            QListWidget::item { padding: 6px 8px; border-radius: 3px; }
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
        self._reload()

    def _reload(self) -> None:
        self._list.clear()
        self._current_row = None
        self._rows = self._translator.recent_translations(limit=150, query=self._search.text())
        for row in self._rows:
            _key, orig, trans, src, hits, _ts = row
            o_short = orig.replace("\n", " ")[:28]
            t_short = trans.replace("\n", " ")[:26]
            item = QListWidgetItem(f"{o_short}\n→ {t_short}")
            item.setToolTip(f"来源: {src} | 命中: {hits} 次")
            self._list.addItem(item)
        if self._rows:
            self._list.setCurrentRow(0)
        else:
            self._orig_edit.clear()
            self._trans_edit.clear()
            self._meta.setText("暂无匹配的翻译历史记录")

    def _on_select(self, idx: int) -> None:
        if idx < 0 or idx >= len(self._rows):
            self._current_row = None
            return
        row = self._rows[idx]
        self._current_row = row
        _key, orig, trans, src, hits, ts = row
        ts_str = time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else ""
        self._meta.setText(f"来源：{src}  ·  命中 {hits} 次  ·  更新于 {ts_str}")
        self._orig_edit.setPlainText(orig)
        self._trans_edit.setPlainText(trans)

    def _on_save(self) -> None:
        if self._current_row is None:
            return
        key, orig, _old_trans, _src, _hits, _ts = self._current_row
        new_trans = self._trans_edit.toPlainText().strip()
        if not new_trans:
            QMessageBox.warning(self, "提示", "译文不能为空。")
            return
        if self._translator.update_cached_translation(key, new_trans):
            self.translation_updated.emit(orig, new_trans)
            self._reload()
            QMessageBox.information(self, "已更新", "修正后的译文已写回本地缓存，下次见到将直接使用。")

    def _on_delete(self) -> None:
        if self._current_row is None:
            return
        key = self._current_row[0]
        if self._translator.delete_cached_translation(key):
            self._reload()
