"""顶部小控制条：状态、hover 词、框选/暂停/退出。"""

from __future__ import annotations

import tkinter as tk

from .winapi import virtual_screen

BG = "#14161a"
FG = "#e8ecf3"
MUTED = "#8d97a8"
GREEN = "#4ade80"
AMBER = "#fbbf24"


class ControlBar:
    WIDTH = 300
    HEIGHT = 34

    def __init__(self, root: tk.Tk, app):
        self.root = root
        self.app = app
        self._drag = None

        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=BG)

        self.status = tk.Label(
            self.win, text="准备中…", bg=BG, fg=FG, anchor="w",
            font=("Microsoft YaHei UI", 9),
        )
        self.status.pack(side="left", padx=(10, 6), pady=6)

        self.hover_lbl = tk.Label(
            self.win, text="", bg=BG, fg=AMBER, anchor="w",
            font=("Segoe UI", 9, "italic"),
        )
        self.hover_lbl.pack(side="left", padx=(0, 6), pady=6)

        close = tk.Label(
            self.win, text="✕", bg=BG, fg=MUTED,
            font=("Segoe UI", 10), padx=6,
        )
        close.pack(side="right", pady=6)
        close.bind("<Button-1>", lambda _e: self.app.quit())
        close.bind("<Enter>", lambda _e: close.configure(fg="#ff6b6b"))
        close.bind("<Leave>", lambda _e: close.configure(fg=MUTED))

        self.pause_btn = tk.Label(
            self.win, text="❚❚", bg=BG, fg=MUTED,
            font=("Segoe UI", 9), padx=5,
        )
        self.pause_btn.pack(side="right", pady=6)
        self.pause_btn.bind("<Button-1>", lambda _e: self.app.toggle_pause())
        self.pause_btn.bind("<Enter>", lambda _e: self.pause_btn.configure(fg=FG))
        self.pause_btn.bind("<Leave>", lambda _e: self.pause_btn.configure(fg=MUTED))

        strip_btn = tk.Label(
            self.win, text="条", bg=BG, fg=MUTED,
            font=("Microsoft YaHei UI", 9), padx=5,
        )
        strip_btn.pack(side="right", pady=6)
        strip_btn.bind("<Button-1>", lambda _e: self.app.toggle_strip())
        strip_btn.bind("<Enter>", lambda _e: strip_btn.configure(fg=FG))
        strip_btn.bind("<Leave>", lambda _e: strip_btn.configure(fg=MUTED))
        self.strip_btn = strip_btn

        pick_btn = tk.Label(
            self.win, text="框选", bg=BG, fg=MUTED,
            font=("Microsoft YaHei UI", 9), padx=5,
        )
        pick_btn.pack(side="right", pady=6)
        pick_btn.bind("<Button-1>", lambda _e: self.app.pick_region())
        pick_btn.bind("<Enter>", lambda _e: pick_btn.configure(fg=FG))
        pick_btn.bind("<Leave>", lambda _e: pick_btn.configure(fg=MUTED))

        self.dot = tk.Canvas(
            self.win, width=10, height=10, bg=BG, highlightthickness=0
        )
        self.dot.pack(side="left", padx=(10, 0), pady=6)
        dot_id = self.dot.create_oval(2, 2, 8, 8, fill=GREEN, outline="")

        for w in (self.win, self.status):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)

        self._place()
        self.set_running(True)

    def _place(self) -> None:
        pos = self.app.settings.get("bar_pos")
        if pos:
            x, y = int(pos[0]), int(pos[1])
        else:
            vx, vy, vw, _vh = virtual_screen()
            x, y = vx + vw - self.WIDTH - 24, vy + 18
        self.win.geometry(f"{self.WIDTH}x{self.HEIGHT}+{x}+{y}")

    def _drag_start(self, event) -> None:
        self._drag = (event.x_root, event.y_root, self.win.winfo_x(), self.win.winfo_y())

    def _drag_move(self, event) -> None:
        if not self._drag:
            return
        sx, sy, wx, wy = self._drag
        nx, ny = wx + (event.x_root - sx), wy + (event.y_root - sy)
        self.win.geometry(f"+{nx}+{ny}")

    # ------------------------------------------------------------------
    def set_running(self, running: bool) -> None:
        self.dot.itemconfigure(1, fill=GREEN if running else AMBER)
        self.pause_btn.configure(text="❚❚" if running else "▶")

    def set_status(self, text: str) -> None:
        self.status.configure(text=text)

    def set_hover(self, word: str | None) -> None:
        self.hover_lbl.configure(text=word or "")

    def set_lookup(self, entry) -> None:
        if entry and entry.lines:
            preview = entry.lines[0][:28]
            self.hover_lbl.configure(text=f"{entry.word} → {preview}")

    def withdraw(self) -> None:
        self.win.withdraw()

    def rect(self) -> tuple[int, int, int, int] | None:
        try:
            if not self.win.winfo_ismapped():
                return None
            return (
                self.win.winfo_rootx(),
                self.win.winfo_rooty(),
                self.win.winfo_width(),
                self.win.winfo_height(),
            )
        except tk.TclError:
            return None

    def deiconify(self) -> None:
        self.win.deiconify()
        self.win.lift()
