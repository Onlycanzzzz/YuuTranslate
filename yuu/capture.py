"""屏幕区域抓取。优先 mss（快），退化为 Pillow ImageGrab。"""

from __future__ import annotations

from PIL import Image, ImageGrab

try:
    import mss  # type: ignore
except Exception:  # pragma: no cover
    mss = None


class ScreenCapture:
    """每个线程各自持有一个抓屏器（mss 的实例不是线程安全的）。"""

    def __init__(self) -> None:
        self._sct = None

    def _ensure(self):
        if self._sct is None:
            if mss is not None:
                self._sct = mss.mss()
            else:
                self._sct = False  # 标记走 Pillow 分支
        return self._sct

    def grab(self, region: tuple[int, int, int, int]) -> Image.Image:
        """region = (x, y, w, h)，物理像素 → RGB Image。"""
        x, y, w, h = region
        w, h = max(1, int(w)), max(1, int(h))
        sct = self._ensure()

        if sct:
            shot = sct.grab({"left": x, "top": y, "width": w, "height": h})
            return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

        return ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).convert("RGB")
