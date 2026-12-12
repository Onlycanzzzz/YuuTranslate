"""从截图生成应用图标：assets/logo.png + assets/logo.ico

    python tools/make_logo.py [源图路径]

处理流程：裁到脸部 → 放大 → 轻微锐化 → 圆角方形遮罩 → 描边细环 → 导出多尺寸 ico。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SRC = ASSETS / "logo-source.png"

SIZE = 512
RADIUS = int(SIZE * 0.22)
RING = max(2, SIZE // 96)

# 源图里的脸大约在这个范围内（152x151 的截图）
CROP = (24, 8, 150, 148)


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=radius, fill=255
    )
    return mask


def build(src: Path) -> Image.Image:
    img = Image.open(src).convert("RGBA")
    img = img.crop(CROP)
    # 拉成正方形（不动比例，居中填充）
    w, h = img.size
    side = max(w, h)
    square = Image.new("RGBA", (side, side), (30, 26, 24, 255))
    square.paste(img, ((side - w) // 2, (side - h) // 2))

    big = square.resize((SIZE, SIZE), Image.LANCZOS)
    big = big.filter(ImageFilter.UnsharpMask(radius=1.6, percent=110, threshold=2))
    big = ImageEnhance.Contrast(big).enhance(1.06)
    big = ImageEnhance.Color(big).enhance(1.04)

    out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    out.paste(big, (0, 0), rounded_mask(SIZE, RADIUS))

    # 一圈淡淡的描边，深色背景上能立住
    ring = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(ring).rounded_rectangle(
        (RING // 2, RING // 2, SIZE - 1 - RING // 2, SIZE - 1 - RING // 2),
        radius=RADIUS, outline=(255, 255, 255, 46), width=RING,
    )
    out.alpha_composite(ring)
    return out


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC
    if not src.is_file():
        print(f"找不到源图：{src}")
        return 1

    ASSETS.mkdir(exist_ok=True)
    logo = build(src)
    png = ASSETS / "logo.png"
    logo.save(png)

    ico = ASSETS / "logo.ico"
    logo.save(
        ico,
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    # 小尺寸预览，方便肉眼检查 16/32px 下是否还认得出来
    strip = Image.new("RGBA", (16 + 32 + 48 + 64 + 4 * 12, 64), (24, 24, 28, 255))
    x = 6
    for s in (16, 32, 48, 64):
        strip.paste(logo.resize((s, s), Image.LANCZOS), (x, (64 - s) // 2))
        x += s + 12
    strip.save(ASSETS / "_logo_preview.png")

    print(f"OK  {png} ({png.stat().st_size} B)")
    print(f"OK  {ico} ({ico.stat().st_size} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
