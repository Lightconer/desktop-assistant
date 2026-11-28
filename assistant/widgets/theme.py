# -*- coding: utf-8 -*-
"""外观主题：纯数据 + 样式表生成，不依赖 Qt，便于单独测试。

每套主题包含卡片渐变底色、边框、主次文字色、强调色与控件表面色。
所有小组件共用同一套主题，切换后整体外观保持一致。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

DEFAULT_THEME = "deep"


@dataclass(frozen=True)
class Theme:
    key: str
    name: str
    bg_top: str          # 卡片渐变起始色（rgba）
    bg_bottom: str       # 卡片渐变结束色（rgba）
    border: str          # 卡片描边
    text: str            # 主文字
    text_dim: str        # 次要文字
    accent: str          # 强调色（选中/高亮/磁吸反馈）
    accent_soft: str     # 强调色低透明度（选中背景）
    surface: str         # 控件底色
    surface_hover: str   # 控件悬停底色
    field: str           # 输入框底色
    scroll: str          # 滚动条手柄
    is_dark: bool = True
    radius: int = 16

    def sheen_alpha(self) -> int:
        """顶部高光强度：浅色主题需要更强的白，深色主题轻微即可。"""
        return 90 if self.is_dark else 150


THEMES: Dict[str, Theme] = {
    "deep": Theme(
        key="deep", name="深空蓝",
        bg_top="rgba(32,45,66,0.93)", bg_bottom="rgba(16,24,38,0.96)",
        border="rgba(255,255,255,0.16)",
        text="#f2f7ff", text_dim="#9db8d8",
        accent="#4f8cff", accent_soft="rgba(79,140,255,0.22)",
        surface="rgba(255,255,255,0.08)", surface_hover="rgba(255,255,255,0.15)",
        field="rgba(255,255,255,0.10)", scroll="rgba(255,255,255,0.22)",
        is_dark=True, radius=16,
    ),
    "midnight": Theme(
        key="midnight", name="午夜黑",
        bg_top="rgba(30,30,36,0.93)", bg_bottom="rgba(12,12,15,0.96)",
        border="rgba(255,255,255,0.14)",
        text="#f5f5f7", text_dim="#a1a1aa",
        accent="#8b7bff", accent_soft="rgba(139,123,255,0.22)",
        surface="rgba(255,255,255,0.07)", surface_hover="rgba(255,255,255,0.13)",
        field="rgba(255,255,255,0.09)", scroll="rgba(255,255,255,0.20)",
        is_dark=True, radius=16,
    ),
    "mist": Theme(
        key="mist", name="薄雾白",
        bg_top="rgba(252,253,255,0.95)", bg_bottom="rgba(237,242,249,0.97)",
        border="rgba(15,23,42,0.12)",
        text="#1e2a3a", text_dim="#5b6b80",
        accent="#2f6bff", accent_soft="rgba(47,107,255,0.16)",
        surface="rgba(15,23,42,0.06)", surface_hover="rgba(15,23,42,0.11)",
        field="rgba(255,255,255,0.85)", scroll="rgba(15,23,42,0.22)",
        is_dark=False, radius=16,
    ),
    "sand": Theme(
        key="sand", name="暖砂",
        bg_top="rgba(253,248,240,0.95)", bg_bottom="rgba(242,232,217,0.97)",
        border="rgba(90,62,35,0.14)",
        text="#3b2f22", text_dim="#7a6a56",
        accent="#c2762c", accent_soft="rgba(194,118,44,0.18)",
        surface="rgba(90,62,35,0.07)", surface_hover="rgba(90,62,35,0.13)",
        field="rgba(255,255,255,0.80)", scroll="rgba(90,62,35,0.22)",
        is_dark=False, radius=16,
    ),
    "mint": Theme(
        key="mint", name="薄荷",
        bg_top="rgba(238,252,247,0.95)", bg_bottom="rgba(214,243,233,0.97)",
        border="rgba(10,70,52,0.13)",
        text="#12352b", text_dim="#4e7268",
        accent="#17a67a", accent_soft="rgba(23,166,122,0.18)",
        surface="rgba(10,70,52,0.06)", surface_hover="rgba(10,70,52,0.12)",
        field="rgba(255,255,255,0.82)", scroll="rgba(10,70,52,0.20)",
        is_dark=False, radius=16,
    ),
    "sakura": Theme(
        key="sakura", name="樱粉",
        bg_top="rgba(255,247,250,0.95)", bg_bottom="rgba(250,230,238,0.97)",
        border="rgba(120,40,70,0.13)",
        text="#48232f", text_dim="#8a6472",
        accent="#e05b8f", accent_soft="rgba(224,91,143,0.18)",
        surface="rgba(120,40,70,0.06)", surface_hover="rgba(120,40,70,0.12)",
        field="rgba(255,255,255,0.82)", scroll="rgba(120,40,70,0.20)",
        is_dark=False, radius=16,
    ),
}


def get_theme(key: Optional[str]) -> Theme:
    """按 key 取主题，未知 key 回落到默认主题（不抛异常）。"""
    if key and key in THEMES:
        return THEMES[key]
    return THEMES[DEFAULT_THEME]


def list_themes() -> List[Tuple[str, str]]:
    """返回 [(key, 显示名)]，用于设置页下拉与右键菜单。"""
    return [(t.key, t.name) for t in THEMES.values()]


def is_valid(key: str) -> bool:
    return key in THEMES


def parse_color(css: str) -> Tuple[int, int, int, int]:
    """把 CSS 颜色解析成 (r, g, b, a)，供 QPainter 使用（QColor 不认 rgba() 写法）。

    8 位十六进制按 #AARRGGBB 解析（与 Qt 一致）。
    """
    s = (css or "").strip()
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        try:
            if len(h) == 6:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
            if len(h) == 8:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16))
        except ValueError:
            return (255, 255, 255, 255)
        return (255, 255, 255, 255)
    if s.startswith("rgba(") or s.startswith("rgb("):
        try:
            body = s[s.index("(") + 1:s.rindex(")")]
            parts = [p.strip() for p in body.split(",")]
            r = int(round(float(parts[0])))
            g = int(round(float(parts[1])))
            b = int(round(float(parts[2])))
            a = 255 if len(parts) < 4 else int(round(float(parts[3]) * 255))
            return (max(0, min(255, r)), max(0, min(255, g)),
                    max(0, min(255, b)), max(0, min(255, a)))
        except (ValueError, IndexError):
            return (255, 255, 255, 255)
    return (255, 255, 255, 255)



def controls_qss(t: Theme, radius: Optional[int] = None) -> str:
    """子控件样式表。

    卡片本身的背景由 BaseWidget 用 QPainter 绘制（便于做渐变、高光与磁吸高亮），
    这里只负责按钮 / 输入框 / 列表 / 页签 / 滚动条等子控件，保证换肤时整体一致。
    """
    r = max(6, (t.radius if radius is None else radius) - 7)
    return f"""
    QWidget {{ color: {t.text}; }}
    QLabel {{ background: transparent; }}
    QPushButton {{
        background: {t.surface};
        border: 1px solid {t.border};
        border-radius: {r}px;
        padding: 5px 10px;
        color: {t.text};
    }}
    QPushButton:hover {{ background: {t.surface_hover}; }}
    QPushButton:pressed {{ background: {t.accent_soft}; }}
    QPushButton:disabled {{ color: {t.text_dim}; }}
    QLineEdit {{
        background: {t.field};
        border: 1px solid {t.border};
        border-radius: {r}px;
        padding: 6px 9px;
        color: {t.text};
        selection-background-color: {t.accent};
        selection-color: #ffffff;
    }}
    QLineEdit:focus {{ border: 1px solid {t.accent}; }}
    QListWidget {{
        background: transparent;
        border: none;
        color: {t.text};
        outline: none;
    }}
    QListWidget::item {{ padding: 3px 4px; border-radius: 6px; }}
    QListWidget::item:hover {{ background: {t.surface_hover}; }}
    QListWidget::item:selected {{ background: {t.accent_soft}; color: {t.text}; }}
    QTabWidget::pane {{
        border: none;
        background: {t.surface};
        border-radius: {r + 2}px;
    }}
    QTabBar::tab {{
        background: transparent;
        color: {t.text_dim};
        padding: 5px 12px;
        font-size: 12px;
    }}
    QTabBar::tab:selected {{
        color: {t.text};
        border-bottom: 2px solid {t.accent};
    }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
    QScrollBar::handle:vertical {{
        background: {t.scroll}; border-radius: 4px; min-height: 24px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
    QScrollBar::handle:horizontal {{
        background: {t.scroll}; border-radius: 4px; min-width: 24px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    """
