"""自动采集对话框：屏幕监听 + 游戏内自动翻阅。

安全边界：只截取窗口、发送普通鼠标点击；不读内存、不注入、不修改游戏文件。
自动翻阅坐标按 1616×939 参考布局缩放，每一步都会重新 OCR 校验页面。
"""

from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from ..auto import (
    CHANGE_THRESHOLD,
    CHIBO_GRID,
    CHARACTER_AVATARS,
    CHARACTER_DETAIL_TAB,
    CHARACTER_EQUIP_TAB,
    POLL_SECONDS,
    SOUL_GRID,
    STABLE_SECONDS,
    frame_signature,
    scaled_points,
    signature_diff,
)
from ..capture_win import click_at, capture_window, find_game_window, list_windows, save_png
from ..service import auto_parse_image
from .settings import app_data_dir

MODES = (
    ("watch", "屏幕监听（自动截图，推荐）"),
    ("characters", "自动翻阅角色列表（先停在角色详情页）"),
    ("souls", "自动翻阅灵子（先停在背包灵子页）"),
    ("chibos", "自动翻阅奇波（先停在奇波小屋）"),
)


class AutoSignals(QObject):
    captured = Signal(str, str, object, object, list)
    status = Signal(str)
    finished = Signal(int)
    failed = Signal(str)


