# -*- coding: utf-8 -*-
"""共享待办数据存储：侧边面板与事项清单订阅同一份数据，避免互相覆盖。"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from typing import Callable, List

DEFAULT_TODO_NAME = "todo.json"


def default_todo_path() -> str:
    base = os.path.join(os.path.expanduser("~"), ".desktop_assistant")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, DEFAULT_TODO_NAME)


class TodoStore:
    """按路径共享的待办数据仓库。

    同一路径返回同一实例；写入后广播给所有订阅者，使多个视图保持同步。
    使用纯 Python 回调而非 Qt 信号，保持逻辑层可独立测试。
    """

    _instances: dict = {}
    _registry_lock = threading.Lock()

    def __init__(self, path: str):
        self.path = path
        self.items: List[dict] = []
        self._subscribers: List[Callable[[], None]] = []
        self._lock = threading.RLock()
        self._mtime = 0.0
        self.reload()

    @classmethod
    def for_path(cls, path: str = "") -> "TodoStore":
        path = path or default_todo_path()
        key = os.path.normcase(os.path.abspath(path))
        with cls._registry_lock:
            store = cls._instances.get(key)
            if store is None:
                store = cls(path)
                cls._instances[key] = store
            return store

    def subscribe(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    def _notify(self) -> None:
        with self._lock:
            callbacks = list(self._subscribers)
        for cb in callbacks:
            try:
                cb()
            except Exception:
                pass

    def reload(self) -> None:
        """从磁盘重新读取；文件未变时不触发通知。"""
        with self._lock:
            try:
                mtime = os.path.getmtime(self.path)
            except OSError:
                self.items = []
                self._mtime = 0.0
                return
            if mtime == self._mtime and self.items:
                return
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    self.items = [
                        {"text": str(d.get("text", "")), "done": bool(d.get("done", False))}
                        for d in data if isinstance(d, dict) and d.get("text")
                    ]
                else:
                    self.items = []
            except (OSError, ValueError):
                self.items = []
            self._mtime = mtime

    def snapshot(self) -> List[dict]:
        with self._lock:
            return [dict(it) for it in self.items]

    def _write_unlocked(self) -> None:
        parent = os.path.dirname(self.path) or "."
        os.makedirs(parent, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.items, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            self._mtime = os.path.getmtime(self.path)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise

    def add(self, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        with self._lock:
            self.items.append({"text": text, "done": False})
            self._write_unlocked()
        self._notify()

    def set_done(self, index: int, done: bool) -> None:
        with self._lock:
            if not (0 <= index < len(self.items)):
                return
            self.items[index]["done"] = bool(done)
            self._write_unlocked()
        self._notify()

    def remove(self, index: int) -> None:
        with self._lock:
            if not (0 <= index < len(self.items)):
                return
            del self.items[index]
            self._write_unlocked()
        self._notify()
