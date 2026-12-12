"""演示窗口：一块假字幕，方便在没有视频时测试取词。

    python tools/demo_window.py
"""

from __future__ import annotations

import random
import tkinter as tk

LINES = [
    "I don't think I understand what you mean by that.",
    "She's always been the kind of person who notices everything.",
    "We can't keep pretending that nothing happened last night.",
    "You should have told me sooner, before it was too late.",
    "It's strange how quickly the ordinary becomes precious.",
    "Anyway, let's not talk about it anymore, okay?",
]

WIDTH, HEIGHT, X, Y = 1100, 170, 260, 420


def main() -> int:
    root = tk.Tk()
    root.title("YuuTranslate 演示字幕")
    root.overrideredirect(True)   # 无标题栏，纯字幕条
    root.geometry(f"{WIDTH}x{HEIGHT}+{X}+{Y}")
    root.configure(bg="#0b0b0d")
    root.attributes("-topmost", True)
    root.bind("<Escape>", lambda _e: root.destroy())

    canvas = tk.Canvas(root, bg="#0b0b0d", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    text_id = canvas.create_text(
        WIDTH // 2, HEIGHT // 2, text=LINES[0], fill="#f2f4f8",
        font=("Segoe UI", 28), width=WIDTH - 60, justify="center",
    )

    def cycle() -> None:
        canvas.itemconfigure(text_id, text=random.choice(LINES))
        root.after(4000, cycle)

    root.after(4000, cycle)
    print(f"演示窗口位置: {X},{Y} 尺寸 {WIDTH}x{HEIGHT}")
    print(f"框选区域可用: --region {X},{Y},{WIDTH},{HEIGHT}")
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
