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

# 动态范围小于这个值，说明画面很"平"，没法二值化，只能拉对比度
FLAT_RANGE = 60

# 二值化阈值 = 最亮像素 - 这个值（字幕通常是最亮的那一层）
BINARIZE_MARGIN = 40
BINARIZE_FLOOR = 140

# 自动倍率：字高低于 SMALL_TEXT_HEIGHT 才放大，目标做到 TARGET_TEXT_HEIGHT
SMALL_TEXT_HEIGHT = 18.0
TARGET_TEXT_HEIGHT = 26.0
MAX_AUTO_SCALE = 3.0

# 字高到这个程度，加中值滤波不会被抹平，反而能压掉背景碎点
LARGE_TEXT_HEIGHT = 20.0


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


def prepare(
    img: Image.Image,
    scale: float = 1.0,
    binarize: bool = True,
    median: bool = False,
) -> Image.Image:
    """放大 → 灰度 →（中值滤波）→ 二值化。

    实测结论（都是拿真实截图/录屏对照出来的）：
    - **不要锐化**。UnsharpMask 在渐变背景上会造出光晕，把整行字糊成
      "OOOOOQQQOOOOOC"，准确率从 100% 掉到 53%
    - **二值化是最大的一步提升**。同一张真实字幕：
        灰度      "If you hayen't decided on a.club ... qpuncil?"   94.1%
        二值化    "If you haven't decided on a club ... council?"   100%
    - **中值滤波只对大字号做**。它能压掉细碎的背景和压缩噪点，
      录屏实测平均 87% → 95%（最差的一帧 70% → 90%）；
      但 12~14px 的小字会被 3x3 直接抹平（100% → 0%），所以按字高分流。
    - 阈值用「最亮像素 - 40」，不用固定值：固定 220 遇到灰白字幕(200)
      会把整行打成全黑（0%），自适应就没这个问题。
    """
    if scale and abs(scale - 1.0) > 1e-3:
        img = img.resize(
            (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
            Image.LANCZOS,
        )
    gray = img.convert("L")
    if median:
        gray = gray.filter(ImageFilter.MedianFilter(3))

    low, high = gray.getextrema()
    if binarize and high - low >= FLAT_RANGE:
        threshold = max(high - BINARIZE_MARGIN, BINARIZE_FLOOR)
        gray = gray.point(lambda p: 255 if p > threshold else 0)
    elif high - low < FLAT_RANGE:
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
            return self._recognize_at(img, self.scale, median=True)

        words = self._recognize_at(img, 1.0, median=False)
        height = median_height(words)
        if 0 < height < SMALL_TEXT_HEIGHT:
            # 小字：放大重认。这里**不能**加中值滤波——放大后笔画本来就细，
            # 3x3 会直接抹掉（12px 实测 100% -> 83%）
            bumped = min(MAX_AUTO_SCALE, max(1.5, TARGET_TEXT_HEIGHT / height))
            bigger = self._recognize_at(img, bumped, median=False)
            # 放大后至少要认出一样多的词，否则宁可用原尺寸的结果
            if len(bigger) >= len(words):
                return bigger
        elif height >= LARGE_TEXT_HEIGHT:
            # 大字：再加一道中值滤波，把背景碎点和压缩噪点压掉
            cleaner = self._recognize_at(img, 1.0, median=True)
            if len(cleaner) >= len(words):
                return cleaner
        return words

    def _recognize_at(
        self, img: Image.Image, scale: float, median: bool = False
    ) -> list[Word]:
        words = self._recognize_prepared(img, scale, binarize=True, median=median)
        if not words:
            # 二值化把字吃掉了（比如字幕比背景还暗），退回灰度再试一次
            words = self._recognize_prepared(
                img, scale, binarize=False, median=median
            )
        return words

    def _recognize_prepared(
        self, img: Image.Image, scale: float, binarize: bool, median: bool = False
    ) -> list[Word]:
        processed = prepare(img, scale, binarize=binarize, median=median)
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
