# -*- coding: utf-8 -*-
"""桌面助手 —— 程序入口。

运行：  python main.py
功能：  桌面整理 / 电脑加速 / 回收站 / 软件管理 / 全局搜索 / 设置
        桌面小组件（悬浮球/时钟/天气/系统监控）+ 系统托盘常驻
"""

from __future__ import annotations

import os
import sys


def main() -> int:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    from PySide6.QtGui import QAction, QIcon
    from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    from assistant.config import AppConfig
    from assistant.ui.main_window import MainWindow
    from assistant.ui_state import UiState
    from assistant.widgets.base_widget import BaseWidget
    from assistant.widgets.side_panel import SidePanel
    from assistant.widgets.clock_widget import ClockWidget
    from assistant.widgets.weather_widget import WeatherWidget
    from assistant.widgets.monitor_widget import MonitorWidget
    from assistant.widgets.floating_ball import FloatingBall
    from assistant.widgets.shelf_widget import ShelfWidget
    from assistant.widgets.todo_widget import TodoWidget

    app = QApplication(sys.argv)
    app.setApplicationName("桌面助手")
    app.setQuitOnLastWindowClosed(False)

    cfg = AppConfig()
    ui = UiState(cfg)
    win = MainWindow(cfg, ui)
    win.show()

    # ---------------- 小组件管理 ----------------
    class WidgetManager:
        def __init__(self, ui_state: UiState):
            self.ui = ui_state
            self.panel = None
            self.clock = None
            self.weather = None
            self.monitor = None
            self.ball = None
            self.shelf = None
            self.todo = None

        def _all(self):
            return (self.panel, self.clock, self.weather, self.monitor,
                    self.ball, self.shelf, self.todo)

        def refresh_appearance(self) -> None:
            """主题 / 透明度变化后统一刷新（含悬浮球）。"""
            for w in self._all():
                if w is None:
                    continue
                try:
                    w.apply_settings()
                except RuntimeError:
                    pass

        def reset_widget_layout(self) -> None:
            """清空位置记忆并重建全部组件，回到默认布局。"""
            self.ui.reset_layout()
            BaseWidget._place_index = 0
            for attr in ("panel", "clock", "weather", "monitor",
                         "ball", "shelf", "todo"):
                w = getattr(self, attr)
                if w is not None:
                    w.close()
                    setattr(self, attr, None)
            self.sync()

        def sync(self, weather_city: str = None) -> None:
            wg = cfg.get("widgets")
            city = weather_city or cfg.get("weather_city", "石家庄")

            def close_persist(key: str):
                """小组件点关闭 → 持久化关闭该组件并同步。

                闭包仅用于默认值，实际以信号携带的 key 为准，避免混淆。
                """
                return lambda k: (cfg.set_nested("widgets", k or key, False),
                                  self.sync())

            # 侧边面板（360 风格统一入口）
            if wg.get("panel", True):
                if self.panel is None:
                    self.panel = SidePanel(win.desktop_dir, win.rules, ui=self.ui)
                    self.panel.toolRequested.connect(win.focus_tab)
                    self.panel.organizeRequested.connect(self._run_organize)
                    self.panel.closeRequested.connect(close_persist("panel"))
                    self.panel.message.connect(win._append_log)
                    self.panel.show()
                    # 首次使用（没有位置记忆）时贴右侧停靠
                    if self.ui.load_geometry("panel") is None:
                        self.panel.dock_right()
                        self.panel.save_geometry()
            else:
                if self.panel:
                    self.panel.close(); self.panel = None

            # 时钟（农历 + 大字体）
            if wg.get("clock", True):
                if self.clock is None:
                    self.clock = ClockWidget(
                        big=bool(cfg.get("clock_big", False)),
                        on_big_change=lambda b: cfg.set("clock_big", b),
                        ui=self.ui)
                    self.clock.closeRequested.connect(close_persist("clock"))
                    self.clock.show()
            else:
                if self.clock:
                    self.clock.close(); self.clock = None

            # 天气（城市变化时重建）
            if wg.get("weather", True):
                if self.weather is None or (weather_city and self.weather.city != city):
                    if self.weather:
                        self.weather.close()
                    self.weather = WeatherWidget(city, ui=self.ui)
                    self.weather.closeRequested.connect(close_persist("weather"))
                    self.weather.show()
            else:
                if self.weather:
                    self.weather.close(); self.weather = None

            # 监控
            if wg.get("monitor", True):
                if self.monitor is None:
                    self.monitor = MonitorWidget(ui=self.ui)
                    self.monitor.closeRequested.connect(close_persist("monitor"))
                    self.monitor.show()
            else:
                if self.monitor:
                    self.monitor.close(); self.monitor = None

            # 悬浮球
            if wg.get("ball", True):
                if self.ball is None:
                    self.ball = FloatingBall(
                        menu_builder=lambda: build_ball_menu(), ui=self.ui)
                    self.ball.show()
            else:
                if self.ball:
                    self.ball.close(); self.ball = None

            # 收纳盒
            if wg.get("shelf", True):
                if self.shelf is None:
                    self.shelf = ShelfWidget(win.desktop_dir, win.rules,
                                             log_cb=win._append_log, ui=self.ui)
                    self.shelf.message.connect(win._append_log)
                    self.shelf.closeRequested.connect(close_persist("shelf"))
                    self.shelf.show()
            else:
                if self.shelf:
                    self.shelf.close(); self.shelf = None

            # 事项清单
            if wg.get("todo", True):
                if self.todo is None:
                    self.todo = TodoWidget(ui=self.ui)
                    self.todo.closeRequested.connect(close_persist("todo"))
                    self.todo.show()
            else:
                if self.todo:
                    self.todo.close(); self.todo = None

        def _recreate(self) -> None:
            # 通过同步逻辑让已关闭的组件自动重建或保持关闭
            self.sync()

        def _run_organize(self) -> None:
            """侧边面板「桌面整理」：唤起主窗口执行整理，完成后刷新速览。"""
            win.showNormal(); win.raise_(); win.activateWindow()
            win._organize()
            if self.panel:
                self.panel.refresh_files()

    def build_ball_menu() -> QMenu:
        menu = QMenu()
        for text, fn in (
            ("显示主界面", lambda: (win.showNormal(), win.raise_(), win.activateWindow())),
            ("一键整理桌面", lambda: (win.showNormal(), win.raise_(), win.activateWindow(), win._organize())),
            ("一键加速", lambda: (win.showNormal(), win.raise_(), win.activateWindow(), win._accelerate())),
            ("回收站", lambda: (win.showNormal(), win.raise_(), win.activateWindow())),
            ("检查更新", lambda: (win.showNormal(), win.raise_(), win.activateWindow(),
                                  win.check_update_manual())),
        ):
            act = QAction(text, menu)
            act.triggered.connect(fn)
            menu.addAction(act)
        menu.addSeparator()
        wg = cfg.get("widgets") or {}
        # 覆盖全部可切换组件，避免 ball/shelf/todo 无法从菜单关闭
        for key, label in (("panel", "侧边面板"), ("ball", "悬浮球"), ("clock", "时钟"),
                           ("weather", "天气"), ("monitor", "系统监控"),
                           ("shelf", "收纳盒"), ("todo", "事项清单")):
            act = QAction(label, menu)
            act.setCheckable(True)
            act.setChecked(bool(wg.get(key, False)))
            act.triggered.connect(
                lambda checked, k=key: (cfg.set_nested("widgets", k, checked), mgr._recreate()))
            menu.addAction(act)
        menu.addSeparator()
        quit_act = QAction("退出", menu)
        quit_act.triggered.connect(app.quit)
        menu.addAction(quit_act)
        return menu

    mgr = WidgetManager(ui)
    mgr.sync()
    # 主题 / 透明度变化 → 全部组件（含悬浮球）立即刷新外观
    ui.subscribe(mgr.refresh_appearance)
    # 设置页改动（含天气城市）后同步小组件
    win.widgetPrefsChanged.connect(lambda: mgr.sync(weather_city=cfg.get("weather_city", "石家庄")))
    win.layoutReset.connect(mgr.reset_widget_layout)

    # ---------------- 系统托盘 ----------------
    tray = QSystemTrayIcon(app)
    tray.setToolTip("桌面助手")
    tray.setIcon(app.style().standardIcon(app.style().StandardPixmap.SP_ComputerIcon))
    tmenu = QMenu()
    for text, fn in (
        ("显示主界面", lambda: (win.showNormal(), win.raise_(), win.activateWindow())),
        ("一键整理桌面", lambda: (win.showNormal(), win.raise_(), win.activateWindow(), win._organize())),
        ("一键加速", lambda: (win.showNormal(), win.raise_(), win.activateWindow(), win._accelerate())),
        ("检查更新", lambda: (win.showNormal(), win.raise_(), win.activateWindow(),
                              win.check_update_manual())),
        ("重置组件布局", lambda: mgr.reset_widget_layout()),
    ):
        act = QAction(text, tmenu)
        act.triggered.connect(fn)
        tmenu.addAction(act)
    tmenu.addSeparator()
    quit_act = QAction("退出", tmenu)
    quit_act.triggered.connect(app.quit)
    tmenu.addAction(quit_act)
    tray.setContextMenu(tmenu)
    tray.activated.connect(
        lambda reason: (win.showNormal(), win.raise_(), win.activateWindow())
        if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
