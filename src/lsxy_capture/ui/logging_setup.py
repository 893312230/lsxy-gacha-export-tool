"""日志：写入本地文件，窗口模式也能排查启动/识别问题。"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from .settings import app_local_dir


def setup_logging(level: int = logging.INFO) -> None:
    log_dir = app_local_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "app.log", maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(handler)
    # 第三方库的 INFO 日志不写入文件。
    for name in ("onnxocr", "onnxruntime", "PIL", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)
