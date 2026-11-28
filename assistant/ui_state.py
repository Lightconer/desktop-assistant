# -*- coding: utf-8 -*-
"""界面偏好状态：主题、透明度、磁吸开关与每个小组件的位置/尺寸记忆。

小组件只依赖这个小对象，不直接读写配置文件，便于单独测试与替换。
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

from .config import AppConfig
from .widgets.interaction import Rect
from .widgets.theme import DEFAULT_THEME, get_theme, is_valid

OPACITY_MIN = 50
OPACITY_MAX = 100
OPACITY_DEFAULT = 96
SNAP_DISTANCE_DEFAULT = 14


class UiState:
    """界面偏好的读写入口（线程内使用；写盘交给 AppConfig 的锁）。"""

    def __init__(self, cfg: Optional[AppConfig] = None):
        self.cfg = cfg
        self._listeners: List[Callable[[], None]] = []

    # ------------------------------------------------------------ 只读取值
    @property
    def _ui(self) -> Dict:
        if self.cfg is None:
            return {}
        node = self.cfg.get("ui")
        return node if isinstance(node, dict) else {}

    @property
    def theme_key(self) -> str:
        key = str(self._ui.get("theme") or DEFAULT_THEME)
        return key if is_valid(key) else DEFAULT_THEME

    @property
    def theme(self):
        return get_theme(self.theme_key)

    @property
    def opacity(self) -> float:
        """窗口不透明度，0.5 ~ 1.0。"""
        raw = self._ui.get("opacity", OPACITY_DEFAULT)
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = OPACITY_DEFAULT
        value = max(OPACITY_MIN, min(OPACITY_MAX, value))
        return value / 100.0

    @property
    def opacity_percent(self) -> int:
        return int(round(self.opacity * 100))

    @property
    def snap(self) -> bool:
        return bool(self._ui.get("snap", True))

    @property
    def snap_distance(self) -> int:
        try:
            value = int(self._ui.get("snap_distance", SNAP_DISTANCE_DEFAULT))
        except (TypeError, ValueError):
            value = SNAP_DISTANCE_DEFAULT
        return max(0, min(60, value))

    # ------------------------------------------------------------ 写入
    def _set(self, key: str, value) -> None:
        if self.cfg is None:
            return
        self.cfg.set_nested("ui", key, value)
        self._notify()

    def set_theme(self, key: str) -> None:
        if not is_valid(key) or key == self.theme_key:
            return
        self._set("theme", key)

    def set_opacity_percent(self, percent: int) -> None:
        value = max(OPACITY_MIN, min(OPACITY_MAX, int(percent)))
        if value == self.opacity_percent:
            return
        self._set("opacity", value)

    def set_snap(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self.snap:
            return
        self._set("snap", enabled)

    # ------------------------------------------------------------ 几何记忆
    def _geometry_map(self) -> Dict:
        geo = self._ui.get("geometry")
        return geo if isinstance(geo, dict) else {}

    def load_geometry(self, key: str) -> Optional[Rect]:
        raw = self._geometry_map().get(key)
        if not isinstance(raw, (list, tuple)) or len(raw) < 4:
            return None
        try:
            rect = Rect.from_seq(raw)
        except (TypeError, ValueError):
            return None
        if rect.w < 24 or rect.h < 24:
            return None
        return rect

    def save_geometry(self, key: str, x: int, y: int, w: int, h: int) -> None:
        if self.cfg is None or not key:
            return
        current = self._geometry_map().get(key)
        new = [int(x), int(y), int(w), int(h)]
        if isinstance(current, (list, tuple)) and list(current[:4]) == new:
            return
        # 直接改嵌套字典再整体保存，避免每次都做一次深拷贝合并
        ui = self.cfg.get("ui")
        if not isinstance(ui, dict):
            ui = {}
        geo = ui.get("geometry")
        if not isinstance(geo, dict):
            geo = {}
        geo[key] = new
        ui["geometry"] = geo
        self.cfg.set_nested("ui", "geometry", geo)

    def reset_layout(self) -> None:
        if self.cfg is None:
            return
        self.cfg.set_nested("ui", "geometry", {})
        self._notify()

    # ------------------------------------------------------------ 变更通知
    def subscribe(self, cb: Callable[[], None]) -> None:
        if cb not in self._listeners:
            self._listeners.append(cb)

    def unsubscribe(self, cb: Callable[[], None]) -> None:
        if cb in self._listeners:
            self._listeners.remove(cb)

    def _notify(self) -> None:
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:  # noqa: BLE001 单个订阅者异常不影响其余界面
                pass
