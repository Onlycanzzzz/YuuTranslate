"""Windows 自带 OCR（Windows.Media.Ocr）封装。

不自带模型、不联网、按单词给框 —— 正好适合"鼠标悬停在单词上"这个交互。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from PIL import Image, ImageOps

try:
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import (
        BitmapAlphaMode,
        BitmapPixelFormat,
        SoftwareBitmap,
    )
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    HAVE_WINRT = True
except Exception as exc:  # pragma: no cover
    HAVE_WINRT = False
    _IMPORT_ERROR = exc

# 动态范围小于这个值，说明画面很"平"，才需要拉对比度
WASHED_OUT_RANGE = 180

# 自动倍率：字高低于 SMALL_TEXT_HEIGHT 才放大，目标做到 TARGET_TEXT_HEIGHT
SMALL_TEXT_HEIGHT = 18.0
TARGET_TEXT_HEIGHT = 26.0
MAX_AUTO_SCALE = 3.0


@dataclass(frozen=True)
class Word:
    """一个识别出的单词。坐标是**原图**像素（已除回缩放倍率）。"""

    text: str
    x: int
    y: int
    w: int
    h: int
    line: int

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2

    def contains(self, px: float, py: float, pad: int = 1) -> bool:
        return (
            self.x - pad <= px <= self.x + self.w + pad
            and self.y - pad <= py <= self.y + self.h + pad
        )

    def moved_from(self, other: "Word", tol: float = 12.0) -> bool:
        return abs(self.cx - other.cx) > tol or abs(self.cy - other.cy) > tol


def available_languages() -> list[str]:
    if not HAVE_WINRT:
        return []
    return sorted(l.language_tag for l in OcrEngine.available_recognizer_languages)


def _make_engine(language: str):
    if not HAVE_WINRT:
        raise RuntimeError(
            "没有 Windows OCR 绑定（winrt）。请先运行: pip install -r requirements.txt"
        ) from _IMPORT_ERROR
    try:
        lang = Language(language)
        engine = OcrEngine.try_create_from_language(lang)
    except Exception:
        engine = None
    if engine is None:
        engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise RuntimeError(
            f"系统没有安装 {language} 的 OCR 语言包（可用: {available_languages()}）"
        )
    return engine


def _to_software_bitmap(img: Image.Image) -> SoftwareBitmap:
    rgba = img.convert("RGBA")
    w, h = rgba.size
    data = bytearray(rgba.tobytes())
    data[0::4], data[2::4] = data[2::4], data[0::4]  # RGBA -> BGRA
    writer = DataWriter()
    writer.write_bytes(bytes(data))
    return SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(),
        BitmapPixelFormat.BGRA8,
        w,
        h,
        BitmapAlphaMode.PREMULTIPLIED,
    )


async def _await_op(op):
    return await op


def _sync(op):
    """把 IAsyncOperation 变成同步结果。"""
    try:
        return op.get()
    except AttributeError:
        return asyncio.run(_await_op(op))


def prepare(img: Image.Image, scale: float = 1.0) -> Image.Image:
    """放大 + 灰度化。

    实测结论（tools/selftest 之外的对照实验）：
    - **不要锐化** 。UnsharpMask 在渐变背景上会造出光晕，把整行字糊成
      "OOOOOQQQOOOOOC"，准确率从 100% 掉到 53%
    - 自动对比度只在画面本身很"平"的时候才有用；正常白字黑边的高对比字幕
      做了反而变差（86.7% vs 100%），所以按动态范围决定要不要做
    """
    if scale and abs(scale - 1.0) > 1e-3:
        img = img.resize(
            (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
            Image.LANCZOS,
        )
    gray = img.convert("L")

    low, high = gray.getextrema()
    if high - low < WASHED_OUT_RANGE:      # 灰蒙蒙的画面才拉对比度
        gray = ImageOps.autocontrast(gray, cutoff=1)

    return gray.convert("RGB")


class Recognizer:
    def __init__(self, language: str = "en-US", scale: float = 0):
        self.language = language
        self.scale = scale
        self._engine = None

    @property
    def engine(self):
        if self._engine is None:
            self._engine = _make_engine(self.language)
        return self._engine

    def recognize(self, img: Image.Image) -> list[Word]:
        """img 是屏幕区域的原图；返回的坐标已映射回 img 的像素空间。

        scale <= 0 表示自动：先按原尺寸认一遍，字太小时才放大重认。
        实测固定放大 2 倍会伤大字号（34px 时 100% -> 70%），
        而小字号不放大又认不准（14px 时 93.9% -> 100%）。
        """
        if self.scale and self.scale > 0:
            return self._recognize_at(img, self.scale)

        words = self._recognize_at(img, 1.0)
        height = median_height(words)
        if 0 < height < SMALL_TEXT_HEIGHT:
            bumped = min(MAX_AUTO_SCALE, max(1.5, TARGET_TEXT_HEIGHT / height))
            bigger = self._recognize_at(img, bumped)
            # 放大后至少要认出一样多的词，否则宁可用原尺寸的结果
            if len(bigger) >= len(words):
                return bigger
        return words

    def _recognize_at(self, img: Image.Image, scale: float) -> list[Word]:
        processed = prepare(img, scale)
        bitmap = _to_software_bitmap(processed)
        result = _sync(self.engine.recognize_async(bitmap))

        words: list[Word] = []
        for line_idx, line in enumerate(result.lines):
            for w in line.words:
                r = w.bounding_rect
                x = r.x / scale
                y = r.y / scale
                ww = r.width / scale
                hh = r.height / scale
                text = w.text.strip()
                if not text:
                    continue
                words.append(
                    Word(
                        text=text,
                        x=int(round(x)),
                        y=int(round(y)),
                        w=max(2, int(round(ww))),
                        h=max(2, int(round(hh))),
                        line=line_idx,
                    )
                )
        return cluster_lines(words)


def median_height(words: list[Word]) -> float:
    if not words:
        return 0.0
    heights = sorted(w.h for w in words)
    return float(heights[len(heights) // 2])


def cluster_lines(words: list[Word], tol_ratio: float = 0.6) -> list[Word]:
    """按 y 中心重新分行，不完全信 Windows OCR 的 line 分组。

    OCR 对挨得很近的两行字幕（行距小）经常并成一行，
    导致整句变成一条超长行；按字高聚类更稳。

    返回的 Word 带新的 line 序号（从上到下）。
    """
    if not words:
        return []
    heights = sorted(w.h for w in words)
    median = heights[len(heights) // 2]
    tol = max(6.0, median * tol_ratio)

    rows: list[dict] = []           # {"cy": float, "words": [...]}
    for w in sorted(words, key=lambda w: w.cy):
        for row in rows:
            if abs(row["cy"] - w.cy) <= tol:
                row["words"].append(w)
                row["cy"] = sum(x.cy for x in row["words"]) / len(row["words"])
                break
        else:
            rows.append({"cy": w.cy, "words": [w]})

    rows.sort(key=lambda r: r["cy"])
    out: list[Word] = []
    for idx, row in enumerate(rows):
        for w in sorted(row["words"], key=lambda w: w.x):
            out.append(
                Word(text=w.text, x=w.x, y=w.y, w=w.w, h=w.h, line=idx)
            )
    return out
