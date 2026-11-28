# -*- coding: utf-8 -*-
"""桌面小组件基类。

提供桌面小组件的通用交互：
- 无边框半透明置顶窗口，卡片背景用 QPainter 自绘（渐变 + 顶部高光 + 描边）
- 拖动移动，拖动过程中按阈值磁吸到屏幕边缘与其他组件边缘/对齐
- 八方向拖动边角调整窗口大小（带光标反馈与最小尺寸）
- 位置与大小自动记忆，重启后恢复；重置于默认位置
- 右键菜单：置顶 / 锁定位置 / 磁吸 / 主题皮肤 / 不透明度 / 重置 / 关闭
"""

from __future__ import annotations

import weakref
from typing import List, Optional, Tuple

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QActionGroup,
    QBrush,
    QColor,
    QContextMenuEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from ..ui_state import UiState
from . import theme as theme_mod
from .interaction import Rect, clamp_rect, hit_zone, resized, snap_offset, zone_to_cursor

RESIZE_MARGIN = 7

_CURSOR_MAP = {
    "arrow": Qt.CursorShape.ArrowCursor,
    "vsplit": Qt.CursorShape.SizeVerCursor,
    "hsplit": Qt.CursorShape.SizeHorCursor,
    "bdresize": Qt.CursorShape.SizeBDiagCursor,
    "fdsize": Qt.CursorShape.SizeFDiagCursor,
}


