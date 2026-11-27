# -*- coding: utf-8 -*-
"""已安装软件与启动项管理（仅 Windows，通过注册表 Uninstall 项）。"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class InstalledApp:
    name: str
    display_version: str = ""
    install_location: str = ""
    uninstall_string: str = ""
    publisher: str = ""


_REGISTER_PATHS = [
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
]


def _read_registry(root, subkey):
    import winreg
    try:
        key = winreg.OpenKey(root, subkey)
    except OSError:
        return []
    out = []
    i = 0
    while True:
        try:
            name = winreg.EnumKey(key, i)
        except OSError:
            break
        i += 1
        try:
            with winreg.OpenKey(root, subkey + "\\" + name) as sk:
                values = {}
                j = 0
                while True:
                    try:
                        vname, vdata, _ = winreg.EnumValue(sk, j)
                        values[vname] = vdata
                        j += 1
                    except OSError:
                        break
            out.append((name, values))
        except OSError:
            continue
    winreg.CloseKey(key)
    return out


def list_installed_apps() -> List[InstalledApp]:
    """枚举系统已安装软件（去重）。非 Windows 返回空。"""
    if sys.platform != "win32":
        return []
    import winreg
    apps: dict = {}
    for root, sub in ((winreg.HKEY_CURRENT_USER, _REGISTER_PATHS[0]),
                      (winreg.HKEY_LOCAL_MACHINE, _REGISTER_PATHS[0]),
                      (winreg.HKEY_LOCAL_MACHINE, _REGISTER_PATHS[1])):
        for _, values in _read_registry(root, sub):
            name = values.get("DisplayName", "")
            if not name:
                continue
            apps.setdefault(name, InstalledApp(
                name=name,
                display_version=str(values.get("DisplayVersion", "") or ""),
                install_location=str(values.get("InstallLocation", "") or ""),
                uninstall_string=str(values.get("UninstallString", "") or ""),
                publisher=str(values.get("Publisher", "") or ""),
            ))
    return sorted(apps.values(), key=lambda a: a.name.lower())


def uninstall_app(app: InstalledApp) -> bool:
    """调用官方卸载命令。返回是否成功启动。

    用列表参数 + shell=False 启动，避免带引号路径+参数的解析歧义；
    并拒绝明显的危险命令（cmd /c、rundll32 等），降低注册表被篡改后的执行风险。
    """
    if not app.uninstall_string:
        return False
    try:
        if sys.platform != "win32":
            return False
        # 解析带引号的可执行路径与参数
        argv = __import__("shlex").split(app.uninstall_string, posix=False)
        argv = [a.strip('"') for a in argv if a.strip()]
        if not argv:
            return False
        exe_name = os.path.basename(argv[0]).lower()
        if exe_name in {"cmd.exe", "cmd", "rundll32.exe", "rundll32", "powershell.exe"}:
            return False
        # 仅当可执行文件确实存在时才启动
        if not os.path.isfile(argv[0]):
            return False
        subprocess.Popen(argv, shell=False, cwd=os.path.dirname(argv[0]) or None)
        return True
    except Exception:
        return False


def open_app_location(app: InstalledApp) -> bool:
    if app.install_location and os.path.isdir(app.install_location):
        try:
            if sys.platform == "win32":
                os.startfile(app.install_location)
                return True
        except Exception:
            pass
    return False


def startup_items() -> List[InstalledApp]:
    """读取 HKCU 启动项。非 Windows 返回空。"""
    if sys.platform != "win32":
        return []
    import winreg
    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key)
    except OSError:
        return []
    items: List[InstalledApp] = []
    j = 0
    try:
        while True:
            try:
                name, value, _ = winreg.EnumValue(k, j)
                items.append(InstalledApp(name=name, uninstall_string=str(value)))
                j += 1
            except OSError:
                break
    finally:
        winreg.CloseKey(k)
    return items


def set_auto_start(enabled: bool, app_path: Optional[str] = None) -> None:
    """设置开机自启（当前用户 Run 项）。app_path 缺省取当前进程真实路径。"""
    if sys.platform != "win32":
        return
    import winreg
    name = "DesktopAssistant"
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Run",
                             0, winreg.KEY_SET_VALUE)
    except OSError:
        return
    try:
        if enabled:
            if app_path is None:
                # 冻结环境下 sys.executable 才是 exe 真实路径
                app_path = os.path.realpath(sys.executable)
            # 转义路径中的引号，避免破坏注册表命令行格式
            safe = app_path.replace('"', '""')
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, f'"{safe}"')
        else:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
    except OSError:
        pass
    finally:
        winreg.CloseKey(key)
