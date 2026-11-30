"""离屏渲染界面截图，便于文档/自检。

用法::

    QT_QPA_PLATFORM=offscreen python tools/ui_shot.py --draft out/auto_runs/characters/draft.json
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from lsxy_capture.ui.main_window import MainWindow  # noqa: E402
from lsxy_capture.ui.settings import Settings  # noqa: E402
from lsxy_capture.ui.theme import apply_theme  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--draft", default="")
    parser.add_argument("--out", default="out/ui_shots")
    parser.add_argument("--uid", default="")
    parser.add_argument("--nickname", default="")
    parser.add_argument("--size", default="1280x820", help="窗口尺寸，如 1080x680 / 1920x1080")
    args = parser.parse_args()

    app = QApplication([])
    apply_theme(app)
    window = MainWindow(Settings(restore_draft=False))
    try:
        width, height = [int(part) for part in args.size.lower().split("x")]
    except ValueError:
        width, height = 1280, 820
    window.resize(width, height)
    if args.draft and Path(args.draft).is_file():
        window.state.load_draft(args.draft)
    if args.uid:
        window.state.set_profile(uid=args.uid, nickname=args.nickname or None)
    window.refresh_all()
    window.show()
    app.processEvents()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    shots = ["overview", "collect", "data", "export"]
    for key in shots:
        window.go_page(key)
        for _ in range(4):
            app.processEvents()
        window.repaint()
        path = out / f"{key}.png"
        window.grab().save(str(path))
        print(path)
    # 我的数据各分页
    for tab in window.subpages:
        window.go_page(tab)
        for _ in range(4):
            app.processEvents()
        window.repaint()
        path = out / f"data_{tab}.png"
        window.grab().save(str(path))
        print(path)
    window.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
