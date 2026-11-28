# -*- coding: utf-8 -*-
"""远程更新：检查 GitHub Releases、下载新版安装包、退出后原地替换并重启。

设计约束：
- 只用标准库（urllib / json / subprocess / tempfile），不新增第三方依赖；
- 网络与磁盘操作都支持取消回调与超时，UI 侧放进 QThread 执行，不阻塞主线程；
- 只接受 GitHub 域名下的 .exe 资产，避免伪造的 release 把用户引到任意地址；
- Windows 单文件 exe 运行期间被独占锁定，无法自我覆盖，因此生成一个 .cmd
  脚本，等主进程真正退出后再替换并拉起新版本。
"""

from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from .version import CURRENT_VERSION

# 更新来源。放在这里而不是 version.py，是因为发布流水线会整体覆盖 version.py
UPDATE_REPO = "Lightconer/desktop-assistant"
_RELEASES_LATEST = "https://api.github.com/repos/{repo}/releases/latest"
_RELEASES_LIST = "https://api.github.com/repos/{repo}/releases?per_page=10"

_FALLBACK_VERSION = "1.2.0"
_BAD_FILENAME_CHARS = '<>:"/\\|?*\x00'

# 下载与替换阶段用到的 Windows 进程创建标志
_CREATE_NO_WINDOW = 0x08000000
_DETACHED_PROCESS = 0x00000008

CancelFn = Callable[[], bool]
ProgressFn = Callable[[int, int], None]


class UpdateCancelled(Exception):
    """用户在下载过程中主动取消。"""


@dataclass(frozen=True)
class ReleaseInfo:
    """一个可用的发布版本。"""

    version: str          # 规范化版本号，如 1.2.0
    tag: str              # 原始标签，如 v1.2.0
    name: str             # Release 标题
    notes: str            # 更新说明（Markdown 原文）
    published_at: str     # 本地时间字符串
    asset_url: str        # 安装包下载地址
    asset_name: str       # 安装包文件名
    asset_size: int       # 安装包字节数，0 表示未知
    page_url: str         # 发布页地址，供手动下载


@dataclass(frozen=True)
class UpdateCheck:
    """检查结果。ok=False 表示检查本身失败（网络/解析），不是「无更新」。"""

    ok: bool
    current: str
    latest: Optional[ReleaseInfo] = None
    error: str = ""

    @property
    def has_update(self) -> bool:
        return bool(self.ok and self.latest and is_newer(self.latest.version, self.current))


# ---------------------------------------------------------------- 版本号处理
_VERSION_RE = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?")


def current_version() -> str:
    """返回当前程序版本，读取失败时给出兜底值。"""
    return str(CURRENT_VERSION or _FALLBACK_VERSION)


def parse_version(text: Any) -> Tuple[int, int, int]:
    """把 v1.2.3 / 1.2 / 1.2.3-beta.1 / 1.2.3+build 解析成 (1, 2, 3)。

    - 容忍前缀 v/V 与前后空白；
    - 缺失的段按 0 补齐；
    - 预发布与构建后缀不参与比较（1.2.3-beta 视作 1.2.3）；
    - 无法解析时返回 (0, 0, 0)，不会抛异常。
    """
    if text is None:
        return (0, 0, 0)
    s = str(text).strip()
    if s[:1] in ("v", "V"):
        s = s[1:]
    m = _VERSION_RE.search(s)
    if not m:
        return (0, 0, 0)
    return tuple(int(g) if g else 0 for g in m.groups())  # type: ignore[return-value]


def is_newer(latest: Any, current: Any) -> bool:
    """latest 是否比 current 新。两参数都可以是版本字符串或三元组。"""
    lhs = latest if isinstance(latest, tuple) else parse_version(latest)
    rhs = current if isinstance(current, tuple) else parse_version(current)
    return tuple(lhs) > tuple(rhs)  # type: ignore[arg-type]


# ---------------------------------------------------------------- 检查更新
def _is_allowed_url(url: str) -> bool:
    """只信任 https 且落在 GitHub 域名下的下载地址。"""
    try:
        u = urllib.parse.urlparse(str(url or ""))
    except ValueError:
        return False
    if u.scheme != "https":
        return False
    host = (u.hostname or "").lower()
    return host == "github.com" or host.endswith(".githubusercontent.com")


