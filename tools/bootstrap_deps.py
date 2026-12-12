"""把依赖直接解包进 .venv/Lib/site-packages（不依赖 pip）。

为什么不用 pip：这台机器上 pip 解包要用临时目录、还会 chmod，
在某些受限环境里会被拒绝。wheel 本质就是 zip，自己下自己解最省事。
索引走镜像的 simple 页（不要用它的 /pypi/<name>/json，那是旧缓存）。

用法：
    python tools/bootstrap_deps.py            # 装到 .venv
    python tools/bootstrap_deps.py --check    # 只检查是否齐全
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / ".venv" / "Lib" / "site-packages"
CACHE = ROOT / ".pip-cache"

MIRRORS = [
    "https://pypi.tuna.tsinghua.edu.cn/simple",
    "https://mirrors.aliyun.com/pypi/simple",
    "https://pypi.org/simple",
]

PACKAGES = [
    "pillow",
    "mss",
    "typing-extensions",  # winrt-runtime 的依赖
    "winrt-runtime",
    "winrt-Windows.Foundation",
    "winrt-Windows.Foundation.Collections",
    "winrt-Windows.Globalization",
    "winrt-Windows.Graphics.Imaging",
    "winrt-Windows.Media.Ocr",
    "winrt-Windows.Storage.Streams",
]

# 只有打 exe 时才需要（--with-build）
BUILD_PACKAGES = [
    "pyinstaller",
    "pyinstaller-hooks-contrib",
    "altgraph",
    "packaging",
    "pefile",
    "pywin32-ctypes",
    "setuptools",
]

PY_TAG = f"cp{sys.version_info.major}{sys.version_info.minor}"


def version_key(v: str) -> tuple:
    """粗粒度版本比较，够用：4!10.0.28000.2957 这类 epoch 也能排。"""
    v = v.split("!")[-1]
    parts = []
    for chunk in re.split(r"[.\-_]", v):
        for piece in re.findall(r"\d+|[A-Za-z]+", chunk):
            parts.append((0, int(piece)) if piece.isdigit() else (1, piece))
    return tuple(parts)


def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "yuu-bootstrap"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


def _compatible(filename: str) -> bool:
    if not filename.endswith(".whl"):
        return False
    tags = filename[:-4].split("-")
    if len(tags) < 5:
        return False
    pyver, abi, plat = tags[-3], tags[-2], tags[-1]
    if plat not in ("any", "win_amd64"):
        return False
    if pyver in ("py3", "py2.py3") and abi == "none":
        return True
    if pyver == PY_TAG and abi in (PY_TAG, "abi3", "none"):
        return True
    return False


def pick_wheel(pkg: str) -> tuple[str, str]:
    """返回 (版本, 下载地址)。"""
    errors = []
    for mirror in MIRRORS:
        url = f"{mirror}/{pkg}/"
        try:
            html = _fetch(url)
        except Exception as exc:
            errors.append(f"{mirror}: {exc}")
            continue

        found: list[tuple[tuple, str, str]] = []
        for href in re.findall(r'href="([^"#]+\.whl)(?:#[^"]*)?"', html):
            filename = href.rsplit("/", 1)[-1]
            if not _compatible(filename):
                continue
            bits = filename.split("-")
            version = bits[1] if len(bits) > 2 else "0"
            full = urllib.parse.urljoin(url, href)
            found.append((version_key(version), version, full))

        if not found:
            errors.append(f"{mirror}: 没有适配 {PY_TAG}/win_amd64 的 wheel")
            continue

        found.sort(key=lambda t: t[0], reverse=True)
        _key, version, link = found[0]
        return version, link

    raise RuntimeError(f"{pkg}: " + "; ".join(errors))


def download(url: str, dest: Path) -> Path:
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "yuu-bootstrap"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as fh:
        while chunk := resp.read(1 << 16):
            fh.write(chunk)
    return dest


def install_wheel(whl: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(whl) as zf:
        for member in zf.namelist():
            if member.endswith("/"):
                continue
            out = target / member
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, open(out, "wb") as dst:
                dst.write(src.read())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--with-build", action="store_true", help="额外装 PyInstaller（打 exe 用）")
    args = ap.parse_args()

    if args.check:
        sys.path.insert(0, str(TARGET))
        missing = []
        for mod, pkg in [("PIL", "pillow"), ("mss", "mss"), ("winrt", "winrt-runtime")]:
            try:
                __import__(mod)
            except ImportError:
                missing.append(pkg)
        print("缺依赖: " + ", ".join(missing) if missing else "依赖齐全")
        return 1 if missing else 0

    packages = PACKAGES + (BUILD_PACKAGES if args.with_build else [])
    failures = []
    for pkg in packages:
        try:
            version, url = pick_wheel(pkg)
            whl = download(url, CACHE / Path(urllib.parse.urlparse(url).path).name)
            install_wheel(whl, TARGET)
            print(f"  [ok] {pkg} {version}")
        except Exception as exc:
            failures.append(f"{pkg}: {exc}")
            print(f"  [xx] {pkg}: {exc}")

    if failures:
        print("\n有包没装成功：")
        for f in failures:
            print("  -", f)
        return 1
    print("\n完成。直接 python main.py 即可。")
    if args.with_build:
        print("打 exe: .venv\\Scripts\\pyinstaller.exe --noconfirm YuuTranslate.spec")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
