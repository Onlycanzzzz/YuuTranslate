"""生成 B 站视频封面（16:9，1920x1080 + 1146x717）。

不用 AI 生图：中文必须精确，全部用 PIL 渲染。
视觉语言跟程序保持一致（深色卡片 + 天蓝强调色 + 圆角）。

    python tools/make_cover.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "promo"
ASSETS = ROOT / "assets"

W, H = 1920, 1080

BG_TOP = (9, 11, 15)
BG_BOTTOM = (16, 22, 31)
CARD = (28, 31, 39)
CARD_EDGE = (64, 72, 89)
TEXT = (241, 244, 249)
MUTED = (148, 158, 176)
ACCENT = (125, 211, 252)
WARM = (240, 170, 120)

YAHEI_B = "C:/Windows/Fonts/msyhbd.ttc"
YAHEI = "C:/Windows/Fonts/msyh.ttc"
SEGOE_B = "C:/Windows/Fonts/segoeuib.ttf"
SEGOE = "C:/Windows/Fonts/segoeui.ttf"


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    for candidate in (path, YAHEI_B, SEGOE_B):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


# ----------------------------------------------------------------- 背景
def vertical_gradient(size, top, bottom) -> Image.Image:
    w, h = size
    mask = Image.linear_gradient("L").resize((w, h), Image.BILINEAR)
    img = Image.new("RGB", (w, h), top)
    img.paste(Image.new("RGB", (w, h), bottom), (0, 0), mask)
    return img


def soft_glow(size, color, strength=90, power=1.6, blur_ratio=0.06):
    """低分辨率画同心圆再放大模糊：alpha 在外圈归零，不会露出方块边。"""
    w, h = size
    small = (max(8, w // 10), max(8, h // 10))
    layer = Image.new("L", small, 0)
    d = ImageDraw.Draw(layer)
    cx, cy = small[0] / 2, small[1] / 2
    radius = min(small) / 2 * 0.94
    steps = 48
    for i in range(steps, 0, -1):
        r = radius * i / steps
        a = int(strength * (1 - i / steps) ** power)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=a)
    layer = layer.resize(size, Image.BICUBIC).filter(
        ImageFilter.GaussianBlur(max(2, int(min(size) * blur_ratio)))
    )
    return Image.new("RGB", size, color), layer


def build_background() -> Image.Image:
    base = vertical_gradient((W, H), BG_TOP, BG_BOTTOM).convert("RGB")

    for color, alpha, center, box in (
        (ACCENT, 62, (0.70, 0.26), 1500),
        (WARM, 30, (0.95, 0.92), 1100),
        ((64, 104, 180), 46, (0.12, 1.02), 1500),
        (ACCENT, 26, (0.85, 0.72), 900),
    ):
        glow, mask = soft_glow((box, box), color, alpha, blur_ratio=0.09)
        x = int(center[0] * W - box / 2)
        y = int(center[1] * H - box / 2)
        # 用自己当遮罩贴上去
        layer = Image.new("RGB", (W, H), (0, 0, 0))
        layer.paste(glow, (x, y))
        m = Image.new("L", (W, H), 0)
        m.paste(mask, (x, y))
        base.paste(layer, (0, 0), m)

    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for x in range(0, W, 48):
        gd.line([(x, 0), (x, H)], fill=(255, 255, 255, 5))
    for y in range(0, H, 48):
        gd.line([(0, y), (W, y)], fill=(255, 255, 255, 5))
    base = Image.alpha_composite(base.convert("RGBA"), grid).convert("RGB")

    # 左侧压暗保证文字对比（越往右越轻）
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for x in range(W):
        sd.line([(x, 0), (x, H)], fill=int(200 * max(0.0, 1 - x / (W * 0.66))))
    base = Image.composite(Image.new("RGB", (W, H), (4, 5, 8)), base, shade)
    return base


# ----------------------------------------------------------------- 组件
def shadowed_text(img, xy, text, fnt, fill, offset=(0, 7), blur=12,
                  shadow_alpha=200, anchor="la"):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text((xy[0] + offset[0], xy[1] + offset[1]), text, font=fnt,
           fill=(0, 0, 0, shadow_alpha), anchor=anchor)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img.alpha_composite(layer)
    ImageDraw.Draw(img).text(xy, text, font=fnt, fill=fill, anchor=anchor)
    return img


def rounded_card(img, box, radius=16, fill=CARD, edge=CARD_EDGE, width=2, alpha=240):
    x1, y1, x2, y2 = box
    card = Image.new("RGBA", (x2 - x1, y2 - y1), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([1, 1, x2 - x1 - 2, y2 - y1 - 2], radius=radius,
                        fill=fill + (alpha,), outline=edge + (255,), width=width)
    img.alpha_composite(card, (x1, y1))
    return img


def chip(img, xy, text, fnt, color=ACCENT, fill=(20, 44, 58, 210)):
    d = ImageDraw.Draw(img)
    tw = int(d.textlength(text, font=fnt))
    pad_x, pad_y = 20, 11
    w, h = tw + pad_x * 2, fnt.size + pad_y * 2
    x, y = xy
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2,
                        fill=fill, outline=color + (120,), width=2)
    d.text((x + pad_x, y + pad_y - 1), text, font=fnt, fill=color)
    return w


def pill_at(img, xy, text, fnt, color, fill, alpha=170):
    d = ImageDraw.Draw(img)
    tw = int(d.textlength(text, font=fnt))
    pad_x, pad_y = 22, 12
    w, h = tw + pad_x * 2, fnt.size + pad_y * 2
    x, y = xy
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2,
                        fill=fill + (alpha,), outline=color + (150,), width=2)
    d.text((x + pad_x, y + pad_y - 1), text, font=fnt, fill=color)
    return w


# ----------------------------------------------------------------- 主体
def build_cover() -> Image.Image:
    img = build_background().convert("RGBA")

    f_badge = font(YAHEI_B, 25)
    f_title = font(YAHEI_B, 92)
    f_title2 = font(YAHEI_B, 74)
    f_sub = font(YAHEI, 31)
    f_eng = font(SEGOE, 29)
    f_word = font(SEGOE_B, 33)
    f_def = font(YAHEI, 23)
    f_src = font(YAHEI, 16)
    f_chip = font(YAHEI, 22)
    f_foot = font(YAHEI, 21)

    X = 104

    # 徽章：产品名 + vibe coding 标签
    d = ImageDraw.Draw(img)
    bx = X
    bx += pill_at(img, (bx, 74), "YuuTranslate", f_badge, ACCENT, (19, 62, 84)) + 12
    pill_at(img, (bx, 74), "vibe coding 出品", f_badge, WARM, (58, 38, 26), alpha=190)

    # 标题
    shadowed_text(img, (X - 4, 148), "英配版看不懂？", f_title, TEXT)
    shadowed_text(img, (X - 4, 268), "鼠标一停，", f_title2, TEXT)

    y2 = 356
    accent_text = "中文就出来"
    shadowed_text(img, (X - 4, y2), accent_text, f_title2, ACCENT)
    tw = ImageDraw.Draw(img).textlength(accent_text, font=f_title2)
    ImageDraw.Draw(img).rounded_rectangle(
        [X - 2, y2 + 92, X - 2 + tw, y2 + 101], radius=4, fill=ACCENT
    )

    ImageDraw.Draw(img).text(
        (X, y2 + 124), "屏幕取词 · 不用字幕文件 · 任何播放器", font=f_sub, fill=MUTED
    )

    # 右上 logo（带柔和辉光 + 投影，让它"浮"起来）
    logo_size = 380
    glow, gmask = soft_glow((820, 820), ACCENT, 120, power=1.7, blur_ratio=0.11)
    img.paste(glow, (1370, 0), gmask)
    logo = Image.open(ASSETS / "logo.png").convert("RGBA").resize(
        (logo_size, logo_size), Image.LANCZOS
    )
    drop = Image.new("RGBA", img.size, (0, 0, 0, 0))
    drop.paste(Image.new("RGBA", logo.size, (0, 0, 0, 110)), (1444, 152), logo)
    drop = drop.filter(ImageFilter.GaussianBlur(14))
    img.alpha_composite(drop)
    img.alpha_composite(logo, (1440, 140))

    # ---- 取词条（横贯整幅，压低画面重心）
    strip_box = (X, 604, 1810, 692)
    rounded_card(img, strip_box, radius=18, alpha=232)
    d = ImageDraw.Draw(img)
    d.text((X + 44, 604 + 25), "We can't keep pretending that nothing happened last night.",
           font=f_eng, fill=TEXT)
    for dy in (-6, 6):
        for dx in (16, 23):
            d.ellipse([X + dx - 2, 648 + dy - 2, X + dx + 2, 648 + dy + 2], fill=MUTED)

    # ---- 释义气泡
    bubble = (X + 150, 722, X + 150 + 430, 722 + 142)
    rounded_card(img, bubble, radius=18, alpha=250)
    bx, by = bubble[0] + 28, bubble[1] + 22
    d.text((bx, by), "pretending", font=f_word, fill=TEXT)
    d.text((bx, by + 46), "v. 假装；伪装（pretend 的现在分词）", font=f_def, fill=TEXT)
    d.text((bx, by + 84), "本地词典 · 0.2ms", font=f_src, fill=MUTED)
    d.rounded_rectangle([bubble[0] + 2, bubble[1] + 20, bubble[0] + 6, bubble[3] - 20],
                        radius=2, fill=ACCENT)

    # ---- 右下角三个卖点
    cx, cy = 1140, 748
    for text in ("77 万词条", "离线可用", "不抢焦点"):
        w = chip(img, (cx, cy), text, f_chip)
        cx += w + 16

    d2 = ImageDraw.Draw(img)
    d2.text((1140, 826), "Windows 原生 OCR · 不下载模型", font=f_src, fill=MUTED)
    d2.text((1140, 856), "框一次，之后自动记住区域", font=f_src, fill=MUTED)

    # 页脚
    d2.text((X, 1012), "一个骚年 vibecoding 的产物 · github.com/Onlycanzzzz/YuuTranslate",
            font=f_foot, fill=MUTED)

    return img.convert("RGB")


def main() -> int:
    OUT.mkdir(exist_ok=True)
    cover = build_cover()
    targets = [
        (OUT / "cover.png", None),
        (OUT / "cover.jpg", None),
    ]
    cover.save(targets[0][0])
    cover.save(targets[1][0], quality=90, optimize=True)
    cover.resize((1146, 717), Image.LANCZOS).save(
        OUT / "cover-1146x717.jpg", quality=90, optimize=True
    )
    # 缩略图预览：B 站列表里就这个大小，用来检查还能不能看清
    cover.resize((420, 236), Image.LANCZOS).save(OUT / "_thumb_check.png")

    for name in ("cover.png", "cover.jpg", "cover-1146x717.jpg"):
        p = OUT / name
        print(f"{name:24s} {p.stat().st_size/1024:8.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
