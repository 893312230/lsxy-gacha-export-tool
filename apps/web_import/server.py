"""Web 导入页启动入口：手机上传截图或 PC 直接截游戏窗口 → 解析 → 导入 JSON。

只读屏幕/玩家上传的图片；不接触游戏进程、协议。

启动::

    python apps/web_import/server.py --host 0.0.0.0 --port 8765
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lsxy_capture.webapp import app, run  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="星原工坊截图导入 Web 服务")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    run(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
