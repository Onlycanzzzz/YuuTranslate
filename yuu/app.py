"""主程序：截图 → OCR → 悬停命中 → 查词 → 气泡。"""

from __future__ import annotations

import queue
import re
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
from .paths import resource
from .store import Settings
from .strip import MirrorStrip

FRAME_TTL = 2.0          # 超过这个时间的 OCR 结果不再用于命中

# OCR 经常把词间的空格认成 . 或 ,（actually.coming / yoU'll,be），拆回两个词
_EATEN_SPACE = re.compile(r"(?<=[A-Za-z])[.,](?=[A-Za-z])")


def tidy_tokens(tokens: list[str]) -> list[str]:
    out: list[str] = []
    for tok in tokens:
        for part in _EATEN_SPACE.sub(" ", tok).split(" "):
            if part:
                out.append(part)
    return out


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
        self._icon_img = self._set_icon()

        self.capture = ScreenCapture()
        self.recognizer = Recognizer(
            settings.get("ocr_language", "en-US"),
            float(settings.get("ocr_scale", 0)),
        )
        self.translator = Translator(settings["translator"])

        self.bubble = Bubble(self.root)
        self.bar = ControlBar(self.root, self)
        self.strip = MirrorStrip(self.root, on_moved=self._save_strip_pos)
        pos = settings.get("strip_pos")
        if pos and len(pos) == 2:
            self.strip.set_pos(int(pos[0]), int(pos[1]))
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
        self._pending_from_strip = False
        self._ai_inflight = False
        self._strip_text = ""
        self._pending_line = ""
        self._pending_count = 0

        self._lookup_q: queue.Queue = queue.Queue()
        self._result_q: queue.Queue = queue.Queue()
        self._actions: queue.Queue = queue.Queue()
        self._threads = [
            threading.Thread(target=self._ocr_loop, daemon=True, name="ocr"),
            threading.Thread(target=self._lookup_loop, daemon=True, name="lookup"),
            threading.Thread(target=self._hotkey_loop, daemon=True, name="hotkeys"),
        ]

    def _set_icon(self):
        """任务栏 / 窗口图标。Tk 8.6 支持直接读 PNG。"""
        try:
            img = tk.PhotoImage(file=str(resource("assets", "logo.png")))
            self.root.iconphoto(True, img)   # 之后的 Toplevel 也继承
            return img
        except Exception:
            return None

    def _dbg(self, msg: str) -> None:
        if self.debug and sys.stderr is not None:
            try:
                print(f"[yuu] {msg}", file=sys.stderr, flush=True)
            except (UnicodeEncodeError, OSError):
                pass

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
        self.strip.hide()
        self.picker = RegionPicker(
            self.root, on_done=self._on_region, on_cancel=self._on_pick_cancel
        )

    def _save_strip_pos(self) -> None:
        pos = self.strip.pos()
        if pos:
            self.settings["strip_pos"] = [int(pos[0]), int(pos[1])]
        else:
            self.settings["strip_pos"] = None
        self.settings.save()

    def _on_pick_cancel(self) -> None:
        self.picker = None
        self.bar.deiconify()
        if self.settings.get("mirror_strip", True):
            self.strip.show()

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
        self._strip_text = ""
        self._pending_line = ""
        self._pending_count = 0
        self.strip._placed = False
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
        interval = max(0.05, float(self.settings.get("ocr_interval_ms", 150)) / 1000)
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
                words = self._filter_noise(self.recognizer.recognize(img))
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
            elif name == "strip":
                self.toggle_strip()
            elif name == "quit":
                self.quit()
                return

    # ------------------------------------------------------------------ 主循环
    def _tick(self) -> None:
        if self._stop.is_set():
            return
        try:
            self._process()
        except Exception as exc:      # 界面层出错不能把刷新循环打死
            self._dbg(f"tick error: {type(exc).__name__}: {exc}")
            import traceback

            traceback.print_exc()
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
            r for r in (self.bubble.rect(), self.bar.rect(), self.strip.rect()) if r
        ]
        if self._paused:
            return

        now = time.monotonic()

        # 取词条优先：鼠标在条上时播放器收不到鼠标，不会弹控制条
        if self.strip.visible:
            hov = self.strip.hover()
            if hov:
                text, since = hov
                # 只按词做 key：字幕换行但鼠标还压着同一个词时，计时不该被打断
                self._hover_scan(text, f"strip|{text.lower()}", since, from_strip=True)
                return

        with self._lock:
            frame = self._frame
            last_good = self._last_good

        self._update_strip(frame)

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

        self._hover_scan(hit.text, self._key(hit), now)

    def _hover_scan(self, text: str, key: str, since: float, from_strip: bool = False) -> None:
        """统一的悬停计时：命中同一目标超过 hover_ms 才查词。"""
        now = time.monotonic()
        self._last_hit_ts = now
        self._leave_since = 0.0
        self.bar.set_hover(text)

        if key != self._hover_key:
            self._hover_key = key
            self._hover_since = since
            self._dbg(f"hover start: {text!r}{' (取词条)' if from_strip else ''}")
            return

        hover_ms = float(self.settings.get("hover_ms", 550)) / 1000
        if now - self._hover_since < hover_ms:
            return

        if key == self._shown_key:
            return
        if key == self._pending_key:
            return

        self._pending_key = key
        self._pending_from_strip = from_strip
        self._lookup_q.put((key, text))
        self._dbg(f"lookup: {text!r}")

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
                        self.bubble.show(entry, self._anchor(), above=self._pending_from_strip)
                        self._shown_key = key
                    except Exception as exc:
                        self._dbg(f"bubble show failed: {exc!r}")
                    if self.debug:
                        self.bar.set_lookup(entry)

    def _anchor(self) -> tuple[int, int]:
        """气泡挂在哪：取词条上取词就贴条上边沿居中，否则跟着鼠标。"""
        cx, cy = winapi.cursor_pos()
        if self._pending_from_strip:
            rect = self.strip.rect()
            if rect:
                return cx, rect[1] - 4
        return cx, cy

    # ------------------------------------------------------------------ 取词条
    def _update_strip(self, frame: Frame | None) -> None:
        if frame is None or not frame.words:
            return
        lines = self._subtitle_lines(frame.words)
        if not lines:
            return
        text = "\n".join(" ".join(line) for line in lines)
        if text == self._pending_line:
            self._pending_count += 1
        else:
            self._pending_line = text
            self._pending_count = 1
        # 连续两帧一致才上屏，避免 OCR 抖动导致字幕乱跳
        if self._pending_count < 2 or text == self._strip_text:
            return
        self._strip_text = text
        self.strip.place_near(self._region)
        self.strip.set_line(lines)
        if not self.strip.visible and self.settings.get("mirror_strip", True):
            self.strip.show()
            self._dbg(f"strip shown at {self.strip.rect()}")
        self._dbg(f"strip line: {text!r}")

    @staticmethod
    def _subtitle_lines(words: list[Word]) -> list[list[str]]:
        """挑出"字幕块"：通常 1 行，长句会拆成 2 行。

        之前只取最宽的一行，双行字幕会被截掉半句 —— 这是"换行处理不好"的
        真正原因。这里按行宽排序，取最宽的一行；如果它下面（或上面）紧跟
        一行且宽度也够，就把两行一起显示。
        """
        rows: dict[int, list[Word]] = {}
        for w in words:
            rows.setdefault(w.line, []).append(w)
        if not rows:
            return []

        def width_of(ws: list[Word]) -> float:
            return max(w.x + w.w for w in ws) - min(w.x for w in ws)

        order = sorted(rows, key=lambda k: -width_of(rows[k]))
        best = order[0]
        widest = width_of(rows[best])

        # 找紧挨着的另一行（行号差 1），宽度不能太短，避免把 UI 文字拼进来
        partner = None
        for other in order[1:]:
            if abs(other - best) == 1 and width_of(rows[other]) >= widest * 0.35:
                partner = other
                break

        picked = sorted([best, partner] if partner is not None else [best])
        return [
            tidy_tokens([w.text for w in sorted(rows[idx], key=lambda w: w.x)])
            for idx in picked
        ]

    def toggle_strip(self) -> None:
        on = self.strip.toggle()
        self.settings["mirror_strip"] = on
        self.settings.save()
        self.bar.set_status("取词条: 开" if on else "取词条: 关")
        try:
            self.bar.strip_btn.configure(fg="#4ade80" if on else "#8d97a8")
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ 噪声过滤
    @staticmethod
    def _filter_noise(words: list[Word]) -> list[Word]:
        """扔掉明显是播放器 UI 的碎字（时间码、1080P 之类）。

        字幕字号通常明显大于控制条上的小字，按"比中位数矮太多"来筛。
        """
        if len(words) < 3:
            return words
        heights = sorted(w.h for w in words)
        median = heights[len(heights) // 2]
        if median <= 0:
            return words
        kept = [w for w in words if w.h >= median * 0.6]
        return kept if len(kept) >= 2 else words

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
