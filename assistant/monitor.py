# -*- coding: utf-8 -*-
"""系统监控：CPU / 内存 / 磁盘 / 网速（基于 psutil）。"""

from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass
from typing import Dict

try:
    import psutil
    _HAS_PSUTIL = True
except Exception:
    psutil = None
    _HAS_PSUTIL = False


@dataclass
class Snapshot:
    cpu_percent: float
    mem_percent: float
    mem_used_gb: float
    mem_total_gb: float
    disk_percent: float
    net_up_kbs: float
    net_down_kbs: float


def _system_drive() -> str:
    """Windows 下取系统盘根路径；'/' 在无网卡/多盘环境下含义不明确。"""
    if sys.platform == "win32":
        root = os.environ.get("SystemDrive") or os.path.splitdrive(
            os.path.abspath(sys.argv[0]))[0]
        return (root or "C:") + os.sep
    return os.sep


_shared_monitor: Optional["SystemMonitor"] = None


def shared_monitor() -> "SystemMonitor":
    """返回全局共享的监控实例，避免多个组件重复轮询 psutil。"""
    global _shared_monitor
    if _shared_monitor is None:
        _shared_monitor = SystemMonitor()
    return _shared_monitor


class SystemMonitor:
    def __init__(self):
        self._prev = None
        self._prev_t = time.monotonic()
        self._lock = threading.Lock()
        self._disk_path = _system_drive()
        # 共享实例会被多个组件每秒调用，缓存 0.5s 内的结果避免重复系统调用
        self._cached: Optional[Snapshot] = None
        self._cached_at = 0.0
        if _HAS_PSUTIL:
            psutil.cpu_percent(interval=None)  # 预热，避免首次返回 0
            # psutil 在无可用网卡时返回 None，必须判空
            self._prev = psutil.net_io_counters()

    @property
    def available(self) -> bool:
        return _HAS_PSUTIL

    def snapshot(self) -> Snapshot:
        if not _HAS_PSUTIL:
            return Snapshot(0, 0, 0, 0, 0, 0, 0)
        # 多组件共享时短时间内的重复请求直接返回缓存
        now_t = time.monotonic()
        if self._cached is not None and now_t - self._cached_at < 0.5:
            return self._cached
        try:
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory()
            disk = psutil.disk_usage(self._disk_path)
        except Exception:
            # 任一系统指标读取失败不应导致小组件定时器崩溃
            return Snapshot(0, 0, 0, 0, 0, 0, 0)
        now = psutil.net_io_counters()
        with self._lock:
            dt = max(time.monotonic() - self._prev_t, 0.001)
            if now is None or self._prev is None:
                up = down = 0.0
            else:
                # 网卡重置会使计数回退，钳制负值避免显示负网速
                up = max(0, now.bytes_sent - self._prev.bytes_sent) / dt / 1024
                down = max(0, now.bytes_recv - self._prev.bytes_recv) / dt / 1024
            self._prev = now
            self._prev_t = time.monotonic()
        self._cached = Snapshot(
            cpu_percent=cpu,
            mem_percent=mem.percent,
            mem_used_gb=mem.used / (1024 ** 3),
            mem_total_gb=mem.total / (1024 ** 3),
            disk_percent=disk.percent,
            net_up_kbs=up,
            net_down_kbs=down,
        )
        self._cached_at = time.monotonic()
        return self._cached
