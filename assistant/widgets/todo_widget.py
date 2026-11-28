# -*- coding: utf-8 -*-
"""事项清单小组件：桌面待办事项，支持添加 / 勾选完成，JSON 持久化。"""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..todo_store import TodoStore
from ..ui_state import UiState
from . import theme as theme_mod
from .base_widget import BaseWidget


class TodoWidget(BaseWidget):
    def __init__(self, todo_path: str = "", key: str = "todo", parent=None,
                 ui: Optional[UiState] = None):
        super().__init__(key, "事项清单", parent, ui=ui,
                         min_size=(210, 200), default_size=(248, 300))
        self.store = TodoStore.for_path(todo_path)
        self.todo_path = self.store.path
        self.items: List[dict] = []
        self._rendering = False
        self._build_ui()
        self.apply_settings()
        self._sync_from_store()
        self.store.subscribe(self._sync_from_store)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        head = QHBoxLayout()
        self.title_label = QLabel("事项清单")
        self.count_label = QLabel("")
        head.addWidget(self.title_label)
        head.addStretch(1)
        head.addWidget(self.count_label)
        layout.addLayout(head)

        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("添加待办事项…")
        self.input.returnPressed.connect(self.add_item)
        self.add_btn = QPushButton("添加")
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.clicked.connect(self.add_item)
        row.addWidget(self.input, 1)
        row.addWidget(self.add_btn)
        layout.addLayout(row)

        self.list = QListWidget()
        self.list.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.list, 1)

    # ------------------------------------------------------------ 外观
    def _apply_theme(self, t: theme_mod.Theme) -> None:
        self.title_label.setStyleSheet(
            f"color:{t.text};font-size:14px;font-weight:bold;background:transparent;")
        self.count_label.setStyleSheet(
            f"color:{t.text_dim};font-size:12px;background:transparent;")
        self.add_btn.setStyleSheet(
            f"QPushButton{{background:{t.accent};color:#ffffff;border:none;"
            f"border-radius:7px;padding:5px 12px;font-size:13px;}}"
            f"QPushButton:hover{{background:{t.accent};}}")

    # ------------------------------------------------------------ 数据
    def add_item(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        self.input.clear()
        self.store.add(text)   # 广播后两个视图同步刷新

    def _add_list_row(self, idx: int) -> None:
        item_data = self.items[idx]
        item = QListWidgetItem(item_data["text"])
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if item_data["done"]
                           else Qt.CheckState.Unchecked)
        self.list.addItem(item)

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        if self._rendering:
            return
        idx = self.list.row(item)
        if 0 <= idx < len(self.items):
            self.store.set_done(idx, item.checkState() == Qt.CheckState.Checked)

    def _update_count(self) -> None:
        left = sum(1 for it in self.items if not it["done"])
        self.count_label.setText(f"待办 {left} · 共 {len(self.items)}")

    def _render(self) -> None:
        self._rendering = True
        try:
            self.list.clear()
            for i in range(len(self.items)):
                self._add_list_row(i)
            self._update_count()
        finally:
            self._rendering = False

    def _sync_from_store(self) -> None:
        self.items = self.store.snapshot()
        self._render()

    def closeEvent(self, event) -> None:
        self.store.unsubscribe(self._sync_from_store)
        super().closeEvent(event)
