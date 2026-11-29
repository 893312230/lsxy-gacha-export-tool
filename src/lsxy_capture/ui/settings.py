"""客户端配置与路径。"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_NAME = "蓝色星原抽卡记录导出小工具"
APP_ID = "XingyuanGachaExport"
APP_VERSION = "0.5.0"
DEFAULT_NICKNAME = "星临者"
DEFAULT_RELAY = "https://relay.xgbd.com.cn"
MINIPROGRAM_NAME = "星原工坊"


def app_data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def app_local_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    path = Path(base) / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def asset_path(name: str) -> Path:
    """开发态从仓库 assets/ 读，冻结态从 _MEIPASS 读。"""
    import sys

    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "assets" / name
    return Path(__file__).resolve().parents[2] / "assets" / name


@dataclass
class Settings:
    relay_url: str = DEFAULT_RELAY
    relay_token: str = ""
    ocr_engine: str = "onnxocr"
    default_nickname: str = DEFAULT_NICKNAME
    last_dir: str = ""
    phone_port: int = 8866
    restore_draft: bool = True
    ocr_crops: bool = True

    @classmethod
    def load(cls) -> "Settings":
        path = app_data_dir() / "settings.json"
        if not path.is_file():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return cls()
        known = {field_name for field_name in cls.__dataclass_fields__}
        return cls(**{key: value for key, value in data.items() if key in known})

    def save(self) -> None:
        path = app_data_dir() / "settings.json"
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")


@dataclass
class Runtime:
    """运行期统计（不落盘）。"""

    warnings: list[str] = field(default_factory=list)
