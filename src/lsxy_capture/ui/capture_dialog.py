"""Windows 游戏窗口直采对话框。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ..capture_win import capture_window, find_game_window, list_windows, save_png
from ..ui.settings import app_data_dir


class CaptureDialog(QDialog):
    captured = Signal(str, str)  # screen, path

    SCREENS = (
        ("profile", "名片 / 主界面"),
        ("equipment", "角色装备"),
        ("character", "角色详情"),
        ("bag", "奇波 / 灵子数量"),
        ("souls", "灵子背包"),
        ("chibos", "奇波小屋"),
        ("exploration", "探索"),
        ("gacha", "抽卡历史"),
    )

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("截取游戏窗口")
        self.resize(760, 320)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        tip = QLabel("先启动游戏并切换到对应页面，再点下面的按钮。截图为只读，不会操作游戏。")
        tip.setWordWrap(True)
        tip.setObjectName("Muted")
        layout.addWidget(tip)

        row = QHBoxLayout()
        self.windows = QComboBox()
        self.windows.setMinimumWidth(420)
        refresh = QPushButton("刷新窗口")
        refresh.setProperty("variant", "ghost")
        refresh.clicked.connect(self.reload)
        row.addWidget(self.windows, 1)
        row.addWidget(refresh)
        layout.addLayout(row)

        grid = QGridLayout()
        grid.setSpacing(8)
        for index, (screen, label) in enumerate(self.SCREENS):
            button = QPushButton(label)
            button.setProperty("variant", "ghost")
            button.clicked.connect(lambda _=False, s=screen: self._capture(s))
            grid.addWidget(button, index // 4, index % 4)
        layout.addLayout(grid)

        self.status = QLabel()
        self.status.setObjectName("Muted")
        layout.addWidget(self.status)
        layout.addStretch(1)

        close = QPushButton("关闭")
        close.setProperty("variant", "ghost")
        close.clicked.connect(self.close)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        self.reload()

    def reload(self) -> None:
        self.windows.clear()
        try:
            windows = list_windows()
        except Exception as error:  # noqa: BLE001
            self.status.setText(f"枚举窗口失败：{error}")
            return
        for window in windows:
            self.windows.addItem(f"{window.title}  ({window.width}x{window.height})", window)
        if not windows:
            self.status.setText("没有找到可见窗口，请先启动游戏。")
        elif find_game_window():
            self.status.setText("已发现游戏窗口（AzurPromilia）。")
        else:
            self.status.setText("未自动识别到游戏窗口，可在下拉框里手动选择。")

    def _capture(self, screen: str) -> None:
        window = self.windows.currentData()
        if window is None:
            window = find_game_window()
        if window is None:
            self.status.setText("未找到游戏窗口，请先启动游戏。")
            return
        try:
            image = capture_window(window)
        except Exception as error:  # noqa: BLE001
            self.status.setText(f"截图失败：{error}")
            return
        folder = app_data_dir() / "screens"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{screen}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        save_png(image, path)
        self.status.setText(f"已截图：{path}")
        self.captured.emit(screen, str(path))
