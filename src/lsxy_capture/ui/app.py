"""客户端启动入口：QApplication + 单实例 + 主题。"""

from __future__ import annotations

import logging
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if not getattr(sys, "frozen", False) and str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

log = logging.getLogger(__name__)


def _prepare_environment() -> None:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def _self_test() -> int:
    """打包产物体检：画一张含名片/卡池/角色详情的图，跑一遍 OCR 与解析。"""
    import json

    from lsxy_capture.ocr import ocr_image
    from lsxy_capture.screens.character import parse_character_detail
    from lsxy_capture.service import dictionaries
    from lsxy_capture.ui.settings import app_data_dir

    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1000, 500), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 44)
        small = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 22)
    except Exception:
        font = small = ImageFont.load_default()
    draw.text((30, 40), "UID:10000000001", fill="black", font=font)
    draw.text((30, 130), "焰境之灵 桃笺为契", fill="black", font=font)
    # 右侧模拟角色详情面板（名称/等级/技能），用于验证新解析器随包可用。
    draw.text((780, 105), "忒拉拉", fill="black", font=font)
    draw.text((700, 165), "12", fill="black", font=font)
    draw.text((860, 172), "EXP", fill="black", font=small)
    draw.text((715, 210), "临阶度", fill="black", font=small)
    for index in range(5):
        draw.text((690 + index * 58, 350 + (index % 2) * 40), "Lv.1", fill="black", font=small)

    boxes = ocr_image(image)
    text = " ".join(box.get("text", "") for box in boxes)
    character = parse_character_detail(ocr_image(image, screen="character"), dictionaries())
    report = {
        "boxes": len(boxes),
        "text": text,
        "uid": "10000000001" in text,
        "pool": "桃笺为契" in text,
        "character": character.name,
        "level": character.level,
        "skills": character.skill_levels,
    }
    report["ok"] = bool(
        report["uid"]
        and report["pool"]
        and character.name == "忒拉拉"
        and character.level == 12
        and len(character.skill_levels) == 5
    )
    path = app_data_dir() / "self-test.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    _prepare_environment()
    args = argv if argv is not None else sys.argv
    if "--self-test" in args:
        return _self_test()

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox

    from lsxy_capture.ui.logging_setup import setup_logging
    from lsxy_capture.ui.main_window import MainWindow
    from lsxy_capture.ui.settings import APP_NAME, app_data_dir
    from lsxy_capture.ui.theme import apply_theme

    setup_logging()
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("XingyuanGongfang")
    apply_theme(app)

    lock = None
    if "--no-lock" not in args:
        # 以管理员重启时新进程带 --no-lock，避免旧进程尚未退出导致单实例锁冲突。
        lock = QLockFile(str(app_data_dir() / "app.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(200):
            QMessageBox.information(None, APP_NAME, "程序已经在运行。\n请查看任务栏中的窗口。")
            return 0

    def _excepthook(exc_type, exc, tb) -> None:
        log.error("未捕获异常: %s", "".join(traceback.format_exception(exc_type, exc, tb)))
        QMessageBox.critical(None, APP_NAME, f"程序遇到问题：{exc}\n\n日志：{app_data_dir()}\\logs\\app.log")

    sys.excepthook = _excepthook

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
