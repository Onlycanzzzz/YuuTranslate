"""检查所有 .cmd/.bat 是不是 CRLF + 纯 ASCII。

cmd.exe 不认 LF 换行，也不认 UTF-8 中文（按 GBK 读），
任何一项不对，脚本都会被解析成一堆 "'tlocal' 不是内部或外部命令"。

    python tools/check_cmd_files.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def check(path: Path) -> list[str]:
    problems = []
    raw = path.read_bytes()
    text = raw.decode("ascii", "replace")
    if "\ufffd" in text:
        bad = sum(1 for b in raw if b > 127)
        problems.append(f"{bad} 个非 ASCII 字节（cmd 会按 GBK 解析成乱码）")
    if b"\n" in raw.replace(b"\r\n", b""):
        problems.append("存在裸 LF 换行（cmd 只认 CRLF）")
    return problems


def main() -> int:
    files = sorted(
        p for p in ROOT.rglob("*")
        if p.suffix.lower() in (".cmd", ".bat")
        and ".venv" not in p.parts
        and "build" not in p.parts
    )
    if not files:
        print("没有 .cmd/.bat 文件")
        return 0

    failed = 0
    for path in files:
        problems = check(path)
        if problems:
            failed += 1
            print(f"[xx] {path.relative_to(ROOT)}: " + "；".join(problems))
        else:
            print(f"[ok] {path.relative_to(ROOT)}")

    print(f"\n{len(files)} 个文件，{failed} 个有问题")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
