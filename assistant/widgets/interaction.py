# -*- coding: utf-8 -*-
"""窗口交互的纯几何逻辑：磁吸、八向缩放、边界收拢。

刻意不依赖 Qt，只用整数矩形做运算，方便单元测试覆盖。
BaseWidget 负责把结果应用到真实窗口上。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence, Tuple

# 八个缩放方向 + 空字符串（非边缘）
ZONES = ("", "n", "s", "e", "w", "ne", "nw", "se", "sw")

# 方向 → 光标名（由 BaseWidget 映射为 Qt.CursorShape）
ZONE_CURSORS = {
    "": "arrow",
    "n": "vsplit",
    "s": "vsplit",
    "e": "hsplit",
    "w": "hsplit",
    "ne": "bdresize",
    "sw": "bdresize",
    "nw": "fdsize",
    "se": "fdsize",
}

# 磁吸时，两个窗口在垂直/水平方向需要大致相邻才参与对齐，避免远处窗口互相拉扯
SNAP_NEIGHBOR_GAP = 56


@dataclass(frozen=True)
class Rect:
    """整数矩形（左上角 + 宽高）。"""

    x: int
    y: int
    w: int
    h: int

    @property
    def left(self) -> int:
        return self.x

    @property
    def top(self) -> int:
        return self.y

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h

    @property
    def center_x(self) -> int:
        return self.x + self.w // 2

    @property
    def center_y(self) -> int:
        return self.y + self.h // 2

    def as_tuple(self) -> Tuple[int, int, int, int]:
        return (self.x, self.y, self.w, self.h)

    def moved(self, x: int, y: int) -> "Rect":
        return Rect(int(x), int(y), self.w, self.h)

    @classmethod
    def from_seq(cls, seq: Sequence) -> "Rect":
        x, y, w, h = (int(v) for v in seq[:4])
        return cls(x, y, w, h)


def hit_zone(local_x: int, local_y: int, w: int, h: int, margin: int = 7) -> str:
    """判断鼠标落在窗口的哪个缩放区域，返回 ZONES 中的值。

    margin 会自动收窄，保证小窗口中心仍可拖动。
    """
    if w <= 0 or h <= 0:
        return ""
    m = max(2, min(int(margin), min(w, h) // 3))
    horiz = ""
    vert = ""
    if local_x < m:
        horiz = "w"
    elif local_x > w - m:
        horiz = "e"
    if local_y < m:
        vert = "n"
    elif local_y > h - m:
        vert = "s"
    return vert + horiz


def resized(origin: Rect, zone: str, dx: int, dy: int,
            min_w: int, min_h: int) -> Rect:
    """按拖动方向计算缩放后的矩形，并保证不小于最小尺寸。

    拖动左/上边时位置会跟着变，右/下边固定；不会出现负尺寸。
    """
    if not zone:
        return origin
    x, y, w, h = origin.x, origin.y, origin.w, origin.h
    min_w = max(1, int(min_w))
    min_h = max(1, int(min_h))

    if "w" in zone:
        right = origin.right
        w = max(min_w, origin.w - dx)
        x = right - w
    elif "e" in zone:
        w = max(min_w, origin.w + dx)

    if "n" in zone:
        bottom = origin.bottom
        h = max(min_h, origin.h - dy)
        y = bottom - h
    elif "s" in zone:
        h = max(min_h, origin.h + dy)

    return Rect(int(x), int(y), int(w), int(h))


def clamp_rect(r: Rect, screen: Rect) -> Rect:
    """把窗口收拢回屏幕可用区域：放得下就完整显示，放不下就贴左上。"""
    w = min(r.w, screen.w)
    h = min(r.h, screen.h)
    x = min(max(r.x, screen.left), screen.right - w)
    y = min(max(r.y, screen.top), screen.bottom - h)
    return Rect(int(x), int(y), int(w), int(h))


def _neighbor_y(r: Rect, o: Rect) -> bool:
    return o.top <= r.bottom + SNAP_NEIGHBOR_GAP and o.bottom >= r.top - SNAP_NEIGHBOR_GAP


def _neighbor_x(r: Rect, o: Rect) -> bool:
    return o.left <= r.right + SNAP_NEIGHBOR_GAP and o.right >= r.left - SNAP_NEIGHBOR_GAP


def snap_offset(r: Rect, screen: Rect, others: Iterable[Rect],
                threshold: int = 14) -> Tuple[int, int, bool, bool]:
    """计算磁吸位移。

    返回 (dx, dy, 水平已吸附, 垂直已吸附)。吸附目标包括屏幕可用区域四边，
    以及其他组件窗口的左/右/上/下边缘（含"贴着另一个窗口外侧"的对齐）。
    超过 threshold 的候选不生效，保证不影响正常自由拖动。
    """
    if threshold <= 0:
        return (0, 0, False, False)

    others = list(others)
    xs = [screen.left, screen.right - r.w]
    ys = [screen.top, screen.bottom - r.h]
    for o in others:
        if _neighbor_y(r, o):
            xs.extend((o.left, o.right, o.left - r.w, o.right - r.w))
        if _neighbor_x(r, o):
            ys.extend((o.top, o.bottom, o.top - r.h, o.bottom - r.h))

    best_dx = 0
    best_abs = threshold + 1
    for target in xs:
        d = int(target) - r.x
        if abs(d) < best_abs:
            best_abs = abs(d)
            best_dx = d
    snapped_x = best_abs <= threshold

    best_dy = 0
    best_abs = threshold + 1
    for target in ys:
        d = int(target) - r.y
        if abs(d) < best_abs:
            best_abs = abs(d)
            best_dy = d
    snapped_y = best_abs <= threshold

    return (best_dx if snapped_x else 0,
            best_dy if snapped_y else 0,
            snapped_x, snapped_y)


def zone_to_cursor(zone: str) -> str:
    return ZONE_CURSORS.get(zone, "arrow")


def anchor_position(r: Rect, screen: Rect, edge: str = "right") -> Tuple[int, int]:
    """把窗口贴到屏幕某一侧（用于侧边面板首次停靠）。"""
    if edge == "right":
        return (screen.right - r.w, screen.top + max(0, (screen.h - r.h) // 3))
    if edge == "left":
        return (screen.left, screen.top + max(0, (screen.h - r.h) // 3))
    if edge == "top":
        return (max(0, (screen.w - r.w) // 2), screen.top)
    return (max(0, (screen.w - r.w) // 2), max(0, (screen.h - r.h) // 2))
