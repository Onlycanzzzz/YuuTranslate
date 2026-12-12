"""命令行入口。

    python main.py                 # 正常启动（首次会让你框选区域）
    python main.py --debug         # 控制条上额外显示命中/释义
    python main.py --region 100,900,1200,120
    python main.py --ocr-test      # 只对已保存区域做一次 OCR 并打印，排查用
"""

from __future__ import annotations

import argparse
import sys

from yuu import winapi
from yuu.store import Settings


def _parse_region(text: str) -> tuple[int, int, int, int]:
    parts = [int(p) for p in text.replace(" ", "").split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("区域格式应为 x,y,w,h")
    return parts[0], parts[1], parts[2], parts[3]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser("YuuTranslate")
    p.add_argument("--region", type=_parse_region, help="x,y,w,h（物理像素）")
    p.add_argument("--hover-ms", type=int, help="悬停多久弹出释义")
    p.add_argument("--no-strip", action="store_true", help="关掉取词条，只在原画面上悬停")
    p.add_argument("--debug", action="store_true", help="调试信息")
    p.add_argument("--ocr-test", action="store_true", help="只跑一次 OCR 并打印")
    args = p.parse_args(argv)

    winapi.ensure_dpi_aware()
    settings = Settings()

    if args.region:
        settings.region = args.region
        settings.save()
    if args.hover_ms:
        settings["hover_ms"] = args.hover_ms
    if args.debug:
        settings["show_debug"] = True
    if args.no_strip:
        settings["mirror_strip"] = False

    if args.ocr_test:
        return _ocr_test(settings)

    from yuu.app import App

    App(settings, debug=args.debug).run()
    return 0


def _ocr_test(settings: Settings) -> int:
    region = settings.region
    if not region:
        _out("还没有区域，先运行一次主程序框选，或用 --region x,y,w,h 指定")
        return 2

    from yuu.capture import ScreenCapture
    from yuu.ocr import Recognizer, available_languages
    from yuu.paths import DATA_DIR

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    _out(f"可用 OCR 语言: {available_languages() or '（无）'}")
    rec = Recognizer(settings.get("ocr_language", "en-US"), float(settings.get("ocr_scale", 2.0)))
    img = ScreenCapture().grab(region)
    img.save(DATA_DIR / "_last_capture.png")
    words = rec.recognize(img)
    lines: dict[int, list[str]] = {}
    for w in words:
        lines.setdefault(w.line, []).append(w.text)
    _out(f"区域 {region} 识别到 {len(words)} 个词：")
    for idx in sorted(lines):
        _out("  L%d: %s" % (idx, " ".join(lines[idx])))
    _out(f"原图已存到 {DATA_DIR / '_last_capture.png'}")
    return 0


def _out(text: str) -> None:
    """同时写控制台和 data/ocr_test.txt —— 打包成无控制台 exe 后还能查结果。"""
    from yuu.paths import DATA_DIR

    if sys.stdout is not None:
        try:
            print(text)
        except UnicodeEncodeError:
            # 英文版 Windows 的控制台是 cp1252，中文打不出来但不该让程序崩
            try:
                print(text.encode("ascii", "replace").decode("ascii"))
            except Exception:
                pass
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(DATA_DIR / "ocr_test.txt", "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    except OSError:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
