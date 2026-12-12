"""框选屏幕区域（类似截图工具）。"""

from __future__ import annotations

import tkinter as tk

from .winapi import virtual_screen


class RegionPicker:
    """全屏暗化遮罩，拖拽出矩形，回车/松开确认，ESC 取消。"""

    DIM_BG = "#0a0a0a"

    def __init__(self, root: tk.Tk, on_done, on_cancel=None):
        self.root = root
        self.on_done = on_done
        self.on_cancel = on_cancel

        vx, vy, vw, vh = virtual_screen()
        self.origin = (vx, vy)

        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.geometry(f"{vw}x{vh}+{vx}+{vy}")
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.30)
        self.win.configure(bg=self.DIM_BG, cursor="crosshair")

        self.canvas = tk.Canvas(
            self.win, highlightthickness=0, bg=self.DIM_BG, cursor="crosshair"
        )
        self.canvas.pack(fill="both", expand=True)

        self.start: tuple[int, int] | None = None
        self.rect_id = self.canvas.create_rectangle(
            0, 0, 0, 0, outline="#38bdf8", width=2, state="hidden"
        )
        self.fg_id = self.canvas.create_rectangle(
            0, 0, 0, 0, fill="#38bdf8", state="hidden"
        )
        self.label_id = self.canvas.create_text(
            0, 0, text="", fill="#e5f6ff", anchor="nw",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.hint_id = self.canvas.create_text(
            vw // 2, 42,
            text="按住鼠标左键框选字幕区域   ·   ESC 取消",
            fill="#e8f4ff", font=("Microsoft YaHei UI", 13, "bold"),
        )
        self._auto_close_fade()

        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.win.bind("<Escape>", lambda _e: self.cancel())
        self.win.bind("<Return>", lambda _e: self._confirm())
        self.win.bind("<Button-3>", lambda _e: self.cancel())

        self.win.focus_force()
        self.win.grab_set()

    def _auto_close_fade(self) -> None:
        # 让提示文字几秒后淡出，别太碍眼
        def step(alpha=0.30, n=0):
            if not self.win.winfo_exists():
                return
            if n > 40:
                try:
                    self.canvas.itemconfigure(self.hint_id, state="hidden")
                except tk.TclError:
                    pass
                return
            self.win.after(100, step, alpha, n + 1)

        self.win.after(3000, step)

    # ------------------------------------------------------------------
    def _coords(self, event) -> tuple[int, int]:
        return event.x_root - self.origin[0], event.y_root - self.origin[1]

    def _press(self, event) -> None:
        self.start = self._coords(event)
        x, y = self.start
        self.canvas.itemconfigure(self.rect_id, state="normal")
        self.canvas.itemconfigure(self.fg_id, state="hidden")
        self.canvas.coords(self.rect_id, x, y, x, y)

    def _drag(self, event) -> None:
        if not self.start:
            return
        sx, sy = self.start
        x, y = self._coords(event)
        self.canvas.coords(self.rect_id, sx, sy, x, y)
        self._update_label(sx, sy, x, y)

    def _update_label(self, sx: int, sy: int, x: int, y: int) -> None:
        w, h = abs(x - sx), abs(y - sy)
        lx, ly = min(sx, x), min(sy, y)
        self.canvas.coords(self.label_id, lx + 6, ly - 24)
        self.canvas.itemconfigure(self.label_id, text=f"{w} × {h}", state="normal")

    def _release(self, event) -> None:
        if not self.start:
            return
        sx, sy = self.start
        x, y = self._coords(event)
        if abs(x - sx) < 12 or abs(y - sy) < 12:
            self.start = None  # 误触，继续等
            self.canvas.itemconfigure(self.rect_id, state="hidden")
            self.canvas.itemconfigure(self.label_id, state="hidden")
            return
        self._confirm()

    def _confirm(self) -> None:
        if not self.start:
            return
        x1, y1, x2, y2 = self.canvas.coords(self.rect_id)
        left, top = self.origin[0] + min(x1, x2), self.origin[1] + min(y1, y2)
        w, h = abs(x2 - x1), abs(y2 - y1)
        self._close()
        self.on_done((int(left), int(top), int(w), int(h)))

    def cancel(self) -> None:
        self._close()
        if self.on_cancel:
            self.on_cancel()

    def _close(self) -> None:
        try:
            self.win.grab_release()
        except tk.TclError:
            pass
        try:
            self.win.destroy()
        except tk.TclError:
            pass
