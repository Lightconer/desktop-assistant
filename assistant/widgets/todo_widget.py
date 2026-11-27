# -*- coding: utf-8 -*-
"""事项清单小组件：桌面待办事项，支持添加 / 勾选完成 / 删除，JSON 持久化。"""

from __future__ import annotations

from typing import List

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
from .base_widget import BaseWidget


class TodoWidget(BaseWidget):
    def __init__(self, todo_path: str = "", key: str = "todo", parent=None):
        super().__init__(key, "事项清单", parent)
        self.store = TodoStore.for_path(todo_path)
        self.todo_path = self.store.path
        self.items: List[dict] = []
        self._rendering = False
        self.setFixedSize(248, 300)
        self._build_ui()
        self._sync_from_store()
        self.store.subscribe(self._sync_from_store)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        head = QHBoxLayout()
        title = QLabel("事项清单")
        title.setStyleSheet("color:#ffffff;font-size:14px;font-weight:bold;background:transparent;")
        self.count_label = QLabel("")
        self.count_label.setStyleSheet("color:#8fb4dd;font-size:12px;background:transparent;")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.count_label)
        layout.addLayout(head)

        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("添加待办事项…")
        self.input.setStyleSheet(
            "background:rgba(255,255,255,0.12);border:1px solid rgba(255,255,255,0.2);"
            "border-radius:7px;padding:5px 8px;color:#fff;font-size:13px;")
        self.input.returnPressed.connect(self.add_item)
        add_btn = QPushButton("添加")
        add_btn.setStyleSheet(
            "background:#2f6bff;color:#fff;border:none;border-radius:7px;padding:5px 12px;font-size:13px;")
        add_btn.clicked.connect(self.add_item)
        row.addWidget(self.input, 1)
        row.addWidget(add_btn)
        layout.addLayout(row)

        self.list = QListWidget()
        self.list.setStyleSheet(
            "background:rgba(255,255,255,0.08);border:1px solid rgba(255,255,255,0.14);"
            "border-radius:8px;color:#eef4fb;font-size:13px;")
        self.list.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.list, 1)

        self.setStyleSheet("background-color:rgba(20,30,45,0.78);"
                           "border-radius:14px;border:1px solid rgba(255,255,255,0.18);")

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
