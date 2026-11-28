# -*- coding: utf-8 -*-
"""360 桌面助手风格侧边面板：一个统一入口替代零散小组件。

从上到下：
- 标题栏（桌面助手 · 搜索 / 设置入口）
- 大时钟（时:分:秒 + 日期 + 农历干支生肖 + 今日运势，点击看详情）
- 快捷工具宫格（桌面整理 / 健康护眼 / 快捷搜索 / 定时关机 / 计算器 / 工具管理 / 截屏）
- 待办速记（回车添加，与事项清单共用 todo.json）
- 桌面文件分类速览（按分类规则分 Tab，双击打开文件，30 秒自动刷新）
"""

from __future__ import annotations

import os
import time
import zlib
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QFileInfo, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (
    QFileIconProvider,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..lunar import solar_to_lunar
from ..rules import RuleManager
from ..todo_store import TodoStore
from ..ui_state import UiState
from . import theme as theme_mod
from .base_widget import BaseWidget
from .interaction import Rect, anchor_position, clamp_rect

PANEL_REFRESH_MS = 30 * 1000          # 桌面文件自动刷新间隔
EYE_REST_MS = 45 * 60 * 1000          # 护眼提醒间隔（45 分钟）

FORTUNE_LEVELS = ("大吉", "中吉", "小吉", "平", "吉")
FORTUNE_TIPS = (
    "宜整理桌面，事半功倍",
    "宜早睡早起，精神百倍",
    "宜多喝水，保持专注",
    "宜完成一件拖延已久的小事",
    "宜清理旧文件，轻装上阵",
    "宜专注一件事，不贪多",
    "宜主动休息，效率更高",
)

# (动作键, 图标, 标签)
TOOLS = [
    ("organize", "🗂", "桌面整理"),
    ("eye", "👁", "健康护眼"),
    ("search", "🔍", "快捷搜索"),
    ("shutdown", "⏻", "定时关机"),
    ("calc", "🧮", "计算器"),
    ("apps", "🧰", "工具管理"),
    ("snip", "✂", "截屏"),
]

WEEKDAY_CN = ("一", "二", "三", "四", "五", "六", "日")


def fortune_for_date(date_key: str) -> Tuple[str, str]:
    """按日期确定性地给出「今日运势」（同一天结果相同）。"""
    seed = zlib.crc32(date_key.encode("utf-8"))
    return (FORTUNE_LEVELS[seed % len(FORTUNE_LEVELS)],
            FORTUNE_TIPS[(seed >> 3) % len(FORTUNE_TIPS)])


class SidePanel(BaseWidget):
    """360 风格桌面侧边面板。"""

    toolRequested = Signal(str)       # 请求主窗口打开某页签 / 系统工具
    organizeRequested = Signal()      # 请求执行一键整理
    message = Signal(str)             # 日志消息

    def __init__(self, desktop_dir: str, rules: RuleManager,
                 todo_path: str = "", key: str = "panel", parent=None,
                 ui: Optional[UiState] = None):
        super().__init__(key, "桌面助手", parent, ui=ui,
                         min_size=(300, 480), default_size=(340, 660))
        self.desktop_dir = desktop_dir
        self.rules = rules
        self.store = TodoStore.for_path(todo_path)
        self.todo_path = self.store.path
        self._todo_items: List[dict] = []
        self._rendering_todo = False
        self._eye_on = False
        self._icon_provider = QFileIconProvider()
        # 农历/运势一天只算一次，避免每秒定时器重复换算
        self._lunar_cache: Tuple[str, str, str] = ("", "", "")
        # 桌面文件速览指纹：内容未变则跳过 30 秒周期的全量重建与图标加载
        self._file_fingerprint: Optional[Tuple] = None
        self._icon_cache: Dict[str, object] = {}

        self._build_ui()
        self.apply_settings()
        self._sync_todo()
        self.store.subscribe(self._sync_todo)

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(1000)

        self._file_timer = QTimer(self)
        self._file_timer.timeout.connect(self.refresh_files)
        self._file_timer.start(PANEL_REFRESH_MS)

        self._eye_timer = QTimer(self)
        self._eye_timer.timeout.connect(self._eye_rest_remind)

        self._tick_clock()
        self.refresh_files()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 12)
        root.setSpacing(8)

        # 标题栏
        head = QHBoxLayout()
        self.title_label = QLabel("桌面助手")
        head.addWidget(self.title_label)
        head.addStretch(1)
        self._header_buttons: List[QPushButton] = []
        for text, tip, key in (("🔍", "快捷搜索", "search"), ("⚙", "设置", "settings")):
            b = QPushButton(text)
            b.setFixedSize(30, 26)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFlat(True)
            b.clicked.connect(lambda _=False, k=key: self.toolRequested.emit(k))
            head.addWidget(b)
            self._header_buttons.append(b)
        root.addLayout(head)

        # 大时钟
        self.time_label = QLabel("--:--:--")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.time_label)

        self.date_label = QLabel("")
        self.date_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.date_label)

        fortune_row = QHBoxLayout()
        self.fortune_label = QLabel("")
        self.fortune_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fortune_label.mousePressEvent = lambda _e: self._show_fortune_detail()
        fortune_row.addWidget(self.fortune_label)
        fortune_row.addStretch(1)
        root.addLayout(fortune_row)

        # 快捷工具宫格（4 列，随窗口宽度伸缩）
        grid = QGridLayout()
        grid.setSpacing(6)
        self._tool_buttons: Dict[str, QPushButton] = {}
        for i, (act, icon, label) in enumerate(TOOLS):
            b = QPushButton(f"{icon}\n{label}")
            b.setMinimumSize(58, 44)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, a=act: self._on_tool(a))
            grid.addWidget(b, i // 4, i % 4)
            grid.setColumnStretch(i % 4, 1)
            self._tool_buttons[act] = b
        grid_item = QWidget()
        grid_item.setStyleSheet("background:transparent;")
        grid_item.setLayout(grid)
        root.addWidget(grid_item)

        # 待办速记
        todo_row = QHBoxLayout()
        self.todo_input = QLineEdit()
        self.todo_input.setPlaceholderText("⊕ 添加待办事项，回车确认")
        self.todo_input.returnPressed.connect(self._add_todo)
        todo_row.addWidget(self.todo_input, 1)
        root.addLayout(todo_row)

        self.todo_list = QListWidget()
        self.todo_list.setMaximumHeight(96)
        self.todo_list.itemClicked.connect(self._toggle_todo)
        root.addWidget(self.todo_list)

        # 桌面文件分类速览
        self.file_tabs = QTabWidget()
        self.file_tabs.setDocumentMode(True)
        root.addWidget(self.file_tabs, 1)

    # ------------------------------------------------------------------ 外观
    def _apply_theme(self, t: theme_mod.Theme) -> None:
        self.title_label.setStyleSheet(
            f"color:{t.text};font-size:15px;font-weight:bold;background:transparent;")
        for b in self._header_buttons:
            b.setStyleSheet(
                f"QPushButton{{background:transparent;border:none;color:{t.text_dim};"
                f"font-size:14px;}}"
                f"QPushButton:hover{{color:{t.text};}}")
        self.time_label.setStyleSheet(f"color:{t.text};background:transparent;")
        self.date_label.setStyleSheet(f"color:{t.text_dim};font-size:12px;background:transparent;")
        self.fortune_label.setStyleSheet(
            f"color:{t.accent};font-size:12px;background:transparent;")
        self._restyle_tools(t)
        self._rescale_fonts()

    def _restyle_tools(self, t: theme_mod.Theme) -> None:
        for act, b in self._tool_buttons.items():
            active = act == "eye" and self._eye_on
            bg = t.accent if active else t.surface
            hover = t.accent if active else t.surface_hover
            color = "#ffffff" if active else t.text
            b.setStyleSheet(
                f"QPushButton{{background:{bg};border:none;border-radius:9px;"
                f"color:{color};font-size:11px;}}"
                f"QPushButton:hover{{background:{hover};}}")

    def _rescale_fonts(self) -> None:
        h = max(1, self.height())
        px = max(22, min(72, int(h * 0.062)))
        f = self.time_label.font()
        f.setPixelSize(px)
        f.setBold(True)
        self.time_label.setFont(f)
        # 窗口拉高后待办列表跟着变长，避免出现大片空白
        self.todo_list.setMaximumHeight(max(88, min(220, int(h * 0.15))))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rescale_fonts()

    # ------------------------------------------------------------------ 时钟
    def _tick_clock(self) -> None:
        now = time.localtime()
        self.time_label.setText(time.strftime("%H:%M:%S", now))
        date_key = f"{now.tm_year:04d}-{now.tm_mon:02d}-{now.tm_mday:02d}"
        if date_key != self._lunar_cache[0]:
            lunar = solar_to_lunar(now.tm_year, now.tm_mon, now.tm_mday)
            lunar_txt = ""
            if lunar:
                lunar_txt = f"{lunar.ganzhi_year}{lunar.zodiac}·{lunar.month_name}{lunar.day_name}"
            level, _tip = fortune_for_date(date_key)
            self._lunar_cache = (date_key, lunar_txt, level)
        self.date_label.setText(
            f"{now.tm_mon}月{now.tm_mday}日 星期{WEEKDAY_CN[now.tm_wday]}"
            + (f"  {self._lunar_cache[1]}" if self._lunar_cache[1] else ""))
        self.fortune_label.setText(f"{self._lunar_cache[2]} · 今日运势 ›")

    def _show_fortune_detail(self) -> None:
        level, tip = fortune_for_date(time.strftime("%Y-%m-%d"))
        QMessageBox.information(self, "今日运势", f"今日运势：{level}\n{tip}")

    # ------------------------------------------------------------------ 工具
    def _on_tool(self, action: str) -> None:
        if action == "organize":
            self.organizeRequested.emit()
        elif action == "eye":
            self._toggle_eye()
        elif action in ("search", "shutdown", "apps", "settings"):
            self.toolRequested.emit(action)
        elif action == "calc":
            try:
                os.startfile("calc.exe")  # noqa: S606 Windows 计算器
            except OSError as e:
                self.message.emit(f"无法打开计算器：{e}")
        elif action == "snip":
            try:
                os.startfile("ms-screenclip:")  # noqa: S606 Windows 截图（Snip & Sketch）
            except OSError as e:
                self.message.emit(f"无法启动截屏：{e}")

    def _toggle_eye(self) -> None:
        self._eye_on = not self._eye_on
        self._restyle_tools(self._theme)
        if self._eye_on:
            self._eye_timer.start(EYE_REST_MS)
            self.message.emit("健康护眼已开启：每 45 分钟提醒休息。")
        else:
            self._eye_timer.stop()
            self.message.emit("健康护眼已关闭。")

    def _eye_rest_remind(self) -> None:
        QMessageBox.information(self, "健康护眼", "已连续用眼 45 分钟，建议远眺休息片刻。")

    # ------------------------------------------------------------------ 待办
    def _sync_todo(self) -> None:
        """共享存储变更时刷新视图（与事项清单双向同步）。"""
        self._todo_items = self.store.snapshot()
        self._render_todo()

    def _add_todo(self) -> None:
        text = self.todo_input.text().strip()
        if not text:
            return
        self.todo_input.clear()
        self.store.add(text)

    def _toggle_todo(self, item: QListWidgetItem) -> None:
        idx = self.todo_list.row(item)
        if 0 <= idx < len(self._pending_index):
            real = self._pending_index[idx]
            # 支持取消完成，与事项清单语义一致
            self.store.set_done(real, not self._todo_items[real]["done"])

    def _render_todo(self) -> None:
        self._rendering_todo = True
        try:
            self.todo_list.clear()
            self._pending_index: List[int] = []
            for i, it in enumerate(self._todo_items):
                if not it["done"]:
                    self._pending_index.append(i)
                    row = QListWidgetItem(f"○ {it['text']}")
                    row.setData(Qt.ItemDataRole.UserRole, i)
                    self.todo_list.addItem(row)
            if not self._pending_index:
                self.todo_list.addItem(QListWidgetItem("～ 暂无待办，点上方输入框添加"))
        finally:
            self._rendering_todo = False

    def closeEvent(self, event) -> None:
        self.store.unsubscribe(self._sync_todo)
        super().closeEvent(event)

    # ------------------------------------------------------------- 桌面速览
    def refresh_files(self, force: bool = False) -> None:
        """扫描桌面文件，按分类规则分组展示（只读，不移动）。

        内容指纹未变化时直接返回，避免 30 秒周期触发无谓的重建与图标加载。
        """
        groups: Dict[str, List[Tuple[str, str]]] = {}
        ignore = self.rules.get_ignore_names()
        fingerprint: list = []
        if os.path.isdir(self.desktop_dir):
            try:
                entries = sorted(os.scandir(self.desktop_dir),
                                 key=lambda e: e.name.lower())
            except OSError:
                entries = []
            for entry in entries:
                try:
                    if not entry.is_file():
                        continue
                except OSError:
                    continue
                name = entry.name
                if name.startswith(".") or name.lower() in ignore:
                    continue
                cat = self.rules.classify(name) or "未分类"
                groups.setdefault(cat, []).append((name, entry.path))
                fingerprint.append((name, entry.path))
        fp = tuple(fingerprint)
        if not force and fp == self._file_fingerprint:
            return
        self._file_fingerprint = fp
        cats = [c for c in self.rules.get_enabled_categories() if groups.get(c)]
        if groups.get("未分类"):
            cats.append("未分类")

        current = self.file_tabs.tabText(self.file_tabs.currentIndex()) \
            if self.file_tabs.count() else ""
        self.file_tabs.blockSignals(True)
        self.file_tabs.clear()
        for cat in cats:
            lw = QListWidget()
            lw.itemDoubleClicked.connect(self._open_file_item)
            for name, path in groups[cat]:
                it = QListWidgetItem(name)
                it.setToolTip(path)
                # 图标按扩展名缓存，避免重复触发系统 Shell 图标提取
                ext = os.path.splitext(name)[1].lower()
                icon = self._icon_cache.get(ext)
                if icon is None:
                    icon = self._icon_provider.icon(QFileInfo(path))
                    self._icon_cache[ext] = icon
                if not icon.isNull():
                    it.setIcon(icon)
                it.setData(Qt.ItemDataRole.UserRole, path)
                lw.addItem(it)
            self.file_tabs.addTab(lw, f"{cat} {len(groups[cat])}")
        # 恢复选中页签
        if current:
            for i in range(self.file_tabs.count()):
                if self.file_tabs.tabText(i).split(" ")[0] == current.split(" ")[0]:
                    self.file_tabs.setCurrentIndex(i)
                    break
        self.file_tabs.blockSignals(False)
        if not cats:
            empty = QListWidget()
            empty.addItem(QListWidgetItem("桌面上暂无可分类文件"))
            self.file_tabs.addTab(empty, "空")

    def _open_file_item(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            try:
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
            except Exception:  # noqa: BLE001
                self.message.emit(f"打开失败：{path}")

    # ------------------------------------------------------------------ 布局
    def dock_right(self) -> None:
        """停靠到屏幕右侧（首次显示且没有历史位置时调用）。"""
        screen = self._screen_rect()
        x, y = anchor_position(
            Rect(0, 0, self.width(), self.height()), screen, "right")
        r = clamp_rect(Rect(x, y, self.width(), self.height()), screen)
        self.move(r.x, r.y)

    def _extra_menu(self, menu: QMenu) -> None:
        refresh = QAction("刷新桌面文件", menu)
        refresh.triggered.connect(lambda: self.refresh_files(force=True))
        menu.addAction(refresh)
