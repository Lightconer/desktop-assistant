# -*- coding: utf-8 -*-
"""离屏（offscreen）UI 冒烟测试。

覆盖只能在真实 Qt 环境下验证的交互：八向缩放、磁吸吸附、主题换肤、
不透明度、右键菜单弹出与勾选、锁定/置顶、位置大小记忆、字体随窗口缩放。

- 全程使用临时目录，不读写用户的真实配置与桌面；
- 未安装 PySide6 时直接跳过（退出码 0），不阻塞纯逻辑开发。
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

# 部分 CI 控制台的默认编码不是 UTF-8，打印中文会抛 UnicodeEncodeError 直接中断
# 整个测试流程（连末尾的 ::error:: 兜底也会二次崩溃）；统一按 UTF-8 输出。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

# 必须在导入任何 Qt 模块之前指定：无显示器环境（CI）也能跑
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 隔离用户目录：配置、规则、待办、搜索索引都落到临时 HOME
_HOME = tempfile.mkdtemp(prefix="da_ui_home_")
os.environ["HOME"] = _HOME
os.environ["USERPROFILE"] = _HOME

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PASS = 0
FAILED = []


def check(cond, msg):
    global PASS
    if cond:
        PASS += 1
        print(f"  OK  {msg}")
    else:
        FAILED.append(msg)
        print(f"  FAIL  {msg}")


def main() -> int:
    try:
        from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("未安装 PySide6，跳过 UI 冒烟测试（pip install -r requirements.txt）")
        return 0

    from assistant.config import AppConfig
    from assistant.rules import RuleManager
    from assistant.ui_state import UiState
    from assistant.widgets import theme as theme_mod
    from assistant.widgets.base_widget import BaseWidget
    from assistant.widgets.clock_widget import ClockWidget
    from assistant.widgets.floating_ball import FloatingBall
    from assistant.widgets.interaction import Rect
    from assistant.widgets.monitor_widget import MonitorWidget
    from assistant.widgets.shelf_widget import ShelfWidget
    from assistant.widgets.side_panel import SidePanel
    from assistant.widgets.todo_widget import TodoWidget

    app = QApplication.instance() or QApplication([])
    tmp = tempfile.mkdtemp(prefix="da_ui_")

    def mouse_ev(kind, local, glob, buttons=Qt.MouseButton.LeftButton):
        return QMouseEvent(kind, QPointF(*local), QPointF(*glob),
                           Qt.MouseButton.LeftButton, buttons,
                           Qt.KeyboardModifier.NoModifier)

    try:
        cfg = AppConfig(os.path.join(tmp, "config.json"))
        ui = UiState(cfg)
        ui.subscribe(lambda: BaseWidget.refresh_all())
        rules = RuleManager(os.path.join(tmp, "rules.json"))
        todo_path = os.path.join(tmp, "todo.json")
        desktop = os.path.join(tmp, "desk")
        os.makedirs(desktop, exist_ok=True)

        print("== A. 组件创建与默认尺寸 ==")
        clock = ClockWidget(ui=ui)
        monitor = MonitorWidget(ui=ui)
        shelf = ShelfWidget(desktop, rules, ui=ui)
        todo = TodoWidget(todo_path, ui=ui)
        panel = SidePanel(desktop, rules, todo_path, ui=ui)
        ball = FloatingBall(ui=ui)
        for w in (clock, monitor, shelf, todo, panel, ball):
            w.show()
        app.processEvents()

        check(clock.size().width() == 190 and clock.size().height() == 108, "时钟默认 190x108")
        check(clock.minimumWidth() == 150, "时钟最小宽度生效")
        check(panel.size().width() == 340, "面板默认宽度 340")
        check(panel.minimumWidth() == 300, "面板最小宽度 300")
        check(ball.width() == 56 and ball.height() == 56, "悬浮球固定 56")
        check(abs(clock.windowOpacity() - ui.opacity) < 0.01, "窗口按配置应用不透明度")

        print("== B. 自绘卡片 ==")
        for w in (clock, monitor, shelf, todo, panel, ball):
            pix = w.grab()
            check(not pix.isNull(), f"{type(w).__name__} 可正常绘制")

        print("== C. 八向缩放 ==")
        clock.move(400, 300)
        app.processEvents()
        start_w = clock.width()
        gx, gy = clock.x() + 2, clock.y() + 50
        clock.mousePressEvent(mouse_ev(QEvent.Type.MouseButtonPress, (2, 50), (gx, gy)))
        check(clock._zone == "w", "左边缘按下识别为 w 区域")
        clock.mouseMoveEvent(mouse_ev(QEvent.Type.MouseMove, (-38, 50), (gx - 40, gy)))
        clock.mouseReleaseEvent(mouse_ev(QEvent.Type.MouseButtonRelease, (-38, 50), (gx - 40, gy)))
        check(clock.width() == start_w + 40, "拖动左边缘宽度 +40")
        check(clock.x() == 400 - 40, "拖动左边缘时右边固定")

        gx, gy = clock.x() + clock.width() - 2, clock.y() + 40
        clock.mousePressEvent(mouse_ev(QEvent.Type.MouseButtonPress,
                                       (clock.width() - 2, 40), (gx, gy)))
        check(clock._zone == "e", "右边缘按下识别为 e 区域")
        clock.mouseMoveEvent(mouse_ev(QEvent.Type.MouseMove, (-500, 40), (gx - 500, gy)))
        clock.mouseReleaseEvent(mouse_ev(QEvent.Type.MouseButtonRelease,
                                         (-500, 40), (gx - 500, gy)))
        check(clock.width() == 150, "宽度被限制在最小值 150")

        print("== D. 磁吸 ==")
        hidden = [w for w in (shelf, todo, panel, ball) if w.isVisible()]
        for w in hidden:
            w.hide()
        app.processEvents()

        clock.setGeometry(6, 300, 190, 108)
        clock._apply_snap(Rect(6, 300, 190, 108))
        check(clock.x() == 0 and clock._snap_flags[0], "靠近屏幕左边缘自动吸附并高亮")

        monitor.setGeometry(300, 200, 210, 120)
        clock.setGeometry(304, 360, 190, 108)
        clock._apply_snap(Rect(304, 360, 190, 108))
        check(clock.x() == 300, "与另一组件左边缘对齐")

        monitor.setGeometry(300, 900, 210, 120)
        clock.setGeometry(304, 360, 190, 108)
        clock._apply_snap(Rect(304, 360, 190, 108))
        check(clock.x() == 304, "远处组件不参与对齐")

        ui.set_snap(False)
        clock.setGeometry(6, 300, 190, 108)
        clock._apply_snap(Rect(6, 300, 190, 108))
        check(clock.x() == 6 and not clock._snap_flags[0], "关闭磁吸后不再吸附")
        ui.set_snap(True)

        for w in hidden:
            w.show()
        app.processEvents()

        print("== E. 位置与大小记忆 ==")
        clock.setGeometry(222, 333, 260, 140)
        clock._persist_geometry()
        ui2 = UiState(AppConfig(os.path.join(tmp, "config.json")))
        geo = ui2.load_geometry("clock")
        check(geo is not None and geo.as_tuple() == (222, 333, 260, 140), "几何写入配置")
        clock2 = ClockWidget(ui=ui2)
        check((clock2.x(), clock2.y(), clock2.width(), clock2.height())
              == (222, 333, 260, 140), "新实例恢复上次位置与大小")
        clock2.deleteLater()

        print("== F. 主题换肤 ==")
        before = clock.styleSheet()
        ui.set_theme("mist")
        app.processEvents()
        check(ui.theme_key == "mist", "主题切换为薄雾白")
        check(clock._theme.key == "mist", "组件主题同步更新")
        check(clock.styleSheet() != before, "组件样式表随主题变化")
        check(theme_mod.THEMES["mist"].text in clock.styleSheet(), "浅色主题文字色已应用")
        check(ball._theme.text == theme_mod.THEMES["mist"].text, "悬浮球同样换肤")
        ui.set_theme("deep")
        app.processEvents()
        check(clock._theme.key == "deep", "切回深色主题")

        print("== G. 不透明度 ==")
        ui.set_opacity_percent(70)
        app.processEvents()
        check(abs(clock.windowOpacity() - 0.7) < 0.02, "不透明度已应用 70%")
        check(abs(panel.windowOpacity() - 0.7) < 0.02, "面板同步 70%")
        ui.set_opacity_percent(96)
        app.processEvents()

        print("== H. 右键菜单 ==")
        menu = panel._make_menu()
        panel._sync_menu_state()
        joined = "|".join(a.text() for a in menu.actions())
        for label in ("置顶显示", "锁定位置", "拖动磁吸", "主题皮肤", "窗口不透明度",
                      "重置位置与大小", "关闭此组件", "刷新桌面文件"):
            check(label in joined, f"面板菜单包含「{label}」")

        sub = panel._theme_sub
        check(len(sub.actions()) == len(theme_mod.list_themes()), "主题子菜单列出全部主题")
        menu.popup(QPoint(30, 30))
        app.processEvents()
        check(menu.isVisible(), "右键菜单可正常弹出")
        checked = [a.text() for a in sub.actions() if a.isChecked()]
        check(checked == [theme_mod.THEMES[ui.theme_key].name], "子菜单勾选当前主题")
        [a for a in sub.actions() if a.text() == "薄雾白"][0].trigger()
        app.processEvents()
        check(ui.theme_key == "mist", "从右键菜单切换主题生效")
        check(clock._theme.key == "mist", "切换后组件立即换肤")
        menu.close()
        app.processEvents()
        ui.set_theme("deep")
        app.processEvents()

        menu2 = clock._make_menu()
        clock._sync_menu_state()
        big_act = [a for a in menu2.actions() if a.text() in ("大字体显示", "常规字体")]
        check(bool(big_act), "时钟菜单含大字体切换")
        big_act[0].trigger()
        app.processEvents()
        check(clock.big and clock.height() == 152, "菜单切换大字体后尺寸变为 300x152")
        big_act[0].trigger()
        app.processEvents()

        print("== I. 锁定 / 置顶 ==")
        clock._set_locked(True)
        clock.mousePressEvent(mouse_ev(QEvent.Type.MouseButtonPress, (2, 50), (0, 0)))
        check(clock._zone == "" and clock._press_pos is None, "锁定后不响应拖动与缩放")
        clock._set_locked(False)
        clock._set_on_top(False)
        app.processEvents()
        check(not (clock.windowFlags() & Qt.WindowType.WindowStaysOnTopHint), "取消置顶生效")
        check(clock.isVisible(), "取消置顶后仍可见")
        clock._set_on_top(True)

        print("== J. 停靠与重置 ==")
        panel.dock_right()
        app.processEvents()
        scr = panel._screen_rect()
        check(panel.x() == scr.right - panel.width(), "面板停靠到屏幕右侧")
        clock.reset_geometry()
        check(clock.size().width() == 190 and clock.size().height() == 108, "重置恢复默认尺寸")

        print("== K. 待办双视图同步 ==")
        panel.todo_input.setText("离屏测试待办")
        panel._add_todo()
        app.processEvents()
        rows = [todo.list.item(i).text() for i in range(todo.list.count())]
        check("离屏测试待办" in rows, "面板添加待办后事项清单同步显示")

        print("== L. 字体随尺寸缩放 ==")
        clock.resize(380, 200)
        app.processEvents()
        big_px = clock.time_label.font().pixelSize()
        clock.resize(160, 82)
        app.processEvents()
        small_px = clock.time_label.font().pixelSize()
        check(big_px > small_px > 0, f"字体随窗口缩放（{big_px}px -> {small_px}px）")

        print("== M. 悬浮球位置记忆 ==")
        ball.move(123, 234)
        ball._persist_position()
        ball2 = FloatingBall(ui=UiState(AppConfig(os.path.join(tmp, "config.json"))))
        check((ball2.x(), ball2.y()) == (123, 234), "悬浮球位置可恢复")
        ball2.deleteLater()

        print("== N. 主窗口与外观设置 ==")
        from assistant.ui.main_window import MainWindow
        cfg.set("desktop_dir", desktop)
        win = MainWindow(cfg, ui)
        win.show()
        app.processEvents()
        check(win.theme_combo.count() == len(theme_mod.list_themes()), "设置页列出全部主题")
        win.theme_combo.setCurrentIndex(win.theme_combo.findData("sand"))
        app.processEvents()
        check(ui.theme_key == "sand", "设置页切换主题写入配置")
        check(abs(win.opacity_slider.value() - 96) < 2, "透明度滑块与配置同步")
        win.opacity_slider.setValue(85)
        app.processEvents()
        check(ui.opacity_percent == 85, "拖动滑块实时生效")
        win.snap_cb.setChecked(False)
        app.processEvents()
        check(not ui.snap, "磁吸开关实时生效")
        win.snap_cb.setChecked(True)
        win.close()
        app.processEvents()

        for w in (ball, panel, todo, shelf, monitor, clock):
            w.close()
        app.processEvents()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(_HOME, ignore_errors=True)

    print(f"\n结果: 通过 {PASS} 项, 失败 {len(FAILED)} 项")
    if FAILED:
        print("::error::失败项：" + "；".join(FAILED[:20]))
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException as exc:  # 兜底：异常也要留下可读线索
        import traceback
        traceback.print_exc()
        print(f"::error::UI 测试执行异常：{exc}")
        sys.exit(1)