class BaseWidget(QWidget):
    """可拖动、可缩放、可磁吸、可换肤的桌面小组件基类。"""

    closeRequested = Signal(str)

    # 已创建的组件集合：切换主题/透明度时统一刷新
    _live: "weakref.WeakSet[BaseWidget]" = weakref.WeakSet()
    _place_index = 0

    def __init__(self, key: str, title: str, parent=None, *,
                 ui: Optional[UiState] = None,
                 resizable: bool = True,
                 min_size: Tuple[int, int] = (180, 100),
                 default_size: Optional[Tuple[int, int]] = None,
                 radius: Optional[int] = None):
        super().__init__(parent)
        self.key = key
        self.ui = ui
        self._resizable = bool(resizable)
        self._min_size = (int(min_size[0]), int(min_size[1]))
        self._default_size = (int(default_size[0]), int(default_size[1])) \
            if default_size else self._min_size
        self._radius_cfg = radius
        self._radius = int(radius if radius is not None else 16)

        self._zone = ""
        self._press_pos: Optional[QPoint] = None
        self._start_rect: Optional[Rect] = None
        self._snap_flags: Tuple[bool, bool] = (False, False)
        self._locked = False
        self._on_top = True
        self._theme = theme_mod.get_theme(ui.theme_key if ui else None)
        self._c_bg_top = QColor(*theme_mod.parse_color(self._theme.bg_top))
        self._c_bg_bottom = QColor(*theme_mod.parse_color(self._theme.bg_bottom))
        self._c_border = QColor(*theme_mod.parse_color(self._theme.border))
        self._c_accent = QColor(*theme_mod.parse_color(self._theme.accent))

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setWindowTitle(title)
        self.setMinimumSize(*self._min_size)
        if not self._resizable:
            self.setMaximumSize(*self._min_size)
        self.resize(*self._default_size)
        self._restore_geometry()

        BaseWidget._live.add(self)

    # ------------------------------------------------------------ 外观
    def apply_settings(self) -> None:
        """应用主题、透明度与子控件样式（主题切换后由管理器统一调用）。"""
        t = theme_mod.get_theme(self.ui.theme_key if self.ui else None)
        self._theme = t
        self._c_bg_top = QColor(*theme_mod.parse_color(t.bg_top))
        self._c_bg_bottom = QColor(*theme_mod.parse_color(t.bg_bottom))
        self._c_border = QColor(*theme_mod.parse_color(t.border))
        self._c_accent = QColor(*theme_mod.parse_color(t.accent))
        self._radius = int(self._radius_cfg if self._radius_cfg is not None else t.radius)
        self.setStyleSheet(theme_mod.controls_qss(t, self._radius))
        self.setWindowOpacity(self.ui.opacity if self.ui else 1.0)
        self._apply_theme(t)
        self.update()

    def _apply_theme(self, t: theme_mod.Theme) -> None:
        """子类按主题调整自身标签配色与字号。"""

    def tone(self, name: str) -> str:
        """取当前主题里的颜色字符串（子类构造样式表时使用）。"""
        return getattr(self._theme, name, self._theme.text)

    @classmethod
    def refresh_all(cls) -> None:
        for w in list(cls._live):
            try:
                w.apply_settings()
            except RuntimeError:
                # 底层 C++ 对象已销毁（窗口关闭），忽略
                cls._live.discard(w)

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = float(self._radius)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)

        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        grad.setColorAt(0.0, self._c_bg_top)
        grad.setColorAt(1.0, self._c_bg_bottom)
        painter.fillPath(path, QBrush(grad))

        # 顶部高光：让卡片有玻璃质感，浅色主题更明显一点
        sheen = QLinearGradient(
            rect.topLeft(),
            QPointF(rect.left(), rect.top() + rect.height() * 0.45))
        sheen.setColorAt(0.0, QColor(255, 255, 255, self._theme.sheen_alpha()))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.save()
        painter.setClipPath(path)
        painter.fillRect(rect, QBrush(sheen))
        painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(self._c_border, 1))
        painter.drawPath(path)

        # 磁吸成功时描一圈强调色，给出「已吸附」的即时反馈
        if self._snap_flags[0] or self._snap_flags[1]:
            painter.setPen(QPen(self._c_accent, 2))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1),
                                    radius - 1, radius - 1)

    # ------------------------------------------------------------ 鼠标交互
    def _zone_at(self, pos: QPoint) -> str:
        if not self._resizable or self._locked:
            return ""
        return hit_zone(pos.x(), pos.y(), self.width(), self.height(), RESIZE_MARGIN)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._locked:
            self._press_pos = event.globalPosition().toPoint()
            self._start_rect = Rect(self.x(), self.y(), self.width(), self.height())
            self._zone = self._zone_at(event.position().toPoint())
            self.raise_()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._press_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.globalPosition().toPoint() - self._press_pos
            if self._zone and self._start_rect is not None:
                r = resized(self._start_rect, self._zone, delta.x(), delta.y(),
                            self._min_size[0], self._min_size[1])
                self.setGeometry(r.x, r.y, r.w, r.h)
                self._set_snap_flags(False, False)
            elif self._start_rect is not None:
                moved = self._start_rect.moved(self._start_rect.x + delta.x(),
                                               self._start_rect.y + delta.y())
                self._apply_snap(moved)
            event.accept()
            return
        if self._resizable and not self._locked:
            zone = hit_zone(event.position().x(), event.position().y(),
                            self.width(), self.height(), RESIZE_MARGIN)
            self.setCursor(_CURSOR_MAP.get(zone_to_cursor(zone),
                                           Qt.CursorShape.ArrowCursor))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._press_pos is not None:
            self._press_pos = None
            self._zone = ""
            self._set_snap_flags(False, False)
            self._keep_on_screen()
            self._persist_geometry()
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:
        if self._press_pos is None:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().leaveEvent(event)

    # ------------------------------------------------------------ 磁吸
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
            if not (isinstance(w, BaseWidget) or getattr(w, "_is_widget_card", False)):
                continue
            g = w.frameGeometry()
            rects.append(Rect(g.x(), g.y(), g.width(), g.height()))
        return rects

    def _apply_snap(self, target: Rect) -> None:
        if self.ui is not None and not self.ui.snap:
            self.setGeometry(target.x, target.y, target.w, target.h)
            self._set_snap_flags(False, False)
            return
        threshold = self.ui.snap_distance if self.ui is not None else 0
        dx, dy, sx, sy = snap_offset(target, self._screen_rect(),
                                     self._other_rects(), threshold)
        self.setGeometry(target.x + dx, target.y + dy, target.w, target.h)
        self._set_snap_flags(sx, sy)

    def _set_snap_flags(self, sx: bool, sy: bool) -> None:
        if (sx, sy) != self._snap_flags:
            self._snap_flags = (sx, sy)
            self.update()

    # ------------------------------------------------------------ 几何记忆
    def _restore_geometry(self) -> None:
        rect = self.ui.load_geometry(self.key) if self.ui else None
        if rect is None:
            self._auto_place()
            return
        clamped = clamp_rect(rect, self._screen_rect())
        if clamped.w < self._min_size[0] or clamped.h < self._min_size[1]:
            clamped = Rect(clamped.x, clamped.y, self._min_size[0], self._min_size[1])
        self.setGeometry(clamped.x, clamped.y, clamped.w, clamped.h)

    def _auto_place(self) -> None:
        """没有历史位置时按序级联摆放，避免多个组件叠在一起。"""
        screen = self._screen_rect()
        idx = BaseWidget._place_index
        BaseWidget._place_index += 1
        offset = (idx % 6) * 28
        x = screen.left + 48 + offset
        y = screen.top + 72 + offset
        r = clamp_rect(Rect(x, y, self.width(), self.height()), screen)
        self.move(r.x, r.y)

    def _persist_geometry(self) -> None:
        if self.ui is None:
            return
        self.ui.save_geometry(self.key, self.x(), self.y(), self.width(), self.height())

    def save_geometry(self) -> None:
        """把当前位置与大小写入配置（停靠等程序内调整后调用）。"""
        self._persist_geometry()

    def _keep_on_screen(self) -> None:
        r = clamp_rect(Rect(self.x(), self.y(), self.width(), self.height()),
                       self._screen_rect())
        if (r.x, r.y) != (self.x(), self.y()):
            self.move(r.x, r.y)

    def move_to_screen(self) -> None:
        r = clamp_rect(Rect(self.x(), self.y(), self.width(), self.height()),
                       self._screen_rect())
        self.setGeometry(r.x, r.y, r.w, r.h)

    def reset_geometry(self) -> None:
        """回到默认大小并重新级联摆放。"""
        w, h = self._default_size
        self.resize(max(w, self._min_size[0]), max(h, self._min_size[1]))
        self._auto_place()
        self._persist_geometry()

    # ------------------------------------------------------------ 右键菜单
    def _make_menu(self) -> QMenu:
        # 菜单只构建一次，每次弹出只同步勾选状态：
        # 反复 clear()/重建会让子菜单的 Python 包装对象被回收，弹出时变成已销毁对象
        menu = getattr(self, "_context_menu", None)
        if menu is None:
            menu = self._build_menu_once()
            menu.aboutToShow.connect(self._sync_menu_state)
            self._context_menu = menu
        return menu

    def _build_menu_once(self) -> QMenu:
        menu = QMenu(self)

        self._act_on_top = menu.addAction("置顶显示")
        self._act_on_top.setCheckable(True)
        self._act_on_top.toggled.connect(self._set_on_top)

        self._act_lock = menu.addAction("锁定位置")
        self._act_lock.setCheckable(True)
        self._act_lock.toggled.connect(self._set_locked)

        self._act_snap = menu.addAction("拖动磁吸")
        self._act_snap.setCheckable(True)
        self._act_snap.toggled.connect(self._set_snap_enabled)

        menu.addSeparator()

        self._theme_sub = menu.addMenu("主题皮肤")
        self._theme_group = QActionGroup(self._theme_sub)
        self._theme_group.setExclusive(True)
        self._theme_actions = {}
        for key, name in theme_mod.list_themes():
            a = self._theme_sub.addAction(name)
            a.setCheckable(True)
            a.triggered.connect(lambda _checked=False, k=key: self._set_theme(k))
            self._theme_group.addAction(a)
            self._theme_actions[key] = a

        self._opacity_sub = menu.addMenu("窗口不透明度")
        self._opacity_actions = {}
        for pct in (60, 75, 85, 96, 100):
            a = self._opacity_sub.addAction(f"{pct}%")
            a.setCheckable(True)
            a.triggered.connect(lambda _checked=False, p=pct: self._set_opacity(p))
            self._opacity_actions[pct] = a

        menu.addSeparator()
        self._act_reset = menu.addAction("重置位置与大小")
        self._act_reset.triggered.connect(self.reset_geometry)

        self._extra_menu(menu)

        menu.addSeparator()
        self._act_close = menu.addAction("关闭此组件")
        self._act_close.triggered.connect(lambda: self.closeRequested.emit(self.key))
        return menu

    def _sync_menu_state(self) -> None:
        """弹出前把勾选状态同步到当前值（期间屏蔽信号，避免误触发动作）。"""
        actions = [self._act_on_top, self._act_lock, self._act_snap]
        actions += list(self._theme_actions.values())
        actions += list(self._opacity_actions.values())
        for a in actions:
            a.blockSignals(True)
        try:
            self._act_on_top.setChecked(self._on_top)
            self._act_lock.setChecked(self._locked)
            self._act_snap.setEnabled(self.ui is not None)
            self._act_snap.setChecked(bool(self.ui.snap) if self.ui else True)
            current = self.ui.theme_key if self.ui else theme_mod.DEFAULT_THEME
            for key, a in self._theme_actions.items():
                a.setChecked(key == current)
            now = self.ui.opacity_percent if self.ui else 100
            for pct, a in self._opacity_actions.items():
                a.setChecked(abs(pct - now) < 2)
            self._opacity_sub.setEnabled(self.ui is not None)
        finally:
            for a in actions:
                a.blockSignals(False)
        self._sync_extra_menu()

    def _sync_extra_menu(self) -> None:
        """子类同步自己追加的菜单项状态。"""

    def _extra_menu(self, menu: QMenu) -> None:
        """子类追加自己的菜单项（只调用一次）。"""

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self._make_menu().exec(event.globalPos())

    # ------------------------------------------------------------ 菜单动作
    def _set_on_top(self, on: bool) -> None:
        self._on_top = bool(on)
        visible = self.isVisible()
        geo = (self.x(), self.y(), self.width(), self.height())
        flags = self.windowFlags()
        if on:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setGeometry(*geo)
        if visible:
            self.show()

    def _set_locked(self, on: bool) -> None:
        self._locked = bool(on)
        self._zone = ""
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def _set_snap_enabled(self, on: bool) -> None:
        if self.ui is not None:
            self.ui.set_snap(on)

    def _set_theme(self, key: str) -> None:
        if self.ui is not None:
            self.ui.set_theme(key)   # 触发全局刷新（含悬浮球）
        else:
            BaseWidget.refresh_all()

    def _set_opacity(self, percent: int) -> None:
        if self.ui is not None:
            self.ui.set_opacity_percent(percent)
