"""自检：合成一张字幕图，跑一遍 OCR，检查识别质量与坐标。

    python tools/selftest_ocr.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".venv" / "Lib" / "site-packages"))

# CI 的 Windows runner 默认 cp1252，打印中文会 UnicodeEncodeError；
# 保留原编码，只把编码不了的字符替换掉，不让自检脚本自己崩。
if sys.stdout is not None:
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from yuu.ocr import Recognizer, available_languages  # noqa: E402

SAMPLE = "I don't think I understand what you mean by that."


def make_image(text: str = SAMPLE, width: int = 1000, height: int = 130) -> Image.Image:
    img = Image.new("RGB", (width, height), (12, 12, 14))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 36)
    draw.text((24, 44), text, font=font, fill=(245, 245, 245))
    return img


def main() -> int:
    print("可用语言:", available_languages())

    (ROOT / "data").mkdir(parents=True, exist_ok=True)
    img = make_image()
    img.save(ROOT / "data" / "_selftest.png")
    print(f"测试图: {img.size}")

    for scale in (1.0, 2.0, 3.0):
        rec = Recognizer("en-US", scale)
        t0 = time.perf_counter()
        words = rec.recognize(img)
        dt = (time.perf_counter() - t0) * 1000
        text = " ".join(w.text for w in words)
        print(f"\nscale={scale}  {dt:.0f}ms  {len(words)} words")
        print("  ->", text)
        if words:
            w = words[0]
            print(f"  首词框: x={w.x} y={w.y} w={w.w} h={w.h}  (原图高 {img.height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
