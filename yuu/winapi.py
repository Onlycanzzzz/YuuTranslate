"""Windows 原生接口的最小封装：DPI、鼠标位置、窗口样式、热键轮询。"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

# ---------------------------------------------------------------- 全局热键轮询

VK_MODIFIERS = {
    "ctrl": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
}

VK_KEYS = {
    "esc": 0x1B,
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
}
VK_KEYS.update({chr(c): c for c in range(0x30, 0x5B)})  # 0-9 A-Z


def parse_hotkey(spec: str) -> tuple[list[int], int]:
    """'ctrl+alt+q' -> ([0x11, 0x12], 0x51)"""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"空热键: {spec!r}")
    mods, key = [], None
    for p in parts:
        if p in VK_MODIFIERS:
            mods.append(VK_MODIFIERS[p])
        elif p in VK_KEYS:
            key = VK_KEYS[p]
        elif len(p) == 1:
            key = ord(p.upper())
        else:
            raise ValueError(f"无法识别的按键: {p!r} (在 {spec!r} 中)")
    if key is None:
        raise ValueError(f"热键缺少主键: {spec!r}")
    return mods, key


def _pressed(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


class HotkeyWatcher:
    """轮询式热键监听（不用 RegisterHotKey，避免抢占/需要消息循环）。"""

    def __init__(self, mapping: dict[str, str]):
        self._specs = {}
        for name, spec in mapping.items():
            try:
                self._specs[name] = parse_hotkey(spec)
            except ValueError:
                pass
        self._was_down: set[str] = set()

    def poll(self) -> list[str]:
        """返回本次新触发（按下沿）的热键名。"""
        triggered = []
        for name, (mods, key) in self._specs.items():
            down = all(_pressed(m) for m in mods) and _pressed(key)
            if down and name not in self._was_down:
                triggered.append(name)
            if down:
                self._was_down.add(name)
            else:
                self._was_down.discard(name)
        return triggered


# ---------------------------------------------------------------- 鼠标 / 屏幕

_FAKE_CURSOR = os.environ.get("YUU_TEST_CURSOR", "")


def cursor_pos() -> tuple[int, int]:
    # 调试/自动化用：YUU_TEST_CURSOR="x,y" 可以让程序以为鼠标在那里
    if _FAKE_CURSOR:
        try:
            x, y = _FAKE_CURSOR.split(",")
            return int(x), int(y)
        except ValueError:
            pass
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def virtual_screen() -> tuple[int, int, int, int]:
    """整个虚拟桌面（多显示器）的 (x, y, w, h)，物理像素。"""
    x = user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
    y = user32.GetSystemMetrics(77)
    w = user32.GetSystemMetrics(78)
    h = user32.GetSystemMetrics(79)
    return x, y, w, h


def ensure_dpi_aware() -> str:
    """必须在创建 Tk 之前调用，否则坐标和截图对不上。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE_V2
        return "per-monitor-v2"
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        return "system"
    except Exception:
        return "none"


# ---------------------------------------------------------------- 窗口样式

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000


def make_click_through(hwnd: int) -> None:
    """点击穿透 + 不激活 + 不显示在任务栏。"""
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def make_no_activate(hwnd: int) -> None:
    """不抢焦点、不显示在任务栏（但仍可接收鼠标）。"""
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style |= WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
