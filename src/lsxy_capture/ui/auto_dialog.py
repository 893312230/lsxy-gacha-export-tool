"""自动采集任务：屏幕监听 + 游戏内自动翻阅。

现在只做 Qt 包装，真正的窗口/坐标/序列逻辑在 ``lsxy_capture.auto_runner``。
安全边界：只截取窗口、发送普通鼠标点击/滚轮；不读内存、不注入、不修改游戏文件。
"""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal

from ..auto_runner import ScreenWatchRunner, SequenceRunner
from ..capture_win import WindowInfo


class AutoSignals(QObject):
    captured = Signal(str, str, object, object, list)
    status = Signal(str)
    progress = Signal(str, int, int)
    section_status = Signal(str, str)
    finished = Signal(int)
    failed = Signal(str)


class _BaseTask(QRunnable):
    def __init__(self, window: WindowInfo, out_dir: Path) -> None:
        super().__init__()
        self.window = window
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.signals = AutoSignals()
        self._stop = threading.Event()
        self._pause = threading.Event()
        self.count = 0

    def cancel(self) -> None:
        self._stop.set()

    def set_paused(self, paused: bool) -> None:
        if paused:
            self._pause.set()
        else:
            self._pause.clear()

    @property
    def paused(self) -> bool:
        return self._pause.is_set()


class AutoCaptureTask(_BaseTask):
    """屏幕监听：画面稳定后自动截图、识别、去重。"""

    def run(self) -> None:
        try:
            runner = ScreenWatchRunner(
                self.window,
                self.out_dir,
                stop_event=self._stop,
                pause_event=self._pause,
                on_capture=lambda *args: self.signals.captured.emit(*args),
                on_status=self.signals.status.emit,
            )
            result = runner.run()
            self.count = int(result.get("count") or 0)
            self.signals.finished.emit(self.count)
        except Exception as error:  # noqa: BLE001
            self.signals.failed.emit(f"屏幕监听失败：{error}")


class AutoSequenceTask(_BaseTask):
    """自动翻阅/全自动；支持选中数据域或单独重采一个数据域。"""

    def __init__(
        self,
        window: WindowInfo,
        out_dir: Path,
        mode: str,
        sections: list[str] | None = None,
        section: str | None = None,
    ) -> None:
        super().__init__(window, out_dir)
        self.mode = mode
        self.sections = sections
        self.section = section

    def run(self) -> None:
        try:
            runner = SequenceRunner(
                self.window,
                self.out_dir,
                stop_event=self._stop,
                pause_event=self._pause,
                on_capture=lambda *args: self.signals.captured.emit(*args),
                on_status=self.signals.status.emit,
                on_progress=self.signals.progress.emit,
                on_section_status=self.signals.section_status.emit,
            )
            if self.mode in ("all", "sections"):
                result = runner.run_all(self.sections)
            elif self.mode == "section":
                if not self.section:
                    raise ValueError("缺少重采数据域")
                result = runner.run_section(self.section)
            elif self.mode == "characters":
                result = runner.run_characters()
            elif self.mode == "souls":
                result = runner.run_souls()
            elif self.mode == "chibos":
                result = runner.run_chibos()
            elif self.mode == "gacha":
                result = runner.run_gacha()
            else:
                raise ValueError(f"未知模式 {self.mode}")
            self.count = int(result.get("count") or 0)
            self.signals.status.emit(f"完成：{self.count} 页；manifest：{result.get('manifestPath')}")
            self.signals.finished.emit(self.count)
        except Exception as error:  # noqa: BLE001
            self.signals.failed.emit(str(error))
