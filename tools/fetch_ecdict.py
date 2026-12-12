"""下载离线词典 ECDICT（skywind3000/ECDICT，约 77 万词条）。

    python tools/fetch_ecdict.py

产物：data/ecdict.db（SQLite，约 100+ MB，已在 .gitignore 中）
"""

from __future__ import annotations

import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = ROOT / ".pip-cache"

URLS = [
    "https://github.com/skywind3000/ECDICT/releases/download/1.0.28/ecdict-sqlite-28.zip",
    "https://ghproxy.net/https://github.com/skywind3000/ECDICT/releases/download/1.0.28/ecdict-sqlite-28.zip",
    "https://mirror.ghproxy.com/https://github.com/skywind3000/ECDICT/releases/download/1.0.28/ecdict-sqlite-28.zip",
]


def human(n: int) -> str:
    return f"{n / 1024 / 1024:.1f} MB"


def download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with open(dest, "wb") as fh:
            while chunk := resp.read(1 << 18):
                fh.write(chunk)
                done += len(chunk)
                if total:
                    pct = done * 100 // total
                    print(f"\r  下载中 {pct:3d}%  {human(done)} / {human(total)}", end="")
        print()
    return dest


def main() -> int:
    out = DATA / "ecdict.db"
    if out.is_file() and out.stat().st_size > 1_000_000:
        print(f"已存在：{out} ({human(out.stat().st_size)})，跳过。")
        return 0

    last_error: Exception | None = None
    for url in URLS:
        try:
            print(f"从 {url.split('/')[2]} 下载…")
            zip_path = download(url, CACHE / "ecdict-sqlite-28.zip")
            break
        except Exception as exc:
            last_error = exc
            print(f"  失败：{exc}")
    else:
        print(f"全部源都失败：{last_error}", file=sys.stderr)
        return 1

    print("解压…")
    DATA.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith(".db")]
        if not names:
            print(f"压缩包结构异常：{zf.namelist()[:5]}", file=sys.stderr)
            return 1
        member = names[0]
        with zf.open(member) as src, open(out, "wb") as dst:
            while chunk := src.read(1 << 20):
                dst.write(chunk)

    print(f"完成：{out} ({human(out.stat().st_size)})")

    # 原始库 800MB+，大部分是 detail 之类的富字段；查词用不到，瘦身一下
    fmt_db = DATA / "ecdict-full.db"
    if out.stat().st_size > 300_000_000:
        print("瘦身中（只保留查词需要的列）…")
        if fmt_db.exists():
            fmt_db.unlink()
        out.replace(fmt_db)
        _slim(fmt_db, out)
        fmt_db.unlink()
        try:
            zip_path.unlink()  # 压缩包也用不上了，省 200MB
        except OSError:
            pass
        print(f"瘦身结果：{out} ({human(out.stat().st_size)})")

    # 冒烟测试
    import sqlite3

    db = sqlite3.connect(out)
    row = db.execute(
        "SELECT word, translation FROM stardict WHERE sw = 'understand' LIMIT 1"
    ).fetchone()
    print("抽查 understand ->", row[1].replace("\n", " | ") if row else "查不到！")
    return 0


def _slim(src: Path, dst: Path) -> None:
    """只保留 word / sw / phonetic / translation / definition / frq 六列。"""
    import sqlite3

    db = sqlite3.connect(dst)
    db.execute("ATTACH DATABASE ? AS src", (str(src),))
    db.execute(
        "CREATE TABLE stardict ("
        " word TEXT NOT NULL, sw TEXT NOT NULL, phonetic TEXT,"
        " translation TEXT, definition TEXT, frq INTEGER)"
    )
    db.execute(
        "INSERT INTO stardict SELECT word, sw, phonetic, translation, definition, frq"
        " FROM src.stardict"
    )
    db.commit()
    db.execute("CREATE INDEX idx_sw ON stardict(sw)")
    db.commit()
    db.execute("VACUUM")
    db.execute("DETACH DATABASE src")
    db.close()


if __name__ == "__main__":
    raise SystemExit(main())
