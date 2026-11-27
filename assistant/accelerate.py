# -*- coding: utf-8 -*-
"""电脑加速：一键清理内存工作集、清理临时文件、可选清空回收站。

说明：Windows 下内存“清理”本质是调用 EmptyWorkingSet 让进程释放可回收内存页，
并非凭空增加物理内存；临时文件清理会跳过被占用的文件。结果如实反馈，不夸大。
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from .recycle import recycle_info, empty_recycle_bin


@dataclass
class CleanResult:
    temp_files: int = 0
    temp_mb: float = 0.0
    recycled: bool = False
    memory_trimmed: bool = False
    skipped: int = 0
    errors: List[str] = None

    def __post_init__(self):
        if self.errors is None:
            self.errors = []


def _empty_working_set_windows() -> bool:
    """遍历全部进程调用 EmptyWorkingSet，让系统回收各进程可释放的内存页。

    需要管理员权限才能处理系统进程；无权限的进程自动跳过。
    只要有任一进程处理成功即返回 True。
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        PROCESS_SET_QUOTA = 0x0100
        PROCESS_QUERY_INFORMATION = 0x0400
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        EmptyWorkingSet = psapi.EmptyWorkingSet
        EmptyWorkingSet.argtypes = [ctypes.c_void_p]
        OpenProcess = kernel32.OpenProcess
        OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        OpenProcess.restype = ctypes.c_void_p
        CloseHandle = kernel32.CloseHandle
        CloseHandle.argtypes = [ctypes.c_void_p]

        pids = _enum_process_ids(psapi)
        ok_count = 0
        for pid in pids:
            handle = OpenProcess(PROCESS_SET_QUOTA | PROCESS_QUERY_INFORMATION, False, pid)
            if not handle or handle == INVALID_HANDLE_VALUE:
                continue
            try:
                if EmptyWorkingSet(handle):
                    ok_count += 1
            finally:
                CloseHandle(handle)
        return ok_count > 0
    except Exception:
        # 兜底：至少清理当前进程
        try:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            kernel32.SetProcessWorkingSetSize.argtypes = [
                wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t]
            handle = kernel32.GetCurrentProcess()
            return bool(kernel32.SetProcessWorkingSetSize(
                handle, ctypes.c_size_t(-1), ctypes.c_size_t(-1)))
        except Exception:
            return False


def _enum_process_ids(psapi) -> List[int]:
    """用 EnumProcesses 枚举当前可见的全部 PID（不依赖 psutil）。"""
    import ctypes
    size = 4096
    while True:
        buf = (ctypes.c_uint32 * size)()
        cb = ctypes.c_uint32()
        if not psapi.EnumProcesses(ctypes.byref(buf), ctypes.sizeof(buf), ctypes.byref(cb)):
            return []
        n = cb.value // ctypes.sizeof(ctypes.c_uint32)
        if n < size:
            return [buf[i] for i in range(n) if buf[i]]
        size *= 2


def _is_within(path: str, parent: str) -> bool:
    """path 是否位于 parent 之内（含自身）。用于阻止 TEMP 环境变量劫持。"""
    try:
        path = os.path.normcase(os.path.realpath(path))
        parent = os.path.normcase(os.path.realpath(parent))
        return path == parent or path.startswith(parent.rstrip(os.sep) + os.sep)
    except OSError:
        return False


def _temp_dirs() -> List[str]:
    """只返回系统认可的临时目录，防止 TEMP/TMP 被篡改成任意目录造成误删。

    允许集合 = 进程真实临时目录(tempfile) + Windows 系统临时目录(SystemRoot\\Temp)。
    环境变量指向的路径必须位于其中之一才会被采纳。
    """
    system_tmp = os.path.realpath(tempfile.gettempdir())
    allowed = [system_tmp]
    dirs: List[str] = []
    if sys.platform == "win32":
        root = os.environ.get("SystemRoot", "C:\\Windows")
        sys_tmp = os.path.join(root, "Temp")
        if _is_within(sys_tmp, root) and os.path.isdir(sys_tmp):
            allowed.append(sys_tmp)
        for env in ("TEMP", "TMP"):
            p = os.environ.get(env)
            # 环境变量路径必须落在允许集合内，否则拒绝（防劫持）
            if (p and os.path.isdir(p)
                    and any(_is_within(p, a) for a in allowed)
                    and p not in dirs):
                dirs.append(p)
        for a in allowed:
            if a not in dirs:
                dirs.append(a)
    else:
        dirs.append(system_tmp)
    return dirs or allowed


def clean_temp_files(on_progress: Optional[Callable[[str], None]] = None,
                     min_age_days: float = 0.0) -> Tuple[int, float, int]:
    """清理临时文件。返回 (删除文件数, 释放MB, 跳过数)。

    min_age_days 默认 0 保持旧行为；>0 时只清理超过该天数的文件。
    跳过 PyInstaller onefile 的 _MEI* 解压目录与其他程序的安装目录。
    """
    count = 0
    freed = 0.0
    skipped = 0
    cutoff = time.time() - min_age_days * 86400 if min_age_days > 0 else None
    for d in _temp_dirs():
        if on_progress:
            on_progress(f"清理 {d} …")
        try:
            for root, dirs, files in os.walk(d):
                # 原地过滤：不进入 onefile 解压目录/安装器临时目录
                dirs[:] = [dn for dn in dirs
                           if not dn.startswith("_MEI") and not dn.startswith("nsis")
                           and not dn.lower().startswith("is-")]
                for name in files:
                    try:
                        p = os.path.join(root, name)
                        if cutoff is not None:
                            try:
                                if os.path.getmtime(p) > cutoff:
                                    skipped += 1
                                    continue
                            except OSError:
                                skipped += 1
                                continue
                        size = os.path.getsize(p)
                        os.remove(p)
                        count += 1
                        freed += size / (1024 * 1024)
                    except OSError:
                        skipped += 1
        except OSError:
            pass
    return count, freed, skipped


def one_click_clean(config=None, on_progress: Optional[Callable[[str], None]] = None) -> CleanResult:
    """一键加速：按配置清理临时文件 / 内存 / 回收站。"""
    result = CleanResult()
    opts = (config.get("accelerate") if config else None) or {}

    if opts.get("clean_temp", True):
        result.temp_files, result.temp_mb, result.skipped = clean_temp_files(on_progress)

    if opts.get("clear_recycle", False):
        try:
            before = recycle_info()["item_count"]
            # 默认 SHERB_SILENT：不在后台线程弹出系统原生确认框
            empty_recycle_bin()
            # 清空后复核，避免 API 返回 S_OK 但实际未清空时误报
            result.recycled = recycle_info()["item_count"] < max(before, 1)
        except Exception as e:
            result.errors.append(f"清空回收站失败：{e}")

    if opts.get("clean_memory", True):
        if sys.platform == "win32":
            result.memory_trimmed = _empty_working_set_windows()
        else:
            result.memory_trimmed = False

    return result
