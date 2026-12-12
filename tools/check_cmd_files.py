"""检查所有 .cmd/.bat 是不是 CRLF + 纯 ASCII。

cmd.exe 不认 LF 换行，也不认 UTF-8 中文（按 GBK 读），
任何一项不对，脚本都会被解析成一堆 "'tlocal' 不是内部或外部命令"。

    python tools/check_cmd_files.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# CI（Windows runner）的 stdout 是 cp1252，打印中文会 UnicodeEncodeError。
# 这里保持原有编码，只把编码不了的字符换成 '?'，不让检查脚本自己崩掉。
if sys.stdout is not None:
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent


def check(path: Path) -> list[str]:
    problems = []
    raw = path.read_bytes()
    text = raw.decode("ascii", "replace")
    if "\ufffd" in text:
        bad = sum(1 for b in raw if b > 127)
        problems.append(
            f"{bad} non-ASCII byte(s): cmd.exe reads it as ANSI and will garble it"
        )
    if b"\n" in raw.replace(b"\r\n", b""):
        problems.append("bare LF line ending: cmd.exe requires CRLF")
    return problems


def main() -> int:
    files = sorted(
        p for p in ROOT.rglob("*")
        if p.suffix.lower() in (".cmd", ".bat")
        and ".venv" not in p.parts
        and "build" not in p.parts
    )
    if not files:
        print("no .cmd/.bat files found")
        return 0

    failed = 0
    for path in files:
        problems = check(path)
        if problems:
            failed += 1
            print(f"[xx] {path.relative_to(ROOT)}: " + "; ".join(problems))
        else:
            print(f"[ok] {path.relative_to(ROOT)}")

    print(f"\n{len(files)} file(s) checked, {failed} broken")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
