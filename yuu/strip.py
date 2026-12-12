"""取词条：把当前字幕那一行用自己的窗口重新渲染出来，在上面悬停取词。

为什么需要它：B 站这类播放器，鼠标一进画面就弹控制条/进度条，
正好盖住底部字幕 —— 想取词就得把鼠标挪到字幕上，一挪就盖住，死循环。

取词条把当前台词搬到一个独立置顶窗口里，鼠标在**自己的窗口**上悬停，
播放器收不到鼠标就不会弹控制条。它默认贴在 OCR 区域正上方，不遮挡原字幕。
"""

from __future__ import annotations

import time
import tkinter as tk
import tkinter.font as tkfont

from .winapi import make_no_activate, virtual_screen

CARD_BG = "#15171c"
TEXT = "#f2f4f8"
MUTED = "#8d97a8"
ACCENT = "#7dd3fc"
PLACEHOLDER = "（等字幕…）"

HEIGHT_ONE = 56
HEIGHT_TWO = 104
MAX_WIDTH = 1180
MIN_WIDTH = 340


class MirrorStrip:
    def __init__(self, root: tk.Tk, on_moved=None):
        self.root = root
        self.on_moved = on_moved
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.95)
        self.win.configure(bg=CARD_BG)

        self.canvas = tk.Canvas(
            self.win, bg=CARD_BG, highlightthickness=0, bd=0, cursor="fleur"
        )
        self.canvas.pack(fill="both", expand=True)

        self.fonts = [
            tkfont.Font(family="Segoe UI", size=17, weight="bold"),
            tkfont.Font(family="Segoe UI", size=15, weight="bold"),
            tkfont.Font(family="Segoe UI", size=13, weight="bold"),
        ]
        self.font = self.fonts[0]

        self._lines: list[list[str]] = []     # 每行一个单词列表，最多两行
        self._items: dict[int, str] = {}      # canvas item -> 单词
        self._hover: tuple[str, float] | None = None
        self._visible = False
        self._placed = False
        self._styled = False
        self._region: tuple[int, int, int, int] | None = None
        self._width = MIN_WIDTH
        self._height = HEIGHT_ONE
        self._manual = False                  # 用户拖过之后就不再自动贴区域
        self._pos: tuple[int, int] | None = None

        self.canvas.bind("<Motion>", self._motion)
        self.canvas.bind("<Leave>", self._leave)
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        self.canvas.bind("<Double-Button-1>", self._reset_position)

    # ------------------------------------------------------------------ 显示
    @property
    def visible(self) -> bool:
        return self._visible

    def show(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self._visible = True
        self._style()

    def hide(self) -> None:
        self.win.withdraw()
        self._visible = False
        self._hover = None

    def toggle(self) -> bool:
        self.hide() if self._visible else self.show()
        return self._visible

    def _style(self) -> None:
        if self._styled:
            return
        self.win.update_idletasks()
        try:
            import ctypes

            hwnd = self.win.winfo_id()
            hwnd = ctypes.windll.user32.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT
            make_no_activate(hwnd)   # 不抢焦点，但仍能收到鼠标移动
        except Exception:
            pass
        self._styled = True

    # ------------------------------------------------------------------ 位置
    def place_near(self, region: tuple[int, int, int, int] | None, force: bool = False) -> None:
        """默认贴在 OCR 区域上方（不遮挡原字幕）。用户拖过之后就不再自动挪。"""
        if region is None:
            return
        self._region = region
        if self._manual:
            return
        if self._placed and not force:
            return
        rx, ry, rw, rh = region
        vx, vy, vw, vh = virtual_screen()
        x = rx + (rw - self._width) // 2
        y = ry - self._height - 10
        if y < vy + 8:                      # 区域太靠上就放下面
            y = ry + rh + 10
        x = max(vx + 8, min(x, vx + vw - self._width - 8))
        y = max(vy + 8, min(y, vy + vh - self._height - 8))
        self._pos = (int(x), int(y))
        self.win.geometry(f"{self._width}x{self._height}+{self._pos[0]}+{self._pos[1]}")
        self._placed = True

    def set_pos(self, x: int, y: int) -> None:
        """恢复用户上次拖到的位置。"""
        self._manual = True
        self._pos = (int(x), int(y))
        self._placed = True
        self._apply_geometry()

    def _reset_position(self, _event=None) -> None:
        """双击取词条：回到自动位置（字幕正上方居中）。"""
        self._drag = None
        self._manual = False
        self._placed = False
        if self.win.winfo_ismapped():
            self.place_near(self._region, force=True)
        if self.on_moved:
            self.on_moved()

    def _apply_geometry(self) -> None:
        if not self._pos:
            return
        self.win.geometry(f"{self._width}x{self._height}+{self._pos[0]}+{self._pos[1]}")

    def pos(self) -> tuple[int, int] | None:
        if self._pos:
            return self._pos
        try:
            return self.win.winfo_x(), self.win.winfo_y()
        except tk.TclError:
            return None

    def rect(self) -> tuple[int, int, int, int] | None:
        if not self._visible:
            return None
        try:
            return (
                self.win.winfo_rootx(),
                self.win.winfo_rooty(),
                self.win.winfo_width(),
                self.win.winfo_height(),
            )
        except tk.TclError:
            return None

    # ------------------------------------------------------------------ 内容
    def set_line(self, lines: list[list[str]]) -> bool:
        """换一条字幕（1~2 行）时重排。返回是否真的有变化。"""
        if lines == self._lines:
            return False
        self._lines = [list(line) for line in lines]
        self._render()
        return True

    def _pick_font(self, lines: list[list[str]]) -> tkfont.Font:
        for font in self.fonts:
            widest = 0.0
            for words in lines:
                total = sum(font.measure(w) for w in words)
                total += font.measure(" ") * 1.4 * max(0, len(words) - 1)
                widest = max(widest, total)
            if widest <= MAX_WIDTH - 40:
                return font
        return self.fonts[-1]

    def _render(self) -> None:
        c = self.canvas
        c.delete("all")
        self._items.clear()

        lines = self._lines
        if not lines or not any(lines):
            lines = [[PLACEHOLDER]]
            color, font = MUTED, self.fonts[2]
        else:
            lines = [line for line in lines if line][:2]
            color, font = TEXT, self._pick_font(lines)

        gap = font.measure(" ") * 1.4
        self._height = HEIGHT_ONE if len(lines) == 1 else HEIGHT_TWO

        # 每行宽度
        totals = []
        for words in lines:
            widths = [font.measure(w) for w in words]
            totals.append(sum(widths) + gap * max(0, len(words) - 1))
        self._width = max(MIN_WIDTH, min(MAX_WIDTH, int(max(totals)) + 64))

        if len(lines) == 1:
            ys = [self._height / 2]
        else:
            ys = [self._height * 0.32, self._height * 0.70]

        for words, total, y in zip(lines, totals, ys):
            x = (self._width - total) / 2
            widths = [font.measure(w) for w in words]
            for word, w in zip(words, widths):
                item = c.create_text(x, y, text=word, anchor="w", fill=color, font=font)
                if self._lines:
                    self._items[item] = word
                x += w + gap

        self.font = font
        self.canvas.configure(width=self._width, height=self._height)

        # 左侧拖动提示（⋮⋮），让人一眼知道这条能拖
        mid = self._height / 2
        for dy in (-4, 4):
            for dx in (7, 11):
                c.create_oval(dx - 1.2, mid + dy - 1.2, dx + 1.2, mid + dy + 1.2,
                              fill=MUTED, outline="")

        if self._manual and self._pos:
            self._apply_geometry()          # 拖过之后就守住用户的位置
        elif self._placed:
            self.place_near(self._region, force=True)
        else:
            try:
                self.win.geometry(f"{self._width}x{self._height}")
            except tk.TclError:
                pass
        self.win.update_idletasks()
        self._resync_hover()

    # ------------------------------------------------------------------ 悬停
    def _hit_at(self, x: float, y: float) -> str | None:
        for item, word in self._items.items():
            box = self.canvas.bbox(item)
            if box and box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                return word
        return None

    def _motion(self, event) -> None:
        if not self._items:
            return
        hit = self._hit_at(event.x, event.y)
        if hit is None:
            self._hover = None
            return
        if self._hover is None or self._hover[0] != hit:
            self._hover = (hit, time.monotonic())

    def _leave(self, _event) -> None:
        self._hover = None

    def _resync_hover(self) -> None:
        """字幕换行后重新判断鼠标下的词；同一个词就保留原来的计时。"""
        if not self._visible or not self._items:
            return
        from .winapi import cursor_pos

        cx, cy = cursor_pos()
        try:
            x = cx - self.win.winfo_rootx()
            y = cy - self.win.winfo_rooty()
        except tk.TclError:
            return
        if not (0 <= x <= self._width and 0 <= y <= self._height):
            return
        hit = self._hit_at(x, y)
        if hit is None:
            self._hover = None
        elif self._hover is None or self._hover[0] != hit:
            self._hover = (hit, time.monotonic())

    def hover(self) -> tuple[str, float] | None:
        if getattr(self, "_drag", None):
            return None                     # 拖位置的时候别弹气泡
        return self._hover

    # ------------------------------------------------------------------ 拖动
    def _drag_start(self, event) -> None:
        self._drag = (event.x_root, event.y_root, self.win.winfo_x(), self.win.winfo_y())
        self._hover = None

    def _drag_move(self, event) -> None:
        if not getattr(self, "_drag", None):
            return
        sx, sy, wx, wy = self._drag
        self._manual = True
        self._pos = (wx + event.x_root - sx, wy + event.y_root - sy)
        self._apply_geometry()

    def _drag_end(self, _event) -> None:
        if not getattr(self, "_drag", None):
            return
        self._drag = None
        if self.on_moved:
            self.on_moved()
