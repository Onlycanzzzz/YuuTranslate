"""主程序：截图 → OCR → 悬停命中 → 查词 → 气泡。"""

from __future__ import annotations

import queue
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass

from . import winapi
from .bar import ControlBar
from .bubble import Bubble
from .capture import ScreenCapture
from .lookup import Entry, Translator
from .ocr import Recognizer, Word
from .picker import RegionPicker
from .store import Settings

FRAME_TTL = 2.0          # 超过这个时间的 OCR 结果不再用于命中
STALE_FALLBACK_S = 1.5   # 当前帧读不到字时，最多回退这么久之前的结果
HOVER_GRACE_MS = 140     # 短暂"脱离"单词的容忍时间（OCR 抖动）
LEAVE_GRACE_MS = 260     # 鼠标离开单词后多久收起气泡


@dataclass
class Frame:
    words: list[Word]
    ts: float
    region: tuple[int, int, int, int]


class App:
    def __init__(self, settings: Settings, debug: bool = False):
        self.settings = settings
        self.debug = debug or bool(settings.get("show_debug"))

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("YuuTranslate")

        self.capture = ScreenCapture()
        self.recognizer = Recognizer(
            settings.get("ocr_language", "en-US"),
            float(settings.get("ocr_scale", 2.0)),
        )
        self.translator = Translator(settings["translator"])

        self.bubble = Bubble(self.root)
        self.bar = ControlBar(self.root, self)
        self.picker: RegionPicker | None = None

        self._lock = threading.Lock()
        self._frame: Frame | None = None
        self._last_good: Frame | None = None
        self._region = settings.region
        self._paused = False
        self._stop = threading.Event()
        self._last_error = ""
        self._mask_rects: list[tuple[int, int, int, int]] = []

        self._hover_key: str | None = None
        self._hover_since = 0.0
        self._last_hit_ts = 0.0
        self._shown_key: str | None = None
        self._leave_since = 0.0
        self._pending_key: str | None = None
        self._ai_inflight = False

        self._lookup_q: queue.Queue = queue.Queue()
        self._result_q: queue.Queue = queue.Queue()
        self._actions: queue.Queue = queue.Queue()
        self._threads = [
            threading.Thread(target=self._ocr_loop, daemon=True, name="ocr"),
            threading.Thread(target=self._lookup_loop, daemon=True, name="lookup"),
            threading.Thread(target=self._hotkey_loop, daemon=True, name="hotkeys"),
        ]

    def _dbg(self, msg: str) -> None:
        if self.debug:
            print(f"[yuu] {msg}", file=sys.stderr, flush=True)

    # ------------------------------------------------------------------ 生命周期
    def run(self) -> None:
        for t in self._threads:
            t.start()
        self.root.after(40, self._tick)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)

        if not self._region:
            self.root.after(120, self.pick_region)
        else:
            self.bar.set_status(f"识别中 · {self._region[2]}×{self._region[3]}")
        self.root.mainloop()

    def quit(self) -> None:
        self._stop.set()
        try:
            self.translator.save_cache()
        except Exception:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ 区域
    def pick_region(self) -> None:
        if self.picker is not None:
            return
        self.bubble.hide()
        self.bar.withdraw()
        self.picker = RegionPicker(
            self.root, on_done=self._on_region, on_cancel=self._on_pick_cancel
        )

    def _on_pick_cancel(self) -> None:
        self.picker = None
        self.bar.deiconify()

    def _on_region(self, region: tuple[int, int, int, int]) -> None:
        self.picker = None
        self.bar.deiconify()
        with self._lock:
            self._region = region
            self._frame = None
            self._last_good = None
        self.settings.region = region
        self.settings.save()
        self._hover_key = None
        self._shown_key = None
        self.bar.set_status(f"识别中 · {region[2]}×{region[3]}")

    def toggle_pause(self) -> None:
        self._paused = not self._paused
        self.bar.set_running(not self._paused)
        if self._paused:
            self.bubble.hide()
            self._shown_key = None
            self.bar.set_status("已暂停")
        else:
            r = self._region
            self.bar.set_status(f"识别中 · {r[2]}×{r[3]}" if r else "识别中")

    # ------------------------------------------------------------------ OCR 线程
    def _ocr_loop(self) -> None:
        interval = max(0.05, float(self.settings.get("ocr_interval_ms", 180)) / 1000)
        while not self._stop.is_set():
            with self._lock:
                region = self._region
            if self._paused or not region:
                time.sleep(0.1)
                continue
            started = time.monotonic()
            try:
                img = self.capture.grab(region)
                img = self._mask_overlays(img, region)
                words = self.recognizer.recognize(img)
            except Exception as exc:  # OCR 偶发失败不该弄死线程
                with self._lock:
                    self._last_error = f"{type(exc).__name__}: {exc}"
                time.sleep(0.5)
                continue

            ox, oy = region[0], region[1]
            screen_words = [
                Word(
                    text=w.text, x=w.x + ox, y=w.y + oy,
                    w=w.w, h=w.h, line=w.line,
                )
                for w in words
            ]
            with self._lock:
                frame = Frame(words=screen_words, ts=time.monotonic(), region=region)
                self._frame = frame
                if screen_words:
                    self._last_good = frame

            elapsed = time.monotonic() - started
            time.sleep(max(0.0, interval - elapsed))

    def _mask_overlays(self, img, region):
        """把气泡/控制条自己盖住的地方涂黑，免得 OCR 把自己的界面识别进去。"""
        if not self._mask_rects:
            return img
        from PIL import ImageDraw

        draw = None
        ox, oy = region[0], region[1]
        for x, y, w, h in self._mask_rects:
            x1, y1 = x - ox, y - oy
            x2, y2 = x1 + w, y1 + h
            if x2 <= 0 or y2 <= 0 or x1 >= img.width or y1 >= img.height:
                continue
            if draw is None:
                draw = ImageDraw.Draw(img)
            draw.rectangle([x1, y1, x2, y2], fill=(0, 0, 0))
        return img

    # ------------------------------------------------------------------ 查词线程
    def _lookup_loop(self) -> None:
        while not self._stop.is_set():
            try:
                key, word = self._lookup_q.get(timeout=0.2)
            except queue.Empty:
                continue
            # 只处理最新的请求
            while not self._lookup_q.empty():
                try:
                    key, word = self._lookup_q.get_nowait()
                except queue.Empty:
                    break
            try:
                entry: Entry = self.translator.lookup(word)
            except Exception as exc:
                entry = Entry(word=word, note=f"查询失败：{exc}")
            self._result_q.put((key, entry))

    # ------------------------------------------------------------------ 热键线程
    def _hotkey_loop(self) -> None:
        registry = winapi.HotkeyRegistry(self.settings.get("hotkeys", {}))
        registry.register()
        self._dbg(
            f"hotkeys registered={registry.registered} fallback={list(registry.fallback)}"
        )
        watcher = winapi.HotkeyWatcher(registry.fallback) if registry.fallback else None
        try:
            while not self._stop.is_set():
                for name in registry.pump():
                    # Tk 只能在主线程碰，这里只投递动作
                    self._actions.put(name)
                if watcher is not None:
                    for name in watcher.poll():
                        self._actions.put(name)
                time.sleep(0.02)
        finally:
            registry.unregister()

    def _drain_actions(self) -> None:
        while True:
            try:
                name = self._actions.get_nowait()
            except queue.Empty:
                return
            if name == "pick":
                self.pick_region()
            elif name == "toggle":
                self.toggle_pause()
            elif name == "quit":
                self.quit()
                return

    # ------------------------------------------------------------------ 主循环
    def _tick(self) -> None:
        if self._stop.is_set():
            return
        try:
            self._process()
        finally:
            if not self._stop.is_set():
                try:
                    self.root.after(40, self._tick)
                except tk.TclError:
                    pass

    def _process(self) -> None:
        self._drain_actions()
        self._drain_results()
        # 只在主线程碰 Tk，所以这里统一刷新需要遮罩的区域
        self._mask_rects = [
            r for r in (self.bubble.rect(), self.bar.rect()) if r
        ]
        if self._paused:
            return

        with self._lock:
            frame = self._frame
            last_good = self._last_good
        now = time.monotonic()

        if frame is None or now - frame.ts > FRAME_TTL:
            self._on_no_hit()
            return

        cx, cy = winapi.cursor_pos()
        hit = self._hit_test(frame, cx, cy)

        # B 站这类播放器，鼠标移到画面底部会弹出控制条盖住字幕；
        # 气泡自己盖住的字也会被遮罩掉。这时拿最近一次有效结果补位，
        # 否则悬停会断、气泡会闪。
        if hit is None and last_good is not None and now - last_good.ts < STALE_FALLBACK_S:
            if last_good is not frame:
                hit = self._hit_test(last_good, cx, cy)

        if hit is None:
            self._on_no_hit()
            self.bar.set_hover(None)
            return

        self._last_hit_ts = now
        self._leave_since = 0.0
        key = self._key(hit)
        self.bar.set_hover(hit.text)

        if key != self._hover_key:
            self._hover_key = key
            self._hover_since = now
            self._dbg(f"hover start: {hit.text!r} @{hit.x},{hit.y} {hit.w}x{hit.h}")
            return

        hover_ms = float(self.settings.get("hover_ms", 550)) / 1000
        if now - self._hover_since < hover_ms:
            return

        if key == self._shown_key:
            return
        if key == self._pending_key:
            return

        self._pending_key = key
        self._lookup_q.put((key, hit.text))
        self._dbg(f"lookup: {hit.text!r}")

    def _on_no_hit(self) -> None:
        now = time.monotonic()
        if self._hover_key and now - self._last_hit_ts < HOVER_GRACE_MS / 1000:
            return  # OCR 抖动，先不动
        self._hover_key = None
        if self._shown_key is not None:
            if self._leave_since == 0.0:
                self._leave_since = now
            elif now - self._leave_since > LEAVE_GRACE_MS / 1000:
                self._hide_bubble()

    def _hide_bubble(self) -> None:
        self.bubble.hide()
        self._shown_key = None
        self._leave_since = 0.0

    def _drain_results(self) -> None:
        while True:
            try:
                key, entry = self._result_q.get_nowait()
            except queue.Empty:
                break
            if key == self._pending_key:
                self._pending_key = None
                self._dbg(
                    f"result: {entry.word!r} src={entry.source} "
                    f"lines={entry.lines} note={entry.note!r}"
                )
                if key == self._hover_key:  # 鼠标还停在同一个词上
                    try:
                        self.bubble.show(entry, winapi.cursor_pos())
                        self._shown_key = key
                    except Exception as exc:
                        self._dbg(f"bubble show failed: {exc!r}")
                    if self.debug:
                        self.bar.set_lookup(entry)

    # ------------------------------------------------------------------ 工具
    @staticmethod
    def _key(w: Word) -> str:
        return f"{w.line}|{w.text.lower()}|{int(w.cx // 6)}|{int(w.cy // 6)}"

    @staticmethod
    def _hit_test(frame: Frame, x: int, y: int) -> Word | None:
        best: Word | None = None
        for w in frame.words:
            if w.contains(x, y, pad=2):
                if best is None or w.w * w.h < best.w * best.h:
                    best = w
        return best
