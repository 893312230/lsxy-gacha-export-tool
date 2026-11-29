"""桌面客户端入口（PyInstaller 使用这个文件）。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lsxy_capture.ui.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
