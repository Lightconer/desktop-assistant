# -*- coding: utf-8 -*-
"""系统监控小组件：CPU / 内存 / 磁盘 / 网速，秒级刷新。"""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel, QVBoxLayout

from ..monitor import shared_monitor
from ..ui_state import UiState
from . import theme as theme_mod
from .base_widget import BaseWidget


class MonitorWidget(BaseWidget):
    def __init__(self, key: str = "monitor", parent=None,
                 ui: Optional[UiState] = None):
        super().__init__(key, "系统监控", parent, ui=ui,
                         min_size=(190, 110), default_size=(210, 120))
        self.monitor = shared_monitor()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(2)
        self.title_label = QLabel("系统状态")
        layout.addWidget(self.title_label)

        self._rows: List[QLabel] = []
        for _ in range(4):
            lb = QLabel("-")
            layout.addWidget(lb)
            self._rows.append(lb)
        self.cpu_label, self.mem_label, self.disk_label, self.net_label = self._rows

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(1000)

        self.apply_settings()
        self._refresh()

    # ------------------------------------------------------------ 外观
    def _apply_theme(self, t: theme_mod.Theme) -> None:
        self.title_label.setStyleSheet(
            f"color:{t.text};font-size:12px;font-weight:bold;background:transparent;")
        for lb in self._rows:
            lb.setStyleSheet(f"color:{t.text};background:transparent;")
        self._rescale_fonts()

    def _rescale_fonts(self) -> None:
        h = max(1, self.height())
        px = max(10, min(18, int(h * 0.10)))
        for lb in self._rows:
            f = lb.font()
            f.setPixelSize(px)
            lb.setFont(f)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rescale_fonts()

    # ------------------------------------------------------------ 数据
    def _refresh(self) -> None:
        s = self.monitor.snapshot()
        if not self.monitor.available:
            self.cpu_label.setText("系统监控：需要安装 psutil")
            return
        self.cpu_label.setText(f"CPU  {s.cpu_percent:5.1f}%")
        self.mem_label.setText(
            f"内存 {s.mem_percent:5.1f}%  ({s.mem_used_gb:.1f}/{s.mem_total_gb:.1f}G)")
        self.disk_label.setText(f"磁盘 {s.disk_percent:5.1f}%")
        self.net_label.setText(
            f"网速  ↑{s.net_up_kbs/1024:5.1f}  ↓{s.net_down_kbs/1024:5.1f} MB/s")
