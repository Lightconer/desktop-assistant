# -*- coding: utf-8 -*-
"""天气小组件：联网获取实时天气，失败时显示降级文案并定时重试。"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout

from ..ui_state import UiState
from ..weather import get_weather
from . import theme as theme_mod
from .base_widget import BaseWidget


class _WeatherWorker(QObject):
    done = Signal(object)

    def __init__(self, city: str):
        super().__init__()
        self.city = city

    def run(self) -> None:
        self.done.emit(get_weather(self.city))


class WeatherWidget(BaseWidget):
    def __init__(self, city: str, key: str = "weather", parent=None,
                 ui: Optional[UiState] = None):
        super().__init__(key, "天气", parent, ui=ui,
                         min_size=(180, 92), default_size=(220, 110))
        self.city = city

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(0)

        self.title_label = QLabel(city)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.temp_label = QLabel("获取中…")
        self.desc_label = QLabel("")
        layout.addWidget(self.title_label, 1)
        layout.addWidget(self.temp_label, 3)
        layout.addWidget(self.desc_label, 1)

        self._thread = None
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.timeout.connect(self.refresh)

        self.apply_settings()
        self.refresh()

    # ------------------------------------------------------------ 外观
    def _apply_theme(self, t: theme_mod.Theme) -> None:
        self.title_label.setStyleSheet(
            f"color:{t.text};font-size:13px;font-weight:bold;background:transparent;")
        self.temp_label.setStyleSheet(
            f"color:{t.text};background:transparent;")
        self.desc_label.setStyleSheet(
            f"color:{t.text_dim};font-size:12px;background:transparent;")
        self._rescale_fonts()

    def _rescale_fonts(self) -> None:
        w = max(1, self.width())
        px = max(18, min(64, int(w * 0.135)))
        f = self.temp_label.font()
        f.setPixelSize(px)
        f.setBold(True)
        self.temp_label.setFont(f)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rescale_fonts()

    # ------------------------------------------------------------ 数据
    def refresh(self) -> None:
        if self._thread is not None:
            return
        self._thread = QThread(self)
        worker = _WeatherWorker(self.city)
        worker.moveToThread(self._thread)
        self._thread.started.connect(worker.run)
        worker.done.connect(self._on_result)
        worker.done.connect(self._thread.quit)
        worker.done.connect(worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.finished.connect(self._clear_thread)
        self._thread.start()

    def stop(self) -> None:
        self._retry.stop()
        th = self._thread
        if th is not None:
            th.quit()
            # 网络超时 6s，等待需覆盖它；超时则断开结果信号，避免迟到结果更新已关闭组件
            if not th.wait(7000):
                try:
                    th.finished.disconnect(self._clear_thread)
                except (RuntimeError, TypeError):
                    pass
            self._thread = None

    def closeEvent(self, event) -> None:
        self.stop()
        super().closeEvent(event)

    def _clear_thread(self) -> None:
        self._thread = None

    def _on_result(self, data) -> None:
        # 关闭后到达的迟到结果直接丢弃
        if not self.isVisible():
            return
        if data:
            self.title_label.setText(f"{data['city']} · {data['desc']}")
            self.temp_label.setText(f"{data['temp']}°C")
            self.desc_label.setText(
                f"湿度 {data['humidity']}%   风速 {data['wind']} km/h")
        else:
            self.temp_label.setText("天气获取失败")
            self.desc_label.setText("将自动重试")
            if self.isVisible():
                self._retry.start(60000)
