"""用一段录屏评测 OCR：抽帧 → 裁字幕带 → 识别 → 出对照图。

比合成图靠谱得多，改动预处理之后跑一遍就知道有没有退步。

    python tools/eval_video.py --video "E:\\Bilibili\\xxx.mkv" --count 10
    python tools/eval_video.py --video xxx.mkv --band 300,715,1210,895

参数：
    --video   视频路径
    --band    字幕带 left,top,right,bottom（不填就取画面下方 1/6）
    --count   抽几帧（默认 10）
    --scale   固定倍率；不填 = 自动
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from yuu.ocr import Recognizer, median_height  # noqa: E402


def grab(video: Path, t: float, out: Path) -> Image.Image:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t}", "-i", str(video),
         "-frames:v", "1", str(out)],
        check=True,
    )
    return Image.open(out).convert("RGB")


def duration(video: Path) -> float:
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(video)],
        capture_output=True, text=True,
    )
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--band", default="")
    ap.add_argument("--count", type=int, default=10)
    ap.add_argument("--scale", type=float, default=0)
    ap.add_argument("--out", default="data/_eval_sheet.png")
    args = ap.parse_args()

    video = Path(args.video)
    if not video.is_file():
        print(f"找不到视频：{video}")
        return 2

    work = ROOT / "data" / "frames"
    work.mkdir(parents=True, exist_ok=True)
    total = duration(video)
    if total <= 0:
        print("读不出时长")
        return 2

    # 先抽一帧定带子
    first = grab(video, total * 0.5, work / "eval_0.png")
    if args.band:
        left, top, right, bottom = (int(v) for v in args.band.split(","))
    else:
        left, right = 0, first.width
        top = int(first.height * 5 / 6)
        bottom = first.height
    band = (left, top, right, bottom)
    print(f"视频 {total:.1f}s  {first.width}x{first.height}  字幕带 {band}")

    rec = Recognizer("en-US", args.scale)
    rows = []
    for i in range(args.count):
        t = total * (i + 0.5) / args.count
        img = grab(video, t, work / f"eval_{i}.png").crop(band)
        t0 = time.perf_counter()
        words = rec.recognize(img)
        ms = (time.perf_counter() - t0) * 1000

        lines: dict[int, list] = {}
        for w in words:
            lines.setdefault(w.line, []).append(w)
        text = " / ".join(
            " ".join(w.text for w in sorted(lines[k], key=lambda w: w.x))
            for k in sorted(lines)
        ) or "（无字幕）"
        rows.append((t, text, ms, median_height(words), img))
        print(f"  {t:6.1f}s {ms:5.0f}ms 字高{median_height(words):4.0f}  {text}")

    # 对照图
    w = band[2] - band[0]
    h = band[3] - band[1]
    font_path = "C:/Windows/Fonts/consola.ttf"
    try:
        font = ImageFont.truetype(font_path, 22)
    except OSError:
        font = ImageFont.load_default()

    sheet = Image.new("RGB", (w + 130, (h + 10) * len(rows)), (16, 16, 20))
    d = ImageDraw.Draw(sheet)
    for i, (t, text, ms, hh, img) in enumerate(rows):
        y = i * (h + 10)
        d.text((8, y + h // 2 - 12), f"{t:5.0f}s", font=font, fill=(255, 220, 120))
        sheet.paste(img, (130, y))
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print(f"\n对照图：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
