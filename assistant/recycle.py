# -*- coding: utf-8 -*-
"""回收站：查询占用信息、清空回收站（仅 Windows，通过 Shell API）。"""

from __future__ import annotations

import sys
from typing import Dict


# SHERB_* 标志：调用方传 0 会弹出系统原生确认/进度对话框，
# 在工作线程中调用不可靠，因此默认静默执行，由业务层负责确认。
SHERB_NOCONFIRMATION = 0x0001
SHERB_NOPROGRESSUI = 0x0002
SHERB_NOSOUND = 0x0004
SHERB_SILENT = SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND


def recycle_info() -> Dict[str, float]:
    """返回 {item_count, bytes}。非 Windows 返回 0。"""
    if sys.platform != "win32":
        return {"item_count": 0, "bytes": 0}
    try:
        import ctypes
        from ctypes import wintypes

        class SHQUERYRBINFO(ctypes.Structure):
            # Win32 布局：cbSize(DWORD)@0 + 4字节对齐填充 + i64Size@8 + i64NumItems@16
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("i64Size", ctypes.c_int64),
                ("i64NumItems", ctypes.c_int64),
            ]

        info = SHQUERYRBINFO()
        info.cbSize = ctypes.sizeof(SHQUERYRBINFO)  # 24，不能写死以免布局差异
        shell32 = ctypes.WinDLL("shell32")
        query = shell32.SHQueryRecycleBinW
        query.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(SHQUERYRBINFO)]
        query.restype = ctypes.c_long
        # pszRootPath=None 表示查询所有驱动器的回收站汇总
        res = query(None, ctypes.byref(info))
        if res != 0:
            return {"item_count": 0, "bytes": 0}
        return {"item_count": max(info.i64NumItems, 0), "bytes": max(info.i64Size, 0)}
    except Exception:
        return {"item_count": 0, "bytes": 0}


def empty_recycle_bin(flags: int = SHERB_SILENT) -> None:
    """清空所有驱动器的回收站。

    flags 默认 SHERB_SILENT（不弹确认框/进度条/声音），由调用方负责用户确认。
    需要单独确认时传 0，但切勿在工作线程中调用（原生模态框可能挂起）。
    """
    if sys.platform != "win32":
        raise RuntimeError("仅 Windows 支持清空回收站。")
    import ctypes
    from ctypes import wintypes
    shell32 = ctypes.WinDLL("shell32")
    func = shell32.SHEmptyRecycleBinW
    func.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.UINT]
    func.restype = ctypes.c_long
    # pszRootPath=None 表示清空所有驱动器的回收站
    res = func(None, None, flags)
    if res != 0:
        raise OSError(f"SHEmptyRecycleBin 返回错误码 {res}")


def human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"
