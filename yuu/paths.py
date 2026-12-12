"""路径解析：源码运行和 PyInstaller 打包后都要对。

关键区别：
- 打包后 `__file__` 在临时解包目录里（_MEIPASS），写完就丢；
  所以「配置/词典/缓存」必须放在 exe 旁边，而不是跟着 __file__ 走。
- 只读资源（图标）反过来，要跟着 _MEIPASS 走。
"""

from __future__ import annotations

import sys
from pathlib import Path


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    """可写数据的根目录：源码时是仓库根，打包后是 exe 所在目录。"""
    if frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource(*parts: str) -> Path:
    """只读资源（图标等）。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base).joinpath(*parts)
    return Path(__file__).resolve().parent.parent.joinpath(*parts)


ROOT = app_root()
DATA_DIR = ROOT / "data"
