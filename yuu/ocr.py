"""Windows 自带 OCR（Windows.Media.Ocr）封装。

不自带模型、不联网、按单词给框 —— 正好适合"鼠标悬停在单词上"这个交互。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps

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


def prepare(img: Image.Image, scale: float = 2.0) -> Image.Image:
    """放大小字 + 提对比度，明显提高视频字幕的识别率。"""
    if scale and abs(scale - 1.0) > 1e-3:
        img = img.resize(
            (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
            Image.LANCZOS,
        )
    gray = img.convert("L")
    gray = ImageOps.autocontrast(gray, cutoff=1)
    gray = gray.filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))
    return gray.convert("RGB")


class Recognizer:
    def __init__(self, language: str = "en-US", scale: float = 2.0):
        self.language = language
        self.scale = scale
        self._engine = None

    @property
    def engine(self):
        if self._engine is None:
            self._engine = _make_engine(self.language)
        return self._engine

    def recognize(self, img: Image.Image) -> list[Word]:
        """img 是屏幕区域的原图；返回的坐标已映射回 img 的像素空间。"""
        scale = self.scale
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
        return words
