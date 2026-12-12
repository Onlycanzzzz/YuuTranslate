"""端到端自检：假字幕窗口 → OCR 定位单词 → 模拟悬停 → 截图。

    python tools/e2e_check.py

截图存到 data/_e2e.png。用 YUU_TEST_CURSOR 假装鼠标停在某个词上，
不会真的动你的鼠标。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
if not Path(PY).is_file():
    PY = sys.executable

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".venv" / "Lib" / "site-packages"))

REGION = (260, 420, 1100, 170)


def pic(region=None):
    from yuu.capture import ScreenCapture

    return ScreenCapture().grab(region or (0, 0, 1920, 1080))


def _clear_saved_strip_pos() -> None:
    import json

    cfg = ROOT / "settings.json"
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if data.get("strip_pos") is not None:
        data["strip_pos"] = None
        try:
            cfg.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass


def main() -> int:
    from yuu.ocr import Recognizer

    (ROOT / "data").mkdir(exist_ok=True)

    # 上一次测试留下的取词条位置会让它停在奇怪的地方，先清掉
    _clear_saved_strip_pos()

    demo = subprocess.Popen(
        [PY, str(ROOT / "tools" / "demo_window.py")],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
    )
    print("演示窗口已启动，等 2s…")
    time.sleep(2.0)

    img = pic(REGION)
    img.save(ROOT / "data" / "_e2e_before.png")
    words = Recognizer("en-US", 0).recognize(img)
    if not words:
        print("❌ 演示窗口里没识别到文字（窗口可能没在前台）")
        demo.kill()
        return 1

    target = max(words, key=lambda w: len(w.text))
    cx = REGION[0] + int(target.cx)
    cy = REGION[1] + int(target.cy)
    print(f"识别到 {len(words)} 词；悬停目标: {target.text!r} @ ({cx},{cy})")

    env = os.environ.copy()
    env["YUU_TEST_CURSOR"] = f"{cx},{cy}"
    env["PYTHONIOENCODING"] = "utf-8"

    app = subprocess.Popen(
        [PY, str(ROOT / "main.py"), "--region", ",".join(map(str, REGION)), "--debug"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    print("YuuTranslate 已启动，等 4s 让它识别并弹气泡…")
    time.sleep(4.0)
    shot = pic()
    out = ROOT / "data" / "_e2e.png"
    shot.save(out)
    print(f"截图: {out}")

    time.sleep(0.5)
    app.kill()
    demo.kill()
    try:
        log = app.stdout.read().decode("utf-8", "replace") if app.stdout else ""
    except Exception:
        log = ""
    if log.strip():
        print("--- 程序输出 ---")
        print(log[-2000:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
