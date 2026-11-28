# -*- coding: utf-8 -*-
"""悬浮球：桌面常驻小圆球，显示 CPU 占用，点击弹出快捷菜单。

支持与其它小组件一致的拖动磁吸、位置记忆与主题配色。
"""

from __future__ import annotations

from typing import Callable, List, Optional

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QContextMenuEvent, QPainter
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from ..monitor import shared_monitor
from ..ui_state import UiState
from . import theme as theme_mod
from .interaction import Rect, clamp_rect, snap_offset

BALL_SIZE = 56


class FloatingBall(QWidget):
    """圆形悬浮球。menu_builder(callable) 返回 QMenu 用于右键/单击菜单。"""

    def __init__(self, menu_builder: Optional[Callable[[], QMenu]] = None,
                 parent=None, ui: Optional[UiState] = None):
        super().__init__(parent)
        self.menu_builder = menu_builder
        self.ui = ui
        self._is_widget_card = True      # 让其它组件把它当作磁吸对齐目标
        self._drag_offset = None
        self._press_pos = None
        self._start_pos = None
        self._moved = False
        self._theme = theme_mod.get_theme(ui.theme_key if ui else None)
        self.setFixedSize(BALL_SIZE, BALL_SIZE)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.monitor = shared_monitor()
        self._cpu = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

        self.apply_settings()
        self._restore_position()
        self._tick()
        if self.ui is not None:
            # 主题/透明度变化时自己也跟着刷新，不依赖外部管理器接线
            self.ui.subscribe(self.apply_settings)

    # ------------------------------------------------------------ 外观
    def apply_settings(self) -> None:
        self._theme = theme_mod.get_theme(self.ui.theme_key if self.ui else None)
        self.setWindowOpacity(self.ui.opacity if self.ui else 1.0)
        self.update()

    # ------------------------------------------------------------ 位置
    def _screen_rect(self) -> Rect:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return Rect(0, 0, 1920, 1080)
        g = screen.availableGeometry()
        return Rect(g.x(), g.y(), g.width(), g.height())

    def _other_rects(self) -> List[Rect]:
        rects: List[Rect] = []
        for w in QApplication.topLevelWidgets():
            if w is self or not w.isVisible():
                continue
            if not (getattr(w, "_is_widget_card", False)):
                continue
            g = w.frameGeometry()
            rects.append(Rect(g.x(), g.y(), g.width(), g.height()))
        return rects

    def _restore_position(self) -> None:
        screen = self._screen_rect()
        saved = self.ui.load_geometry("ball") if self.ui else None
        if saved is not None:
            r = clamp_rect(Rect(saved.x, saved.y, BALL_SIZE, BALL_SIZE), screen)
        else:
            r = clamp_rect(
                Rect(screen.right - BALL_SIZE - 14,
                     screen.top + int(screen.h * 0.55),
                     BALL_SIZE, BALL_SIZE), screen)
        self.move(r.x, r.y)

    def _persist_position(self) -> None:
        if self.ui is not None:
            self.ui.save_geometry("ball", self.x(), self.y(), BALL_SIZE, BALL_SIZE)

    # ------------------------------------------------------------ 数据/绘制
    def set_menu_builder(self, builder: Callable[[], QMenu]) -> None:
        self.menu_builder = builder

    def _tick(self) -> None:
        s = self.monitor.snapshot()
        self._cpu = s.cpu_percent if self.monitor.available else 0.0
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        base = QColor(*theme_mod.parse_color(self._theme.accent))
        base.setAlpha(238)
        painter.setBrush(base)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(2, 2, self.width() - 4, self.height() - 4)

        rect = QRectF(7, 7, self.width() - 14, self.height() - 14)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QColor(255, 255, 255, 120))
        painter.drawArc(rect, 0, 360 * 16)
        painter.setPen(QColor(255, 255, 255, 255))
        painter.drawArc(rect, 90 * 16,
                        -int(360 * 16 * min(max(self._cpu, 0), 100) / 100))

        painter.setPen(QColor(255, 255, 255))
        font = painter.font()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{self._cpu:.0f}%")
        painter.end()

    # ------------------------------------------------------------ 拖动
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._drag_offset = self._press_pos - self.frameGeometry().topLeft()
            self._start_pos = self.frameGeometry().topLeft()
            self._moved = False
            self.raise_()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if (self._press_pos is not None and self._drag_offset is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            pos = event.globalPosition().toPoint() - self._drag_offset
            if self._start_pos is not None and \
                    (pos - self._start_pos).manhattanLength() > 3:
                self._moved = True
            target = Rect(pos.x(), pos.y(), BALL_SIZE, BALL_SIZE)
            if self.ui is not None and self.ui.snap:
                dx, dy, _sx, _sy = snap_offset(target, self._screen_rect(),
                                               self._other_rects(),
                                               self.ui.snap_distance)
                target = target.moved(target.x + dx, target.y + dy)
            self.move(target.x, target.y)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._press_pos is not None and event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = None
            self._drag_offset = None
            r = clamp_rect(Rect(self.x(), self.y(), BALL_SIZE, BALL_SIZE),
                           self._screen_rect())
            self.move(r.x, r.y)
            self._persist_position()
            if not self._moved:
                self._show_menu(event.globalPos())
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self._show_menu(event.globalPos())

    def closeEvent(self, event) -> None:
        if self.ui is not None:
            self.ui.unsubscribe(self.apply_settings)
        super().closeEvent(event)

    def _show_menu(self, global_pos) -> None:
        if self.menu_builder:
            menu = self.menu_builder()
            if menu:
                # exec 返回后及时释放临时菜单，避免每次弹出都累积一个 QMenu
                menu.exec(global_pos)
                menu.deleteLater()
