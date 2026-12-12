"""配置与缓存的持久化。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_NAME = "YuuTranslate"
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


def _default_config_path() -> Path:
    # 优先用仓库目录（便携），实在不可写再退回 LOCALAPPDATA
    candidate = ROOT / "settings.json"
    try:
        candidate.parent.mkdir(parents=True, exist_ok=True)
        with open(candidate, "a", encoding="utf-8"):
            pass
        return candidate
    except OSError:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
        base.mkdir(parents=True, exist_ok=True)
        return base / "settings.json"


DEFAULTS: dict[str, Any] = {
    "region": None,           # [x, y, w, h]，物理像素；None = 还没选
    "ocr_language": "en-US",
    "ocr_scale": 2.0,         # 识别前放大倍率
    "ocr_interval_ms": 180,
    "hover_ms": 550,          # 鼠标停在单词上多久弹释义
    "bubble_timeout_ms": 6000,
    "show_debug": False,
    "mirror_strip": True,     # 取词条：把当前台词搬到独立窗口，避免悬停时播放器弹控制条
    "strip_pos": None,        # 取词条位置 [x, y]；None = 自动贴在 OCR 区域上方
    "translator": {
        "chain": ["ecdict", "google_free"],   # 依次尝试
        "ecdict_path": "data/ecdict.db",
        "timeout": 4,
        "api": {
            "base_url": "",
            "api_key": "",
            "model": "",
        },
    },
    "hotkeys": {
        "pick": "ctrl+alt+q",     # 重新框选区域
        "toggle": "ctrl+alt+s",   # 暂停 / 继续识别
        "strip": "ctrl+alt+t",    # 取词条 开 / 关
        "quit": "ctrl+alt+x",     # 退出
    },
}


def _deep_merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or _default_config_path()
        self.data: dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        except (OSError, json.JSONDecodeError):
            raw = {}
        self.data = _deep_merge(DEFAULTS, raw if isinstance(raw, dict) else {})

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            tmp.replace(self.path)
        except OSError:
            pass

    # 便捷访问 -----------------------------------------------------------
    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.data[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    @property
    def region(self) -> tuple[int, int, int, int] | None:
        r = self.data.get("region")
        if not r or len(r) != 4:
            return None
        return tuple(int(v) for v in r)  # type: ignore[return-value]

    @region.setter
    def region(self, value: tuple[int, int, int, int] | None) -> None:
        self.data["region"] = list(value) if value else None
