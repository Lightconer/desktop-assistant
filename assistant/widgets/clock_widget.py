# -*- coding: utf-8 -*-
"""时钟小组件：时间 + 日期 + 农历，字体随窗口大小自动缩放。"""

from __future__ import annotations

import time
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QLabel, QMenu, QVBoxLayout

from ..lunar import solar_to_lunar
from ..ui_state import UiState
from . import theme as theme_mod
from .base_widget import BaseWidget


class ClockWidget(BaseWidget):
    def __init__(self, key: str = "clock", big: bool = False,
                 on_big_change: Optional[Callable[[bool], None]] = None,
                 parent=None, ui: Optional[UiState] = None):
        big_flag = bool(big)
        default = (300, 152) if big_flag else (190, 108)
        super().__init__(key, "时钟", parent, ui=ui,
                         min_size=(150, 78), default_size=default)
        self.big = big_flag
        self.on_big_change = on_big_change

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(0)

        self.time_label = QLabel("--:--:--")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.date_label = QLabel("")
        self.date_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lunar_label = QLabel("")
        self.lunar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.time_label, 3)
        layout.addWidget(self.date_label, 1)
        layout.addWidget(self.lunar_label, 1)

        self._lunar_cache: tuple = ("", "")
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

        self.apply_settings()
        self._tick()

    # ------------------------------------------------------------ 外观
    def _apply_theme(self, t: theme_mod.Theme) -> None:
        self.time_label.setStyleSheet(
            f"color:{t.text};background:transparent;")
        self.date_label.setStyleSheet(
            f"color:{t.text};background:transparent;")
        self.lunar_label.setStyleSheet(
            f"color:{t.text_dim};background:transparent;")
        self._rescale_fonts()

    def _rescale_fonts(self) -> None:
        h = max(1, self.height())
        time_px = max(16, min(140, int(h * 0.36)))
        date_px = max(9, min(26, int(h * 0.115)))
        lunar_px = max(8, min(24, int(h * 0.10)))

        f = self.time_label.font()
        f.setPixelSize(time_px)
        f.setBold(True)
        self.time_label.setFont(f)

        f = self.date_label.font()
        f.setPixelSize(date_px)
        f.setBold(False)
        self.date_label.setFont(f)

        f = self.lunar_label.font()
        f.setPixelSize(lunar_px)
        f.setBold(False)
        self.lunar_label.setFont(f)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rescale_fonts()

    # ------------------------------------------------------------ 内容
    def _tick(self) -> None:
        now = time.localtime()
        self.time_label.setText(time.strftime("%H:%M:%S", now))
        self.date_label.setText(time.strftime("%Y年%m月%d日 %A", now))
        # 农历一天只算一次，避免每秒重复换算
        date_key = time.strftime("%Y-%m-%d", now)
        if date_key != self._lunar_cache[0]:
            lunar = solar_to_lunar(now.tm_year, now.tm_mon, now.tm_mday)
            text = (f"{lunar.ganzhi_year}{lunar.zodiac}年 · {lunar.display()}"
                    if lunar else "")
            self._lunar_cache = (date_key, text)
        self.lunar_label.setText(self._lunar_cache[1])

    def set_big(self, big: bool) -> None:
        if big == self.big:
            return
        self.big = big
        w, h = (300, 152) if big else (190, 108)
        self.resize(w, h)
        self._rescale_fonts()
        self._persist_geometry()

    # ------------------------------------------------------------ 菜单
    def _extra_menu(self, menu: QMenu) -> None:
        self._act_big = QAction("大字体显示", menu)
        self._act_big.triggered.connect(self._toggle_big)
        menu.addAction(self._act_big)

    def _sync_extra_menu(self) -> None:
        act = getattr(self, "_act_big", None)
        if act is not None:
            act.setText("常规字体" if self.big else "大字体显示")

    def _toggle_big(self) -> None:
        self.set_big(not self.big)
        if self.on_big_change:
            try:
                self.on_big_change(self.big)
            except Exception:  # noqa: BLE001 回调失败不影响组件本身
                pass
