# -*- coding: utf-8 -*-
"""程序版本号。

发布流水线在打 tag 构建时会把这个文件覆盖成 tag 对应的版本，
保证 exe 里的版本号与 Release 完全一致；本地开发时保持开发版本号即可。

版本号格式：主版本.次版本.修订号，比较逻辑见 assistant.updater.parse_version。
"""

from __future__ import annotations

# 开发版本；CI 在 tag 构建时改写为 tag 版本
CURRENT_VERSION = "1.2.0"
