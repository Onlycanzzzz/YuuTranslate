"""悬停时弹出的释义卡片。"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont

from .lookup import Entry
from .winapi import make_click_through, virtual_screen

CARD_BG = "#1b1d22"
CARD_BORDER = "#3b4250"
TEXT = "#eef1f5"
MUTED = "#9aa3b2"
ACCENT = "#7dd3fc"
WARN = "#fbbf24"

PAD = 14
WRAP = 340


def _round_rect(canvas: tk.Canvas, x1, y1, x2, y2, r, **kw):
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kw)


class Bubble:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg="black")

        self.canvas = tk.Canvas(
            self.win, bg="black", highlightthickness=0, bd=0
        )
        self.canvas.pack(fill="both", expand=True)

        self.f_word = tkfont.Font(family="Segoe UI", size=16, weight="bold")
        self.f_phon = tkfont.Font(family="Segoe UI", size=10)
        self.f_body = tkfont.Font(family="Microsoft YaHei UI", size=11)
        self.f_small = tkfont.Font(family="Microsoft YaHei UI", size=8)

        self.visible = False
        self._current = ""
        self._hwnd_styled = False

    # ------------------------------------------------------------------
    def _style_window(self) -> None:
        if self._hwnd_styled:
            return
        self.win.update_idletasks()
        hwnd = self.win.winfo_id()
        try:
            import ctypes

            # winfo_id 拿到的是 Tk 的包装窗口，取真正的顶层窗口
            root = ctypes.windll.user32.GetAncestor(hwnd, 2)  # GA_ROOT
            make_click_through(root or hwnd)
        except Exception:
            make_click_through(hwnd)
        self._hwnd_styled = True

    def hide(self) -> None:
        if self.visible:
            self.win.withdraw()
            self.visible = False

    def rect(self) -> tuple[int, int, int, int] | None:
        """当前气泡在屏幕上的位置（不可见时返回 None），用于把它从 OCR 里挖掉。"""
        if not self.visible:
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

    def show(self, entry: Entry, anchor: tuple[int, int], above: bool = False) -> None:
        self._current = entry.word
        self._render(entry)
        self._place(anchor, above)
        if not self.visible:
            self.win.deiconify()
            self.win.lift()
            self.visible = True
        self._style_window()

    # ------------------------------------------------------------------
    def _render(self, entry: Entry) -> None:
        c = self.canvas
        c.delete("all")

        y = PAD
        word_id = c.create_text(
            PAD, y, text=entry.word, anchor="nw", fill=TEXT, font=self.f_word
        )
        bbox = c.bbox(word_id)
        y = bbox[3]

        if entry.phonetic:
            y += 1
            c.create_text(
                PAD, y, text=f"/{entry.phonetic}/", anchor="nw",
                fill=MUTED, font=self.f_phon,
            )
            y = c.bbox("all")[3]

        y += 7
        c.create_line(PAD, y, WRAP + PAD, y, fill=CARD_BORDER)
        y += 9

        lines = entry.lines or ([entry.note] if entry.note else ["（没有查到释义）"])
        color = TEXT if entry.lines else WARN
        for line in lines:
            item = c.create_text(
                PAD, y, text=line, anchor="nw", fill=color,
                font=self.f_body, width=WRAP, justify="left",
            )
            y = c.bbox(item)[3] + 4

        if entry.note and entry.lines:
            y += 2
            item = c.create_text(
                PAD, y, text=entry.note, anchor="nw", fill=MUTED,
                font=self.f_small, width=WRAP,
            )
            y = c.bbox(item)[3] + 2

        if entry.source:
            src = {"ecdict": "本地词典", "google": "在线翻译",
                   "mymemory": "在线翻译", "api": "AI 释义"}.get(
                entry.source, entry.source
            )
            y += 2
            c.create_text(
                PAD, y, text=src, anchor="nw", fill=MUTED, font=self.f_small
            )
            y = c.bbox("all")[3]

        width = WRAP + PAD * 2
        height = y + PAD - 2
        c.configure(width=width, height=height)

        card = _round_rect(
            c, 1, 1, width - 1, height - 1, 12,
            fill=CARD_BG, outline=CARD_BORDER, width=1,
        )
        c.tag_lower(card)
        # 左侧强调条
        c.create_line(1 + 0.5, 14, 1 + 0.5, height - 14, fill=ACCENT, width=3)

    def _place(self, anchor: tuple[int, int], above: bool = False) -> None:
        self.win.update_idletasks()
        w = self.win.winfo_reqwidth()
        h = self.win.winfo_reqheight()
        ax, ay = anchor
        vx, vy, vw, vh = virtual_screen()

        if above:
            # 贴在锚点正上方、水平居中（取词条场景：别盖住条本身）
            x = ax - w // 2
            y = ay - h - 12
        else:
            x = ax + 20
            y = ay + 22
            if x + w > vx + vw - 8:
                x = ax - w - 16
            if y + h > vy + vh - 8:
                y = ay - h - 16
        x = max(vx + 4, min(x, vx + vw - w - 4))
        y = max(vy + 4, min(y, vy + vh - h - 4))
        self.win.geometry(f"{w}x{h}+{int(x)}+{int(y)}")
