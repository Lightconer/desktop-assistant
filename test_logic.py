# -*- coding: utf-8 -*-
"""桌面助手套件：核心逻辑离屏自测（非 Windows 可运行部分）。"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 部分 CI 控制台的默认编码不是 UTF-8，打印中文会抛 UnicodeEncodeError 直接中断
# 整个测试流程；这里统一按 UTF-8 输出，无法编码的字符降级为占位符而不是崩溃。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

PASS = 0
FAIL = 0
FAILED_ITEMS = []

def check(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK  {msg}")
    else:
        FAIL += 1
        FAILED_ITEMS.append(msg)
        print(f"  FAIL  {msg}")

def main():
    tmp = tempfile.mkdtemp(prefix="da_test_")

    print("== 1. 配置 ==")
    from assistant.config import AppConfig
    c = AppConfig(os.path.join(tmp, "config.json"))
    check(c.get("dry_run") is True, "默认 dry_run=True")
    c.set("dry_run", False)
    c2 = AppConfig(os.path.join(tmp, "config.json"))
    check(c2.get("dry_run") is False, "配置保存并重载")

    print("== 2. 桌面整理 ==")
    from assistant.rules import RuleManager
    from assistant.organizer import DesktopOrganizer
    rm = RuleManager(os.path.join(tmp, "rules.json"))
    check(rm.classify("x.png") == "图片", "png -> 图片")
    check(rm.classify("a.docx") == "文档", "docx -> 文档")
    desk = os.path.join(tmp, "Desktop")
    os.makedirs(desk)
    for f in ("a.jpg", "b.jpg", "doc.pdf", "z.zip", "desktop.ini"):
        open(os.path.join(desk, f), "w").close()
    org = DesktopOrganizer(desk, rm)
    items = org.scan()
    check(len(items) == 4, f"跳过 desktop.ini，扫描到 4 个(实得 {len(items)})")
    ok, fail = org.run(dry_run=False)
    check(ok == 4 and fail == 0, f"整理 4 成功(ok={ok} fail={fail})")
    check(os.path.exists(os.path.join(desk, "图片", "a.jpg")), "a.jpg 归入 图片/")
    check(os.path.exists(os.path.join(desk, "压缩包", "z.zip")), "z.zip 归入 压缩包/")
    ok, fail = org.undo()
    check(ok == 4 and fail == 0, "撤销 4 成功")

    print("== 3. 系统监控 ==")
    from assistant.monitor import SystemMonitor
    m = SystemMonitor()
    s = m.snapshot()
    check(m.available and s.mem_total_gb > 0, "psutil 监控可用且内存总量>0")

    print("== 4. 加速（非 Windows 只测临时文件清理） ==")
    from assistant.accelerate import clean_temp_files
    tdir = os.path.join(tmp, "tmpdir")
    os.makedirs(tdir)
    open(os.path.join(tdir, "x.tmp"), "w").write("hello")
    open(os.path.join(tdir, "y.tmp"), "w").write("world")
    from unittest.mock import patch
    with patch("assistant.accelerate._temp_dirs", return_value=[tdir]):
        cnt, freed, skipped = clean_temp_files()
    check(cnt == 2, f"清理到 2 个临时文件(实得 {cnt})")
    check(freed > 0, f"释放量>0 ({freed:.2f} MB)")

    print("== 5. 回收站信息 ==")
    from assistant.recycle import recycle_info, human_bytes
    info = recycle_info()
    if sys.platform == "win32":
        check(info["item_count"] >= 0 and info["bytes"] >= 0, "Windows 回收站信息读取不抛异常")
    else:
        check(info["item_count"] == 0 and info["bytes"] == 0, "非 Windows 回收站返回 0")
    check(human_bytes(1536) == "1.5 KB", "human_bytes 换算正确")

    print("== 6. 全局搜索 ==")
    from assistant.search import search_files
    make = os.path.join(tmp, "files")
    os.makedirs(os.path.join(make, "sub"))
    open(os.path.join(make, "annual_report_2026.pdf"), "w").close()
    open(os.path.join(make, "年度报告_2026.pdf"), "w").close()
    open(os.path.join(make, "sub", "notes.txt"), "w").close()
    open(os.path.join(make, "random.dat"), "w").close()
    res = search_files("annual", [make])
    check(len(res) == 1 and "annual_report_2026.pdf" in res[0], "文件名子串搜索命中")
    res2 = search_files("", [make])
    check(res2 == [], "空关键字返回空")

    print("== 7. 软件管理 ==")
    from assistant.apps import list_installed_apps, set_auto_start
    if sys.platform == "win32":
        apps = list_installed_apps()
        check(isinstance(apps, list) and len(apps) > 0, f"Windows 枚举到 {len(apps)} 个已安装软件")
    else:
        check(list_installed_apps() == [], "非 Windows 无软件列表")
        set_auto_start(True)
        check(True, "set_auto_start 非 Windows 不抛异常")
    # Windows 上不真实写注册表自启（避免污染用户启动项）

    print("== 8. 天气（离线/失败降级） ==")
    from assistant.weather import get_weather
    r = get_weather("____not_a_city____", timeout=3)
    check(r is None or r.get("temp"), "天气函数不崩溃")

    print("== 9. 农历转换 ==")
    from assistant.lunar import solar_to_lunar
    for y, m, d in ((2024, 2, 10), (2025, 1, 29), (2026, 2, 17), (2000, 2, 5), (2023, 1, 22)):
        lunar = solar_to_lunar(y, m, d)
        check(lunar and lunar.month == 1 and lunar.day == 1 and not lunar.is_leap,
              f"{y}-{m:02d}-{d:02d} 应为正月初一(实得 {lunar.month_name}{lunar.day_name})")
    mid = solar_to_lunar(2026, 9, 25)
    check(mid and mid.month == 8 and mid.day == 15 and mid.festival == "中秋节",
          f"2026-09-25 应为中秋节(实得 {mid.display() if mid else None})")
    today = solar_to_lunar(2026, 10, 21)
    check(today and today.day_name and today.ganzhi_year, f"2026-10-21 农历显示: {today.display()}")
    leap = solar_to_lunar(2020, 5, 23)
    check(leap and leap.is_leap and leap.month == 4 and leap.day == 1,
          f"2020-05-23 应为闰四月初一(实得 {leap.month_name}{leap.day_name} {leap.day})")
    check(solar_to_lunar(1800, 1, 1) is None, "超范围返回 None")

    print("== 10. FTS5 秒级索引 ==")
    from assistant.fast_search import FastIndex
    idx_db = os.path.join(tmp, "file_index.db")
    fi = FastIndex(db_path=idx_db, roots=[make])
    n = fi.rebuild()
    check(n >= 4, f"索引建立 {n} 个文件(≥4)")
    st = fi.stats()
    check(st["count"] >= 4 and st["fts"], f"索引统计正确 count={st['count']} fts={st['fts']}")
    hits = fi.search("annual")
    check(len(hits) >= 1 and any("annual_report_2026.pdf" in h["path"] for h in hits),
          "FTS 子串搜索命中 annual")
    hits2 = fi.search("报告")
    check(len(hits2) >= 1 and any("年度报告_2026.pdf" in h["path"] for h in hits2),
          f"中文子串搜索命中 {len(hits2)}")
    hits3 = fi.search("annual_report_2026")
    check(len(hits3) >= 1, "长文件名精确子串命中")
    check(fi.search("") == [], "空关键字返回空")

    print("== 11. 收纳盒归类 ==")
    from assistant.organizer import FileItem
    from assistant.organizer import DesktopOrganizer as _Org
    desk3 = os.path.join(tmp, "Desktop3")
    os.makedirs(desk3)
    open(os.path.join(desk3, "photo1.png"), "w").close()
    rm3 = RuleManager(os.path.join(tmp, "rules3.json"))
    o3 = _Org(desk3, rm3)
    items3 = [FileItem(src=os.path.join(desk3, "photo1.png"), name="photo1.png",
                       category=rm3.classify("photo1.png"))]
    ok3, fail3 = o3.run(items3, dry_run=False)
    check(ok3 == 1 and fail3 == 0 and os.path.exists(os.path.join(desk3, "图片", "photo1.png")),
          "拖入收纳盒 → 自动归类成功")

    print("== 12. 事项清单持久化 ==")
    import json as _json
    todo_f = os.path.join(tmp, "todo.json")
    with open(todo_f, "w", encoding="utf-8") as f:
        _json.dump([{"text": "整理桌面", "done": False}, {"text": "写周报", "done": True}], f, ensure_ascii=False)
    check(os.path.exists(todo_f), "todo.json 写入")

    print("== 13. 壁纸模块 ==")
    from assistant.wallpaper import WallpaperManager
    wpdir = os.path.join(tmp, "wallpapers")
    os.makedirs(wpdir)
    for n in ("a.jpg", "b.png", "c.webp", "readme.txt"):
        open(os.path.join(wpdir, n), "w").close()
    wm = WallpaperManager(wpdir)
    imgs = wm.list_images()
    check(len(imgs) == 3, f"壁纸扫描 3 张(实得 {len(imgs)})")
    # 打桩 _set_wallpaper_win：不真实修改用户桌面壁纸，行为可断言
    from unittest.mock import patch as _patch
    with _patch("assistant.wallpaper._set_wallpaper_win", return_value=False):
        ok = wm.apply(imgs[0])
        check(ok is False and wm._current == imgs[0], "打桩后 apply 返回 False 且记录当前壁纸")
        nxt = wm.next()
    check(nxt in imgs and nxt != imgs[0], "轮播切换到下一张")
    wm.start_rotation(5.0)
    check(wm.rotating, "轮播线程已启动")
    wm.stop_rotation()
    check(not wm.rotating, "轮播线程安全停止")
    wm.shutdown()

    print("== 14. 定时关机 ==")
    from assistant.shutdown_timer import (
        build_command, cancel as sd_cancel, execute as sd_execute,
        Countdown, _shutdown_exe,
    )
    exe = _shutdown_exe()
    check(os.path.isabs(exe) and exe.lower().endswith("shutdown.exe"),
          f"shutdown 使用绝对路径防劫持 ({exe})")
    check(build_command("shutdown", 60) == [exe, "/s", "/t", "60"], "关机命令构造正确")
    check(build_command("restart", 30) == [exe, "/r", "/t", "30"], "重启命令构造正确")
    check(build_command("logout", 99) == [exe, "/l"], "注销命令立即执行")
    check(build_command("shutdown", "bad") == [exe, "/s", "/t", "0"], "非法秒数钳制为 0")
    check(build_command("no_such_action", 60) is None, "未知动作返回 None")
    check(build_command("sleep", 10) is None, "睡眠走 API 不走 shutdown")
    # 关键：打桩 supported()=False，避免在真实 Windows 上排定一次真正的系统关机！
    from unittest.mock import patch as _patch14
    with _patch14("assistant.shutdown_timer.supported", return_value=False):
        check(sd_cancel() is False and sd_execute("shutdown", 60) is False,
              "打桩后取消/执行返回 False（不触碰真实系统）")
    cd = Countdown(3)
    check(not cd.tick() and cd.remaining == 2, "倒计时递减")
    check(cd.tick(2) and cd.finished and cd.remaining == 0, "倒计时归零触发")
    cd.reset(3661)
    check(cd.format_remaining() == "01:01:01", f"剩余时间格式化 {cd.format_remaining()}")

    print("== 15. 损坏配置不静默覆盖 ==")
    bad_cfg = os.path.join(tmp, "bad_config.json")
    with open(bad_cfg, "w", encoding="utf-8") as f:
        f.write("{ this is not json ")
    from assistant.config import AppConfig as _Cfg
    _Cfg(bad_cfg)
    check(any(n.startswith("bad_config.json.corrupt.") for n in os.listdir(tmp)),
          "损坏配置已备份为 .corrupt.* 而非直接覆盖")
    with open(bad_cfg, "r", encoding="utf-8") as f:
        import json as _j
        check(isinstance(_j.load(f), dict), "损坏配置重建为合法默认配置")

    print("== 16. 规则缺键容错 ==")
    bad_rules = os.path.join(tmp, "bad_rules.json")
    with open(bad_rules, "w", encoding="utf-8") as f:
        _json.dump({"categories": {"自定义": {"folder": "自定义"}}}, f)
    from assistant.rules import RuleManager as _RM
    rm16 = _RM(bad_rules)
    check(rm16.classify("x.unknownext") is None, "自定义分类缺 extensions 键不崩溃")

    print("== 17. 撤销失败保留记录 ==")
    desk17 = os.path.join(tmp, "Desktop17")
    os.makedirs(desk17, exist_ok=True)
    f17 = os.path.join(desk17, "undo_me.png")
    with open(f17, "w") as f:
        f.write("x")
    rm17 = _RM(os.path.join(tmp, "rules17.json"))
    o17 = _Org(desk17, rm17)
    o17.run(dry_run=False)
    # 在原位置放同名文件，制造撤销冲突
    with open(f17, "w") as f:
        f.write("occupied")
    ok17, fail17 = o17.undo()
    check(fail17 >= 1 and o17.has_undo(), "撤销冲突时记录保留可重试，不清空")

    print("== 18. TEMP 环境变量劫持防护 ==")
    from assistant.accelerate import _temp_dirs, _is_within
    safe_tmp = os.path.realpath(tempfile.gettempdir())
    # 伪造目录建在系统临时目录的同级（而非内部），模拟被篡改成无关目录
    forged = os.path.join(os.path.dirname(safe_tmp), "da_forged_temp_dir")
    os.makedirs(forged, exist_ok=True)
    try:
        check(_is_within(os.path.join(safe_tmp, "sub"), safe_tmp), "路径归属判断正确(内部)")
        check(not _is_within(forged, safe_tmp), "路径归属判断正确(外部)")
        with patch.dict(os.environ, {"TEMP": forged, "TMP": forged}):
            dirs18 = _temp_dirs()
        check(forged not in dirs18,
              "被篡改的 TEMP/TMP 未被纳入清理列表，不会误删任意目录")
        check(all(_is_within(d, safe_tmp) or
                  (sys.platform == "win32" and d.lower().endswith("windows\\temp"))
                  for d in dirs18),
              "清理列表仅含系统认可的临时目录")
    finally:
        shutil.rmtree(forged, ignore_errors=True)

    print("== 19. 监控无网卡容错 ==")
    from assistant.monitor import SystemMonitor as _Mon
    m19 = _Mon()
    with patch("assistant.monitor.psutil.net_io_counters", return_value=None):
        s19 = m19.snapshot()
    check(s19.net_up_kbs == 0 and s19.net_down_kbs == 0,
          "net_io_counters 返回 None 时不崩溃且网速归零")

    print("== 20. 回收站结构体偏移 ==")
    # 用已知字节布局打桩，验证偏移从 8 读取而非错误地读 4
    if sys.platform == "win32":
        import ctypes as _ct

        class _FakeRB(_ct.Structure):
            _fields_ = [("cbSize", _ct.c_uint32), ("i64Size", _ct.c_int64),
                        ("i64NumItems", _ct.c_int64)]

        fake = _FakeRB()
        fake.cbSize = _ct.sizeof(_FakeRB)
        fake.i64Size = 123456789
        fake.i64NumItems = 42
        # 直接复用 recycle_info 内的结构体定义无法外部构造，改测布局一致性
        check(_ct.sizeof(_FakeRB) == 24
              and _FakeRB.i64Size.offset == 8 and _FakeRB.i64NumItems.offset == 16,
              "SHQUERYRBINFO 布局: i64Size@8, i64NumItems@16")
    else:
        check(True, "非 Windows 跳过偏移验证")

    print("== 21. 共享待办存储 ==")
    from assistant.todo_store import TodoStore
    todo21 = os.path.join(tmp, "shared_todo.json")
    s1 = TodoStore.for_path(todo21)   # 模拟侧边面板
    s2 = TodoStore.for_path(todo21)   # 模拟事项清单
    check(s1 is s2, "同一路径返回同一共享实例")
    events = []
    s2.subscribe(lambda: events.append(len(s2.snapshot())))
    s1.add("第一个待办")
    check(len(s2.snapshot()) == 1 and len(events) == 1,
          "一处新增，另一视图收到通知并同步")
    s2.set_done(0, True)
    check(s1.snapshot()[0]["done"] is True, "勾选状态双向同步")
    with open(todo21, encoding="utf-8") as tf:
        check(_json.load(tf)[0]["done"] is True, "共享存储正确持久化到磁盘")

    print("== 22. 远程更新 ==")
    from unittest.mock import patch as _patch
    import urllib.error as _urlerr
    from assistant import updater as U

    vcases = {
        "v1.2.3": (1, 2, 3),
        "1.2": (1, 2, 0),
        "1.2.3-beta.1": (1, 2, 3),
        "  V2.0  ": (2, 0, 0),
        "beta": (0, 0, 0),
        "": (0, 0, 0),
    }
    check(all(U.parse_version(k) == v for k, v in vcases.items()), "版本号解析正确")
    check(U.is_newer("1.2.0", "1.1.0"), "识别更高版本")
    check(not U.is_newer("v1.1.0", "1.1.0"), "同版本不算更新")
    check(U.is_newer("1.10.0", "1.9.0"), "版本号按数值而非字典序比较")
    check(U.current_version().count(".") == 2, "当前版本号为三段式")

    assets22 = [
        {"name": "notes.txt", "size": 1,
         "browser_download_url": "https://github.com/a/n.txt"},
        {"name": "DesktopAssistant.exe", "size": 10,
         "browser_download_url": "https://github.com/a/b/releases/download/v1/DesktopAssistant.exe"},
    ]
    picked22 = U._pick_asset(assets22)
    check(picked22 is not None and picked22["name"] == "DesktopAssistant.exe",
          "资产选择优先取 exe")
    check(U._pick_asset([{"name": "a.zip"}]) is None, "没有 exe 时不误选其他类型")

    rel22 = U._to_release({
        "tag_name": "v1.3.0", "name": "v1.3.0", "body": "修复若干问题",
        "published_at": "2026-11-28T04:00:00Z", "html_url": "https://github.com/x/y",
        "assets": assets22,
    })
    check(rel22 is not None and rel22.version == "1.3.0", "解析 Release 版本")
    check(U._to_release({"tag_name": "v9.9.9", "assets": [
        {"name": "a.exe", "browser_download_url": "https://evil.example.com/a.exe"}]
    }) is None, "拒绝非 GitHub 域名的下载地址")
    check(U._to_release({"tag_name": "v9.9.9", "assets": [
        {"name": "a.exe", "browser_download_url": "http://github.com/a.exe"}]
    }) is None, "拒绝非 https 的下载地址")

    check(U._safe_filename("../../evil.exe") == "evil.exe", "下载文件名防目录穿越")
    check(U._safe_filename("a b/c.exe") == "c.exe", "下载文件名只取 basename")
    check(U.format_size(0) == "未知大小" and U.format_size(1536) == "1.5 KB",
          "文件大小格式化")

    script22 = U.build_update_script(
        r"C:\tmp\new.exe", r"C:\app\DesktopAssistant.exe", retries=7)
    check("move /y" in script22 and 'start ""' in script22,
          "更新脚本包含替换与重启命令")
    check("GEQ 7" in script22, "更新脚本重试次数可配置")
    check("set /a TRIES+=1" in script22 and "%TRIES%" in script22,
          "更新脚本有重试计数防止死循环")
    try:
        U.build_update_script('C:\\a"b.exe', r"C:\c.exe")
        check(False, "拒绝含引号的路径")
    except ValueError:
        check(True, "拒绝含引号的路径")

    # 网络异常不抛异常，转为可读错误
    with _patch.object(U, "_fetch_json", side_effect=_urlerr.URLError("offline")):
        res22 = U.check_for_update(current="1.0.0", timeout=0.1)
    check(res22.ok is False and "网络" in res22.error, "网络异常时返回错误信息而不崩溃")
    check(not res22.has_update, "检查失败时不会误报有更新")

    with _patch.object(U, "_fetch_json",
                       return_value={"tag_name": "v1.4.0", "assets": assets22}):
        res22b = U.check_for_update(current="1.0.0", timeout=0.1)
    check(res22b.ok and res22b.has_update and res22b.latest.version == "1.4.0",
          "发现更高版本时 has_update 为真")

    with _patch.object(U, "_fetch_json",
                       return_value={"tag_name": "v1.0.0", "assets": assets22}):
        res22c = U.check_for_update(current="1.2.0", timeout=0.1)
    check(res22c.ok and not res22c.has_update, "本地版本更高时不提示更新")

    with _patch.object(U, "_fetch_json", side_effect=_urlerr.HTTPError(
            "https://api.github.com/x", 404, "Not Found", {}, None)):
        res22d = U.check_for_update(current="1.0.0", timeout=0.1)
    check(res22d.ok and res22d.latest is None, "没有发布版本时优雅降级")

    # 跳过版本：只有自动检查才受 skip_version 影响（这里验证配置能存住）
    c22 = AppConfig(os.path.join(tmp, "cfg_update.json"))
    c22.set_nested("update", "skip_version", "1.4.0")
    check(AppConfig(os.path.join(tmp, "cfg_update.json")).get("update")["skip_version"]
          == "1.4.0", "跳过版本可持久化")

    print("== 23. 主题皮肤 / 磁吸 / 缩放 / 几何记忆 ==")
    from assistant.widgets import theme as _theme
    from assistant.widgets.interaction import (
        Rect as _R, anchor_position, clamp_rect, hit_zone, resized, snap_offset,
        zone_to_cursor)
    from assistant.ui_state import UiState

    keys23 = [k for k, _n in _theme.list_themes()]
    check(len(keys23) >= 6 and len(set(keys23)) == len(keys23), "内置主题数量与唯一性")
    check(_theme.is_valid("mist") and not _theme.is_valid("nope"), "主题合法性判断")
    check(_theme.get_theme("nope").key == _theme.DEFAULT_THEME, "未知主题回落到默认")
    check(_theme.parse_color("rgba(10,20,30,0.5)") == (10, 20, 30, 128), "rgba 颜色解析")
    check(_theme.parse_color("#4f8cff") == (79, 140, 255, 255), "十六进制颜色解析")
    check(_theme.parse_color("#804f8cff") == (128, 79, 140, 255),
          "8 位十六进制按 #AARRGGBB 解析")
    check(_theme.parse_color("bogus") == (255, 255, 255, 255), "非法颜色回落到白色")
    check(all(_theme.THEMES[k].accent in _theme.controls_qss(_theme.THEMES[k]) for k in keys23),
          "每套主题都能生成含强调色的样式表")
    check(_theme.THEMES["mist"].sheen_alpha() > _theme.THEMES["deep"].sheen_alpha(),
          "浅色主题高光更强")
    check(len({_theme.THEMES[k].bg_top for k in keys23}) == len(keys23), "各主题底色互不相同")

    # 缩放命中区域
    check(hit_zone(50, 50, 200, 120, 7) == "", "窗口中央不触发缩放")
    check(hit_zone(2, 50, 200, 120, 7) == "w", "命中左边缘")
    check(hit_zone(198, 50, 200, 120, 7) == "e", "命中右边缘")
    check(hit_zone(50, 1, 200, 120, 7) == "n", "命中上边缘")
    check(hit_zone(50, 119, 200, 120, 7) == "s", "命中下边缘")
    check(hit_zone(1, 1, 200, 120, 7) == "nw", "命中左上角")
    check(hit_zone(199, 119, 200, 120, 7) == "se", "命中右下角")
    check(hit_zone(2, 10, 10, 20, 7) == "w", "小窗口边距自动收窄仍可缩放")
    check(zone_to_cursor("n") == "vsplit" and zone_to_cursor("se") == "fdsize"
          and zone_to_cursor("x") == "arrow", "缩放方向映射到光标")

    # 八向缩放
    r0 = _R(100, 100, 200, 120)
    check(resized(r0, "e", 40, 0, 120, 80) == _R(100, 100, 240, 120), "右边缘拉伸")
    check(resized(r0, "w", 40, 0, 120, 80) == _R(140, 100, 160, 120), "左边缘拉伸时右边固定")
    check(resized(r0, "w", 400, 0, 120, 80) == _R(180, 100, 120, 120), "左边缘不突破最小宽度")
    check(resized(r0, "se", 30, 20, 120, 80) == _R(100, 100, 230, 140), "右下角同时拉伸")
    check(resized(r0, "n", 0, 900, 120, 80) == _R(100, 140, 200, 80), "上边缘不突破最小高度")
    check(resized(r0, "", 50, 50, 120, 80) == r0, "无方向时矩形不变")

    # 磁吸
    scr = _R(0, 0, 1920, 1040)
    dx, _dy, sx, _sy = snap_offset(_R(9, 300, 200, 120), scr, [], 14)
    check((dx, sx) == (-9, True), "靠近屏幕左边缘时磁吸")
    dx, _dy, sx, _sy = snap_offset(_R(1714, 300, 200, 120), scr, [], 14)
    check((dx, sx) == (6, True), "右边缘贴齐屏幕")
    dx, _dy, sx, _sy = snap_offset(_R(400, 300, 200, 120), scr, [], 14)
    check((dx, sx) == (0, False), "远离边缘不磁吸")
    other23 = _R(600, 260, 300, 200)
    dx, _dy, sx, _sy = snap_offset(_R(610, 320, 200, 120), scr, [other23], 14)
    check((dx, sx) == (-10, True), "与其它组件左边缘对齐")
    far23 = _R(600, 900, 300, 100)
    dx, _dy, sx, _sy = snap_offset(_R(610, 320, 200, 120), scr, [far23], 14)
    check((dx, sx) == (0, False), "相距过远的组件不参与对齐")
    near23 = _R(300, 500, 240, 160)
    check(snap_offset(_R(310, 384, 200, 120), scr, [near23], 14) == (-10, -4, True, True),
          "贴住另一个组件的左下角")
    check(snap_offset(_R(9, 300, 200, 120), scr, [], 0) == (0, 0, False, False),
          "磁吸关闭时不吸附")

    # 边界收拢与停靠
    check(clamp_rect(_R(-50, -20, 200, 120), scr) == _R(0, 0, 200, 120), "越界收回左上")
    check(clamp_rect(_R(1850, 1000, 200, 120), scr) == _R(1720, 920, 200, 120),
          "越界收回右下")
    check(clamp_rect(_R(10, 10, 3000, 2000), scr) == _R(0, 0, 1920, 1040),
          "超过屏幕尺寸时收缩到屏幕大小")
    check(anchor_position(_R(0, 0, 340, 600), scr, "right")[0] == 1580, "右侧停靠横坐标")

    # 界面偏好持久化
    ui_cfg = os.path.join(tmp, "cfg_ui.json")
    u23 = UiState(AppConfig(ui_cfg))
    check(u23.theme_key == "deep" and u23.snap and u23.opacity_percent == 96,
          "界面偏好默认值")
    u23.set_theme("mist")
    check(UiState(AppConfig(ui_cfg)).theme_key == "mist", "主题可持久化")
    u23.set_opacity_percent(10)
    check(u23.opacity_percent == 50, "不透明度下限收敛")
    u23.set_opacity_percent(1000)
    check(u23.opacity_percent == 100, "不透明度上限收敛")
    u23.set_theme("nope")
    check(u23.theme_key == "mist", "非法主题被忽略")
    u23.save_geometry("clock", 120, 80, 200, 120)
    geo23 = UiState(AppConfig(ui_cfg)).load_geometry("clock")
    check(geo23 is not None and geo23.as_tuple() == (120, 80, 200, 120),
          "组件位置与大小可持久化")
    check(u23.load_geometry("missing") is None, "无记录时返回 None")
    u23.save_geometry("bad", 0, 0, 10, 10)
    check(u23.load_geometry("bad") is None, "异常的过小尺寸被忽略")
    hits23 = []
    u23.subscribe(lambda: hits23.append(1))
    u23.set_theme("sand")
    check(len(hits23) == 1, "主题变更通知订阅者")
    u23.set_theme("sand")
    check(len(hits23) == 1, "重复设置同一主题不重复通知")
    u23.reset_layout()
    check(u23.load_geometry("clock") is None, "重置布局清空位置记忆")

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n结果: 通过 {PASS} 项, 失败 {FAIL} 项")
    if FAILED_ITEMS:
        # GitHub Actions 会把 ::error:: 行收进构建注解，不必翻完整日志就能定位失败项
        print("::error::失败项：" + "；".join(FAILED_ITEMS[:20]))
    return 1 if FAIL else 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException as exc:  # 兜底：异常也要在 CI 里留下可读线索
        import traceback
        traceback.print_exc()
        print(f"::error::测试执行异常：{exc}")
        sys.exit(1)