def _pick_asset(assets: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """从资产列表里挑出安装包：优先名字含 desktopassistant 的 .exe。"""
    exes = [a for a in (assets or [])
            if isinstance(a, dict)
            and str(a.get("name", "")).lower().endswith(".exe")]
    if not exes:
        return None
    for a in exes:
        if "desktopassistant" in str(a.get("name", "")).lower():
            return a
    return exes[0]


def _fmt_time(raw: Any) -> str:
    """把 ISO8601 UTC 转成本地时间字符串，失败时原样返回。"""
    s = str(raw or "")
    if not s:
        return ""
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except (ValueError, OSError):
        return s


def _to_release(data: Dict[str, Any]) -> Optional[ReleaseInfo]:
    """把 GitHub 的 release JSON 转成 ReleaseInfo；没有可用 exe 时返回 None。"""
    if not isinstance(data, dict):
        return None
    asset = _pick_asset(data.get("assets") or [])
    if not asset:
        return None
    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    url = str(asset.get("browser_download_url") or "")
    if not url or not _is_allowed_url(url):
        return None
    try:
        size = int(asset.get("size") or 0)
    except (TypeError, ValueError):
        size = 0
    return ReleaseInfo(
        version="%d.%d.%d" % parse_version(tag),
        tag=tag,
        name=str(data.get("name") or tag),
        notes=str(data.get("body") or ""),
        published_at=_fmt_time(data.get("published_at")),
        asset_url=url,
        asset_name=str(asset.get("name") or "DesktopAssistant.exe"),
        asset_size=size,
        page_url=str(data.get("html_url") or f"https://github.com/{UPDATE_REPO}/releases"),
    )


def _fetch_json(url: str, timeout: float) -> Any:
    req = urllib.request.Request(url, headers={
        "User-Agent": f"DesktopAssistant/{current_version()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8", "replace"))


def check_for_update(current: Optional[str] = None,
                     repo: str = UPDATE_REPO,
                     timeout: float = 8.0,
                     allow_prerelease: bool = False) -> UpdateCheck:
    """查询最新 Release。

    返回 UpdateCheck，不抛异常：网络、限流、解析问题都体现在 error 字段里，
    调用方可据此给出可读提示。
    """
    cur = current or current_version()
    if allow_prerelease:
        url = _RELEASES_LIST.format(repo=repo)
    else:
        url = _RELEASES_LATEST.format(repo=repo)
    try:
        data = _fetch_json(url, timeout)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return UpdateCheck(ok=True, current=cur, error="暂时还没有发布版本")
        if e.code in (403, 429):
            return UpdateCheck(ok=False, current=cur,
                               error="GitHub 接口访问受限（可能触发频率限制），请稍后再试")
        return UpdateCheck(ok=False, current=cur, error=f"GitHub 返回 HTTP {e.code}")
    except urllib.error.URLError as e:
        return UpdateCheck(ok=False, current=cur,
                           error=f"网络不可用：{getattr(e, 'reason', e)}")
    except (TimeoutError, OSError) as e:
        return UpdateCheck(ok=False, current=cur, error=f"网络请求失败：{e}")
    except ValueError:
        return UpdateCheck(ok=False, current=cur, error="更新信息解析失败")

    entries: List[Dict[str, Any]] = []
    if isinstance(data, list):
        # 预发布通道：跳过草稿与没有 exe 的条目
        for item in data:
            if isinstance(item, dict) and not item.get("draft"):
                entries.append(item)
    elif isinstance(data, dict):
        entries.append(data)

    release: Optional[ReleaseInfo] = None
    for item in entries:
        picked = _to_release(item)
        if picked is None:
            continue
        if release is None or is_newer(picked.version, release.version):
            release = picked
    if release is None:
        return UpdateCheck(ok=True, current=cur,
                           error="最新发布里没有可用的安装包（.exe）")
    return UpdateCheck(ok=True, current=cur, latest=release)


# ---------------------------------------------------------------- 下载安装包
def default_download_dir() -> str:
    return os.path.join(tempfile.gettempdir(), "desktop_assistant_update")


def _safe_filename(name: Any, fallback: str = "DesktopAssistant.exe") -> str:
    """去掉路径分隔符与非法字符，防止写到目录之外。"""
    base = os.path.basename(str(name or "")).strip()
    base = "".join(ch for ch in base if ch not in _BAD_FILENAME_CHARS).strip(" .")
    if not base:
        base = fallback
    if not base.lower().endswith(".exe"):
        base += ".exe"
    return base


def format_size(n: Any) -> str:
    try:
        value = int(n)
    except (TypeError, ValueError):
        return "未知大小"
    if value <= 0:
        return "未知大小"
    if value < 1024:
        return f"{value} B"
    size = float(value)
    for unit in ("KB", "MB", "GB"):
        size /= 1024.0
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
    return f"{size:.1f} GB"


def download_update(release: ReleaseInfo,
                    dest_dir: Optional[str] = None,
                    on_progress: Optional[ProgressFn] = None,
                    cancel: Optional[CancelFn] = None,
                    timeout: float = 30.0,
                    chunk: int = 64 * 1024) -> str:
    """流式下载安装包，返回本地路径。

    先写 .part 再原子改名，中途取消或断网不会留下半截文件被误当完整包。
    大小与 release 声明不一致时判定失败并删除。
    """
    if release is None or not release.asset_url:
        raise ValueError("更新包地址为空")
    if not _is_allowed_url(release.asset_url):
        raise ValueError(f"更新包地址不受信任：{release.asset_url}")

    dest_dir = dest_dir or default_download_dir()
    os.makedirs(dest_dir, exist_ok=True)
    final = os.path.join(dest_dir, _safe_filename(release.asset_name))
    part = final + ".part"
    for p in (part,):
        try:
            os.remove(p)
        except OSError:
            pass

    req = urllib.request.Request(release.asset_url, headers={
        "User-Agent": f"DesktopAssistant/{current_version()}",
        "Accept": "application/octet-stream",
    })
    got = 0
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            total = int(resp.headers.get("Content-Length") or release.asset_size or 0)
            if on_progress:
                on_progress(0, total)
            with open(part, "wb") as f:
                while True:
                    if cancel and cancel():
                        raise UpdateCancelled("已取消下载")
                    block = resp.read(chunk)
                    if not block:
                        break
                    f.write(block)
                    got += len(block)
                    if on_progress:
                        on_progress(got, total)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise

    if release.asset_size and got != release.asset_size:
        try:
            os.remove(part)
        except OSError:
            pass
        raise IOError(f"下载不完整：期望 {release.asset_size} 字节，实际 {got} 字节")
    if got <= 0:
        try:
            os.remove(part)
        except OSError:
            pass
        raise IOError("下载内容为空")
    os.replace(part, final)
    return final


# ---------------------------------------------------------------- 应用更新
def is_frozen() -> bool:
    """当前是否是打包后的 exe。"""
    return bool(getattr(sys, "frozen", False))


def install_target() -> str:
    """被替换的目标 exe 路径；源码运行时返回空串。"""
    if is_frozen():
        return os.path.abspath(sys.executable)
    return ""


def can_self_update() -> bool:
    """只有 Windows 下的打包版才支持退出后自我替换。"""
    return sys.platform == "win32" and is_frozen() and bool(install_target())


def build_update_script(new_exe: str, target_exe: str, retries: int = 60) -> str:
    """生成更新脚本内容（不落盘、不执行，便于单元测试）。

    脚本逻辑：反复尝试 move 覆盖目标 exe（运行中的 exe 会被占用，需等它退出），
    成功后拉起新版本；超过重试次数则记录日志并拉起旧版本，保证程序仍可用。
    """
    new_exe = os.path.abspath(new_exe)
    target_exe = os.path.abspath(target_exe)
    for p in (new_exe, target_exe):
        if '"' in p:
            raise ValueError("路径包含引号，无法生成更新脚本")
    tries = max(1, int(retries))
    lines = [
        "@echo off",
        "setlocal",
        f'set "TARGET={target_exe}"',
        f'set "NEW={new_exe}"',
        "set TRIES=0",
        ":retry",
        'move /y "%NEW%" "%TARGET%" >nul 2>nul',
        "if not errorlevel 1 goto ok",
        "set /a TRIES+=1",
        f"if %TRIES% GEQ {tries} goto fail",
        # 用 ping 代替 timeout，避免无控制台环境下 timeout 不可用
        "ping -n 2 127.0.0.1 >nul",
        "goto retry",
        ":ok",
        'start "" "%TARGET%"',
        "goto end",
        ":fail",
        '> "%TEMP%\\desktop_assistant_update_error.log" echo failed to replace %TARGET%',
        'start "" "%TARGET%"',
        ":end",
        # 自删：先以无效跳转立即结束脚本，再删除自身，避免 cmd 继续读已被删除的行而报错
        '(goto) 2>nul & del "%~f0" >nul 2>nul',
    ]
    return "\r\n".join(lines) + "\r\n"


def _write_script(path: str, text: str) -> None:
    """cmd 按系统 ANSI 代码页解析脚本，中文路径优先用 GBK 写入。"""
    last_error: Optional[Exception] = None
    for enc in ("gbk", "utf-8"):
        try:
            with open(path, "w", encoding=enc, newline="\r\n") as f:
                f.write(text)
            return
        except UnicodeEncodeError as e:
            last_error = e
    raise UnicodeError(f"无法写出更新脚本：{last_error}")


def prepare_update(new_exe: str,
                   target_exe: Optional[str] = None,
                   work_dir: Optional[str] = None,
                   retries: int = 60) -> str:
    """生成更新脚本并返回其路径。调用方随后启动脚本并退出程序。"""
    if not os.path.isfile(new_exe):
        raise FileNotFoundError(f"更新包不存在：{new_exe}")
    target = target_exe or install_target()
    if not target:
        raise RuntimeError("当前不是打包版本，无法自动替换")
    if not os.path.isfile(target):
        raise FileNotFoundError(f"目标程序不存在：{target}")
    text = build_update_script(new_exe, target, retries=retries)
    work_dir = work_dir or tempfile.gettempdir()
    os.makedirs(work_dir, exist_ok=True)
    script = os.path.join(work_dir, "desktop_assistant_update.cmd")
    _write_script(script, text)
    return script


def launch_update_script(script_path: str) -> bool:
    """以分离进程启动更新脚本，使其在主程序退出后继续运行。"""
    if sys.platform != "win32":
        return False
    if not os.path.isfile(script_path):
        return False
    cmd = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                       "System32", "cmd.exe")
    if not os.path.isfile(cmd):
        cmd = "cmd.exe"
    try:
        subprocess.Popen(
            [cmd, "/c", script_path],
            creationflags=_CREATE_NO_WINDOW | _DETACHED_PROCESS,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
        return True
    except OSError:
        return False