class _BaseTask(QRunnable):
    def __init__(self, window, out_dir: Path) -> None:
        super().__init__()
        self.window = window
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.signals = AutoSignals()
        self._cancel = False
        self.count = 0

    def cancel(self) -> None:
        self._cancel = True

    def _sleep(self, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self._cancel:
                return False
            time.sleep(0.05)
        return not self._cancel

    def _save(self, image: Any, tag: str) -> Path:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        return save_png(image, self.out_dir / f"{tag}_{stamp}.png")

    def _capture_parse(self, tag: str, character_name: str | None = None):
        image = capture_window(self.window)
        path = self._save(image, tag)
        return auto_parse_image(path, character_name=character_name)

    def _emit(self, item) -> bool:
        if not item.screen:
            return False
        self.signals.captured.emit(item.path, item.screen, item.result, item.boxes, list(item.warnings))
        self.count += 1
        return True


class AutoCaptureTask(_BaseTask):
    """盯住游戏窗口，画面稳定后自动截图、识别、去重。"""

    def run(self) -> None:
        self.signals.status.emit("屏幕监听已启动：现在正常翻游戏页面即可，工具会自动截图识别。")
        last_sig: bytes | None = None
        pending_sig: bytes | None = None
        pending_since = 0.0
        processed: set[bytes] = set()
        try:
            while not self._cancel:
                image = capture_window(self.window)
                signature = frame_signature(image)
                now = time.monotonic()
                if last_sig is None:
                    pending_sig = signature
                    pending_since = now
                elif signature_diff(signature, last_sig) > CHANGE_THRESHOLD:
                    pending_sig = signature
                    pending_since = now
                last_sig = signature

                if (
                    pending_sig is not None
                    and pending_since
                    and now - pending_since >= STABLE_SECONDS
                    and pending_sig not in processed
                ):
                    pending_since = 0.0
                    processed.add(pending_sig)
                    if len(processed) > 80:
                        processed.clear()
                    path = self._save(image, "watch")
                    item = auto_parse_image(path)
                    if item.screen:
                        self._emit(item)
                        self.signals.status.emit(
                            f"已采集 {datetime.now().strftime('%H:%M:%S')} · {_describe(item)}"
                        )
                    else:
                        self.signals.status.emit("画面稳定但未识别出采集页面，已跳过。")
                if not self._sleep(POLL_SECONDS):
                    break
            self.signals.finished.emit(self.count)
        except Exception as error:  # noqa: BLE001
            self.signals.failed.emit(f"屏幕监听失败：{error}")


class AutoSequenceTask(_BaseTask):
    """自动点击角色头像/灵子格/奇波格，并逐页采集。"""

    def __init__(self, window, out_dir: Path, mode: str) -> None:
        super().__init__(window, out_dir)
        self.mode = mode

    def run(self) -> None:
        try:
            if self.mode == "characters":
                self._characters()
            elif self.mode == "souls":
                self._grid(SOUL_GRID, "souls", "灵子", "souls")
            elif self.mode == "chibos":
                self._grid(CHIBO_GRID, "chibos", "奇波", "chibos")
            self.signals.finished.emit(self.count)
        except Exception as error:  # noqa: BLE001
            self.signals.failed.emit(f"自动翻阅失败：{error}")

    # ---- 角色列表 ----
    def _characters(self) -> None:
        first = self._capture_parse("anchor")
        if first.screen != "character":
            self.signals.failed.emit("当前不是角色详情页。请先在游戏里打开「角色」并通过左侧头像进入任一角色详情，再启动。")
            return
        self.signals.status.emit("检测到角色详情页，开始逐个翻阅当前可见的 7 个角色。")
        last_name: str | None = None
        repeats = 0
        width, height = self.window.width, self.window.height
        points = scaled_points(CHARACTER_AVATARS, width, height)
        for index, (x, y) in enumerate(points):
            if self._cancel:
                break
            click_at(self.window, x, y)
            if not self._sleep(1.0):
                break
            detail = self._capture_parse("character")
            if detail.screen != "character":
                self.signals.status.emit(f"第 {index + 1} 个头像未进入角色详情，跳过。")
                continue
            characters = detail.result.get("characters") or []
            entry = characters[0] if characters else {}
            name = str(entry.get("name") or "未识别")
            bid = str(entry.get("bid") or "")
            if index == 0 and not bid:
                # 左栏第一位固定是主角，OCR 识别的是自定义名字。
                bid = "199001"
                entry["bid"] = bid
                entry["name"] = name
            if name == last_name:
                repeats += 1
                if repeats >= 2:
                    self.signals.status.emit("连续两个头像识别到同一角色，可能已到列表末尾或点击被权限拦截。")
                    break
            else:
                repeats = 0
                last_name = name
            self._emit(detail)

            click_at(self.window, CHARACTER_EQUIP_TAB[0] * width, CHARACTER_EQUIP_TAB[1] * height)
            if not self._sleep(0.9):
                break
            equipment = self._capture_parse("equipment", character_name=name)
            if equipment.screen == "equipment":
                rows = equipment.result.get("characters") or []
                if rows and not rows[0].get("bid") and bid:
                    rows[0]["bid"] = bid
                self._emit(equipment)
            click_at(self.window, CHARACTER_DETAIL_TAB[0] * width, CHARACTER_DETAIL_TAB[1] * height)
            if not self._sleep(0.6):
                break
        self.signals.status.emit("角色列表翻阅结束。若账号还有更多角色，请滚动左栏后再运行一次。")

    # ---- 网格列表 ----
    def _grid(
        self,
        grid: tuple[tuple[float, float], ...],
        expected_screen: str,
        label: str,
        result_key: str,
    ) -> None:
        first = self._capture_parse("anchor")
        if first.screen != expected_screen:
            self.signals.failed.emit(f"当前页面不是{label}页。请先打开对应页面（{label}背包/奇波小屋）再启动。")
            return
        self._emit(first)
        self.signals.status.emit(f"检测到{label}页，开始逐个点击可见格子。")
        width, height = self.window.width, self.window.height
        points = scaled_points(grid, width, height)
        empty_streak = 0
        for index, (x, y) in enumerate(points):
            if self._cancel:
                break
            click_at(self.window, x, y)
            if not self._sleep(0.7):
                break
            item = self._capture_parse(label)
            rows = item.result.get(result_key) or []
            if item.screen == expected_screen and rows:
                empty_streak = 0
                self._emit(item)
            else:
                empty_streak += 1
                if label == "灵子" and empty_streak >= 8 and self.count > 0:
                    self.signals.status.emit("连续空格，灵子格已扫描完。")
                    break
            if index % 9 == 8:
                self.signals.status.emit(f"{label}已扫描 {index + 1}/{len(points)} 格。")
        self.signals.status.emit(f"{label}格扫描结束。")


def _describe(item) -> str:
    result = item.result or {}
    parts: list[str] = []
    characters = result.get("characters") or []
    if characters:
        name = characters[0].get("name") or characters[0].get("bid") or ""
        if name:
            parts.append(f"角色 {name}")
    souls = result.get("souls") or []
    if souls:
        parts.append(f"灵子 {souls[0].get('name') or souls[0].get('id') or ''}")
    chibos = result.get("chibos") or []
    if chibos:
        parts.append(f"奇波 {chibos[0].get('name') or chibos[0].get('configId') or ''}")
    records = result.get("records") or []
    if records:
        parts.append(f"抽卡 {len(records)} 条")
    if result.get("counts"):
        parts.append("数量")
    if result.get("profile"):
        parts.append("名片")
    if result.get("exploration"):
        parts.append("探索")
    return " / ".join(parts) or item.screen


class AutoDialog(QDialog):
    captured = Signal(str, str, object, object, list)
    completed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("自动采集")
        self.resize(720, 520)
        self._task: _BaseTask | None = None
        self._pool = QThreadPool(self)

        layout = QVBoxLayout(self)
        tip = QLabel(
            "屏幕监听：启动后正常翻游戏页面即可，工具会自动截图、识别和去重，不用手动截图。\n"
            "自动翻阅：工具会用普通鼠标点击角色头像/灵子格/奇波格；可能违反游戏用户协议，请自行评估风险。\n"
            "若游戏以管理员运行，普通权限点击可能被拦截；请以管理员身份运行本工具，或改用屏幕监听。"
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)

        window_row = QHBoxLayout()
        self.windows = QComboBox()
        self.windows.setMinimumWidth(420)
        refresh = QPushButton("刷新窗口")
        refresh.setProperty("variant", "ghost")
        refresh.clicked.connect(self.reload)
        window_row.addWidget(QLabel("游戏窗口"))
        window_row.addWidget(self.windows, 1)
        window_row.addWidget(refresh)
        layout.addLayout(window_row)

        mode_row = QHBoxLayout()
        self.mode = QComboBox()
        for value, label in MODES:
            self.mode.addItem(label, value)
        mode_row.addWidget(QLabel("采集方式"))
        mode_row.addWidget(self.mode, 1)
        layout.addLayout(mode_row)

        buttons = QHBoxLayout()
        self.start_button = QPushButton("开始自动采集")
        self.start_button.clicked.connect(self.start)
        self.stop_button = QPushButton("停止")
        self.stop_button.setProperty("variant", "ghost")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop)
        close = QPushButton("关闭")
        close.setProperty("variant", "ghost")
        close.clicked.connect(self.close)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.stop_button)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(230)
        layout.addWidget(self.log, 1)

        self.status = QLabel("就绪")
        self.status.setObjectName("Muted")
        layout.addWidget(self.status)
        self.reload()

    def reload(self) -> None:
        self.windows.clear()
        try:
            windows = list_windows()
        except Exception as error:  # noqa: BLE001
            self.log.appendPlainText(f"枚举窗口失败：{error}")
            return
        self.windows.addItem("请选择游戏窗口（先启动游戏）", None)
        for window in windows:
            if window.pid == os.getpid():
                continue
            self.windows.addItem(f"{window.title}  ({window.width}x{window.height})", window)
        game = find_game_window()
        if game is not None:
            for index in range(self.windows.count()):
                item = self.windows.itemData(index)
                if item is not None and item.hwnd == game.hwnd:
                    self.windows.setCurrentIndex(index)
                    break
            self.status.setText("已发现游戏窗口。")
        else:
            self.windows.setCurrentIndex(0)
            if windows:
                self.status.setText("未自动识别到游戏窗口，请手动选择。")
            else:
                self.status.setText("没有找到可见窗口，请先启动游戏。")

    def start(self) -> None:
        if self._task is not None:
            return
        window = self.windows.currentData()
        if window is None:
            QMessageBox.information(self, "自动采集", "先选择游戏窗口。")
            return
        mode = self.mode.currentData() or "watch"
        out_dir = app_data_dir() / "auto"
        task: _BaseTask
        if mode == "watch":
            task = AutoCaptureTask(window, out_dir)
        else:
            task = AutoSequenceTask(window, out_dir, mode)
        task.signals.captured.connect(self.captured.emit)
        task.signals.status.connect(self._log)
        task.signals.failed.connect(self._failed)
        task.signals.finished.connect(self._finished)
        self._task = task
        self._pool.start(task)
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.windows.setEnabled(False)
        self.mode.setEnabled(False)
        self.status.setText("运行中…")
        self._log("已开始。截图保存在 " + str(out_dir))

    def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self.status.setText("正在停止…")

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._task is not None:
            self._task.cancel()
        super().closeEvent(event)

    def _log(self, message: str) -> None:
        self.log.appendPlainText(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def _failed(self, message: str) -> None:
        self._log("✗ " + message)
        self.status.setText("已停止")
        self._release()

    def _finished(self, count: int) -> None:
        self._log(f"完成：本轮采集 {count} 页。")
        self.status.setText(f"完成：{count} 页")
        self.completed.emit(count)
        self._release()

    def _release(self) -> None:
        self._task = None
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.windows.setEnabled(True)
        self.mode.setEnabled(True)

    def shutdown(self) -> None:
        self.stop()
        self._pool.waitForDone(3000)
