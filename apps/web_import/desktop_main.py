"""兼容入口：旧版桌面启动器现在直接启动 PySide6 客户端。

历史行为（tkinter + 浏览器）已由 ``lsxy_capture.ui.app`` 取代；
手机上传功能在客户端「采集 → 手机上传…」里。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lsxy_capture.ui.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
