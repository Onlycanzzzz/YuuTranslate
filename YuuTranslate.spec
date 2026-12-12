# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。

两个坑，都在这份 spec 里处理了：

1. winrt 的 `.pywinrt` 表文件是**运行时按路径读盘**的
   （winrt/runtime/_internals.py: `Path(spec.origin).parent / "_table.pywinrt"`），
   所以模块必须以真实文件存在（noarchive=True），表文件要放到对应包目录旁边。

2. 配置/词典必须落在 exe 旁边，不能跟着 __file__ 走
   —— 见 yuu/paths.py。
"""

import glob
import os

import winrt
from PyInstaller.utils.hooks import collect_dynamic_libs

CONSOLE = os.environ.get("YUU_CONSOLE") == "1"
ONEDIR = os.environ.get("YUU_ONEDIR") == "1"   # 调试用：不打成单文件

WINRT_MODULES = [
    "winrt.windows.media.ocr",
    "winrt.windows.globalization",
    "winrt.windows.graphics.imaging",
    "winrt.windows.storage.streams",
    "winrt.windows.foundation",
    "winrt.windows.foundation.collections",
]


def _winrt_assets():
    """收集 winrt 的 .pywinrt 表文件与原生扩展。"""
    datas, binaries = [], []
    for base in winrt.__path__:
        site_packages = os.path.dirname(base)
        # 表文件：保持 winrt/... 的相对路径
        for path in glob.glob(os.path.join(base, "**", "*.pywinrt"), recursive=True):
            rel_dir = os.path.dirname(os.path.relpath(path, site_packages))
            datas.append((path, rel_dir))
        # 原生扩展 _winrt.cp3xx-win_amd64.pyd
        for path in glob.glob(os.path.join(base, "_winrt*.pyd")):
            binaries.append((path, "winrt"))
    return datas, binaries


winrt_datas, winrt_binaries = _winrt_assets()
extra_binaries = collect_dynamic_libs("winrt")

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=winrt_binaries + extra_binaries,
    datas=winrt_datas + [
        ("assets/logo.png", "assets"),
        ("assets/logo.ico", "assets"),
    ],
    hiddenimports=WINRT_MODULES + ["winrt._winrt", "winrt.system", "winrt.runtime"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "numpy", "pandas", "matplotlib", "scipy", "PIL.ImageQt",
        "tkinter.test", "test", "unittest", "pydoc_data",
    ],
    noarchive=True,   # winrt 需要在磁盘上找到同目录的 _table.pywinrt
    optimize=0,
)

pyz = PYZ(a.pure)

if ONEDIR:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="YuuTranslate",
        debug=False,
        strip=False,
        upx=False,
        console=CONSOLE,
        icon="assets/logo.ico",
    )
    coll = COLLECT(
        exe, a.binaries, a.datas,
        name="YuuTranslate",
        strip=False,
        upx=False,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="YuuTranslate",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        runtime_tmpdir=None,
        console=CONSOLE,
        disable_windowed_traceback=False,
        icon="assets/logo.ico",
    )
