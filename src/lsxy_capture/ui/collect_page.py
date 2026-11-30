"""采集：初始化连接 → 选择采集项自动采集 → 单项重采 + 手动截图。

界面只负责编排；实际截图/OCR/点击在 ``auto_runner`` 与 ``game_session``。
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..auto_runner import SECTION_LABELS, SECTION_ORDER
from ..capture_win import WindowInfo, find_game_render_window, is_admin, list_windows, relaunch_as_admin
from ..game_config import apply_windowed_capture
from ..game_session import (
    IN_GAME,
    LOADING,
    LOGIN,
    MENU,
    NO_WINDOW,
    PHASE_LABELS,
    POPUP,
    SUBPAGE,
    UNKNOWN,
    WARNING,
    SessionInfo,
    initialize_session,
)
from .auto_dialog import AutoCaptureTask, AutoSequenceTask
from .capture_dialog import CaptureDialog
from .pages import IMAGE_FILTER, Page
from .settings import app_data_dir
from .widgets import DropArea, ImageStrip, PageHeader, StatusPill

GUIDE_STEPS = (
    "1. 启动游戏并登录；点击「初始化」捕捉游戏窗口，确认状态为登录页/游戏内。",
    "2. 勾选要采集的数据域，点「开始自动采集」；登录页会自动进入游戏。",
    "3. 已采集的数据域可单独「重采」；功能未解锁时先推进主线，之后再重采或手动补录。",
    "4. 到「我的数据」校对，再在「导出」预览/维护结果并保存 JSON。",
)


class CollectPage(Page):
    def __init__(self, state, window: Any) -> None:
        super().__init__(state, window)
        self._task = None
        self._task_mode = ""
        self._session: SessionInfo | None = None
        self._initialized = False
        self._locked_sections: set[str] = set()
        self._recollect_section: str | None = None
        self._recollect_snapshot: dict[str, Any] | None = None
        self._task_stopped = False
        self.section_rows: dict[str, dict[str, Any]] = {}
        self.section_checks: dict[str, QCheckBox] = {}
        self._step_status: dict[str, str] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(14)

        header = PageHeader(
            "采集",
            "先「初始化」连接游戏，再勾选采集项一键自动采集；已采集项可以单独重采。",
        )
        self.refresh_button = QPushButton("刷新窗口")
        self.refresh_button.setProperty("variant", "ghost")
        self.refresh_button.clicked.connect(self.reload)
        header.add_action(self.refresh_button)
        self.help_button = QPushButton("使用说明")
        self.help_button.setProperty("variant", "ghost")
        self.help_button.clicked.connect(self.window.show_help)
        header.add_action(self.help_button)
        layout.addWidget(header)

        row = QHBoxLayout()
        row.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(10)
        right = QVBoxLayout()
        right.setSpacing(10)

        # 1. 初始化
        init_box = QFrame()
        init_box.setObjectName("Card")
        init = QVBoxLayout(init_box)
        init.setContentsMargins(16, 12, 16, 12)
        init.setSpacing(8)
        init_title = QLabel("1. 初始化连接")
        init_title.setObjectName("DomainTitle")
        init.addWidget(init_title)

        window_row = QHBoxLayout()
        self.windows = QComboBox()
        self.windows.setMinimumWidth(300)
        window_row.addWidget(QLabel("游戏窗口"))
        window_row.addWidget(self.windows, 1)
        self.init_button = QPushButton("初始化")
        self.init_button.clicked.connect(self.initialize)
        window_row.addWidget(self.init_button)
        init.addLayout(window_row)

        admin_row = QHBoxLayout()
        self.admin_pill = StatusPill("权限检查中", "info")
        self.admin_button = QPushButton("以管理员重启")
        self.admin_button.setProperty("variant", "ghost")
        self.admin_button.clicked.connect(self._relaunch_admin)
        admin_row.addWidget(self.admin_pill)
        admin_row.addStretch(1)
        admin_row.addWidget(self.admin_button)
        init.addLayout(admin_row)

        self.windowed = QCheckBox("窗口化采集（固定 1600×900）")
        self.windowed.setToolTip("初始化时把游戏配置/窗口调整为 1600×900；取消勾选不修改任何游戏配置。")
        self.windowed.setChecked(bool(getattr(self.window.settings, "windowed_capture", True)))
        self.windowed.toggled.connect(self._windowed_toggled)
        init.addWidget(self.windowed)
        self.windowed_status = QLabel("")
        self.windowed_status.setObjectName("Muted")
        self.windowed_status.setWordWrap(True)
        init.addWidget(self.windowed_status)

        session_row = QHBoxLayout()
        self.init_pill = StatusPill("未初始化", "info")
        self.init_status = QLabel("点击「初始化」捕捉游戏窗口")
        self.init_status.setObjectName("Muted")
        self.init_status.setWordWrap(True)
        session_row.addWidget(self.init_pill, alignment=Qt.AlignmentFlag.AlignTop)
        session_row.addWidget(self.init_status, 1)
        init.addLayout(session_row)

        self.preview = QLabel("初始化后在这里显示当前游戏画面")
        self.preview.setObjectName("Muted")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(110)
        self.preview.setMaximumHeight(190)
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.preview.setStyleSheet("border: 1px dashed #c9d7e2; border-radius: 10px;")
        init.addWidget(self.preview)
        left.addWidget(init_box)

        # 2. 自动采集
        auto_box = QFrame()
        auto_box.setObjectName("Card")
        auto = QVBoxLayout(auto_box)
        auto.setContentsMargins(16, 12, 16, 12)
        auto.setSpacing(8)
        auto_head = QHBoxLayout()
        auto_title = QLabel("2. 自动采集")
        auto_title.setObjectName("DomainTitle")
        auto_head.addWidget(auto_title)
        auto_head.addStretch(1)
        self.all_button = QPushButton("全选")
        self.all_button.setProperty("variant", "ghost")
        self.all_button.clicked.connect(lambda: self._set_all(True))
        self.none_button = QPushButton("全不选")
        self.none_button.setProperty("variant", "ghost")
        self.none_button.clicked.connect(lambda: self._set_all(False))
        auto_head.addWidget(self.all_button)
        auto_head.addWidget(self.none_button)
        auto.addLayout(auto_head)

        # 主操作放在采集项上方，窗口较矮时也不用先滚动才能开始。
        buttons = QHBoxLayout()
        self.start_button = QPushButton("请先初始化")
        self.start_button.setEnabled(False)
        self.start_button.clicked.connect(self.start)
        self.pause_button = QPushButton("暂停")
        self.pause_button.setProperty("variant", "ghost")
        self.pause_button.setEnabled(False)
        self.pause_button.clicked.connect(self.toggle_pause)
        self.stop_button = QPushButton("停止")
        self.stop_button.setProperty("variant", "ghost")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.pause_button)
        buttons.addWidget(self.stop_button)
        buttons.addStretch(1)
        auto.addLayout(buttons)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        auto.addWidget(self.progress)
        self.status = QLabel("就绪")
        self.status.setObjectName("Muted")
        auto.addWidget(self.status)

        for key in SECTION_ORDER:
            auto.addWidget(self._section_row(key))

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(100)
        auto.addWidget(self.log)
        left.addWidget(auto_box)
        left.addStretch(1)

        # 使用说明
        guide_box = QFrame()
        guide_box.setObjectName("Card")
        guide = QVBoxLayout(guide_box)
        guide.setContentsMargins(16, 12, 16, 12)
        guide.setSpacing(6)
        guide_title = QLabel("使用说明")
        guide_title.setObjectName("DomainTitle")
        guide.addWidget(guide_title)
        for line in GUIDE_STEPS:
            item = QLabel(line)
            item.setObjectName("Muted")
            item.setWordWrap(True)
            guide.addWidget(item)
        more = QPushButton("查看完整说明")
        more.setProperty("variant", "ghost")
        more.clicked.connect(self.window.show_help)
        guide.addWidget(more, alignment=Qt.AlignmentFlag.AlignLeft)
        right.addWidget(guide_box)

        # 高级：手动截图 / 监听
        manual_box = QFrame()
        manual_box.setObjectName("Card")
        manual = QVBoxLayout(manual_box)
        manual.setContentsMargins(16, 12, 16, 12)
        manual.setSpacing(8)
        manual_title = QLabel("高级：手动截图 / 监听")
        manual_title.setObjectName("DomainTitle")
        manual.addWidget(manual_title)
        manual_hint = QLabel("拖入截图，或截取游戏窗口；也可以开屏幕监听后正常翻页面。")
        manual_hint.setObjectName("Muted")
        manual_hint.setWordWrap(True)
        manual.addWidget(manual_hint)
        self.drop = DropArea("拖入截图开始", "支持 PNG / JPG；所有识别都在本机完成。")
        self.drop.filesDropped.connect(lambda paths: self.window.run_parse(paths, mode="auto"))
        self.drop.clicked.connect(self._pick)
        manual.addWidget(self.drop)
        manual_buttons = QHBoxLayout()
        pick = QPushButton("选择截图")
        pick.clicked.connect(self._pick)
        smart = QPushButton("智能识别")
        smart.setProperty("variant", "ghost")
        smart.clicked.connect(lambda: self.window.run_parse(self._paths(), mode="auto"))
        capture = QPushButton("截取游戏窗口")
        capture.clicked.connect(self._open_capture)
        watch = QPushButton("屏幕监听")
        watch.setProperty("variant", "ghost")
        watch.clicked.connect(self.start_watch)
        manual_buttons.addWidget(pick)
        manual_buttons.addWidget(smart)
        manual_buttons.addWidget(capture)
        manual_buttons.addWidget(watch)
        manual_buttons.addStretch(1)
        manual.addLayout(manual_buttons)
        self.strip = ImageStrip()
        self.strip.previewRequested.connect(self.window.preview_image)
        self.strip.setMinimumHeight(120)
        manual.addWidget(self.strip)
        right.addWidget(manual_box)

        risk = QLabel(
            "风险提示：自动采集会向游戏发送普通鼠标点击，可能违反游戏用户协议，请自行评估；"
            "工具不读内存、不注入、不连接游戏协议。"
        )
        risk.setObjectName("Muted")
        risk.setWordWrap(True)
        right.addWidget(risk)
        right.addStretch(1)

        row.addLayout(left, 3)
        row.addLayout(right, 2)
        layout.addLayout(row, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.reload()
        if self.windowed.isChecked():
            # 启动时只说明策略，等用户点「初始化」再写配置/调整窗口，避免只是打开工具就改动游戏。
            self.windowed_status.setText("初始化时会写入/调整为 1600×900；取消勾选则不修改。")
        else:
            self.windowed_status.setText("未启用；不会修改游戏分辨率。")
        self._update_session_ui()

    # ---- 采集项行 ----
    def _section_row(self, section: str) -> QWidget:
        line = QFrame()
        line.setObjectName("IssueRow")
        lay = QHBoxLayout(line)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(8)
        check = QCheckBox()
        check.setChecked(True)
        check.setToolTip(f"勾选后参与「开始自动采集」；单独重采不受影响。")
        self.section_checks[section] = check
        name = QLabel(SECTION_LABELS[section])
        name.setObjectName("IssueTitle")
        pill = StatusPill("未采集", "missing")
        detail = QLabel("")
        detail.setObjectName("Muted")
        detail.setWordWrap(True)
        edit = QPushButton("补录")
        edit.setProperty("variant", "ghost")
        edit.clicked.connect(lambda _=False, key=section: self._edit_section(key))
        recollect = QPushButton("重采")
        recollect.setProperty("variant", "ghost")
        recollect.clicked.connect(lambda _=False, key=section: self.recollect(key))
        lay.addWidget(check)
        lay.addWidget(name)
        lay.addWidget(pill)
        lay.addWidget(detail, 1)
        lay.addWidget(edit)
        lay.addWidget(recollect)
        self.section_rows[section] = {
            "check": check,
            "pill": pill,
            "detail": detail,
            "edit": edit,
            "recollect": recollect,
        }
        return line

    def _set_all(self, checked: bool) -> None:
        for check in self.section_checks.values():
            check.setChecked(checked)

    def _selected_sections(self) -> list[str]:
        return [key for key in SECTION_ORDER if self.section_checks[key].isChecked()]

    def _section_detail(self, section: str) -> tuple[str, str, str]:
        capture = self.state.capture
        if section == "profile":
            if capture.player.uid:
                return "ok", f"UID {capture.player.uid}", f"昵称 {capture.player.nickname or '未识别'}"
            return "missing", "未采集", "UID/昵称"
        if section == "characters":
            count = len(capture.characters)
            return ("ok" if count else "missing", "已采集" if count else "未采集", f"{count} 名角色")
        if section == "souls":
            count = len(capture.souls)
            total = capture.counts.souls
            detail = f"{count} 种" + (f" · 库存 {total}" if total is not None else "")
            return ("ok" if count else "missing", "已采集" if count else "未采集", detail)
        if section == "chibos":
            count = len(capture.chibos)
            return ("ok" if count else "missing", "已采集" if count else "未采集", f"{count} 只")
        if section == "gacha":
            count = len(capture.records)
            return ("ok" if count else "missing", "已采集" if count else "未采集", f"{count} 条记录")
        if section == "exploration":
            percent = capture.exploration.percent
            regions = len(capture.exploration.regions)
            if percent is None and not regions:
                return "missing", "未采集", "探索度/区域"
            return "ok", "已采集", f"{percent if percent is not None else '—'}% · {regions} 个区域"
        return "missing", "未采集", ""

    def _update_section_rows(self) -> None:
        if self._task is not None:
            return
        for section, widgets in self.section_rows.items():
            status, text, detail = self._section_detail(section)
            if section in self._locked_sections:
                status, text = "locked", "未解锁 · 待开启"
                detail = "推进主线/达到条件后重采，或先手动补录"
            widgets["pill"].set_status(text, {"ok": "ok", "missing": "missing", "locked": "warn"}.get(status, "info"))
            widgets["detail"].setText(detail)
            widgets["recollect"].setEnabled(self._task is None and self._initialized)
            widgets["edit"].setEnabled(self._task is None)

    def _set_section_pill(self, section: str, text: str, variant: str) -> None:
        widgets = self.section_rows.get(section)
        if widgets is not None:
            widgets["pill"].set_status(text, variant)

    def _edit_section(self, section: str) -> None:
        target = {
            "profile": "profile",
            "characters": "equipment",
            "souls": "roster",
            "chibos": "roster",
            "gacha": "gacha",
            "exploration": "exploration",
        }.get(section, "profile")
        self.window.go_page(target)

    # ---- 初始化 ----
    def initialize(self) -> None:
        if self._task is not None:
            return
        self.init_button.setEnabled(False)
        self.init_status.setText("正在捕捉游戏窗口…")
        self.init_pill.set_status("初始化中", "info")
        try:
            session = initialize_session(
                self.window.settings,
                out_dir=app_data_dir() / "auto" / "init",
                window=self.selected_window if getattr(self.selected_window, "is_unity", False) else None,
            )
        except Exception as error:  # noqa: BLE001
            session = SessionInfo(None, NO_WINDOW, "", f"初始化失败：{error}", is_admin())
        self._session = session
        self._initialized = session.window is not None
        self._locked_sections.clear()
        if self.windowed.isChecked():
            self.windowed_status.setText(
                "已按 1600×900 窗口模式准备。" if session.windowed
                else "未能调整窗口：游戏可能未运行、处于全屏或需要管理员权限。"
            )
        self._update_session_ui()
        if session.screenshot and Path(session.screenshot).is_file():
            pix = QPixmap(session.screenshot)
            if not pix.isNull():
                self.preview.setPixmap(pix.scaledToWidth(460, Qt.TransformationMode.SmoothTransformation))
        self._log(f"初始化：{session.message}")
        if not self._initialized:
            self.status.setText("未找到游戏窗口")

    def _update_session_ui(self) -> None:
        phase = self._session.phase if self._session else NO_WINDOW
        if not self._initialized:
            self.init_pill.set_status("未初始化", "info" if phase == NO_WINDOW else "warn")
            self.init_status.setText(self._session.message if self._session else "点击「初始化」捕捉游戏窗口")
            self.start_button.setEnabled(False)
            self.start_button.setText("请先初始化")
        else:
            variants = {
                LOGIN: "warn",
                LOADING: "info",
                IN_GAME: "ok",
                MENU: "ok",
                SUBPAGE: "ok",
                WARNING: "warn",
                POPUP: "warn",
                UNKNOWN: "warn",
            }
            label = PHASE_LABELS.get(phase, "已连接")
            self.init_pill.set_status(label, variants.get(phase, "info"))
            extra = " · 点击开始会自动进入游戏" if phase in (LOGIN, LOADING, WARNING, POPUP) else ""
            self.init_status.setText(f"{self._session.message}{extra}" if self._session else label)
            self.start_button.setEnabled(self._task is None)
            self.start_button.setText(
                "进入游戏并自动采集" if phase in (LOGIN, LOADING, WARNING, POPUP) else "开始自动采集"
            )
        self.init_button.setEnabled(self._task is None)
        self._update_section_rows()

    def _reset_session(self) -> None:
        self._session = None
        self._initialized = False
        self._locked_sections.clear()
        self.preview.setText("初始化后在这里显示当前游戏画面")
        self.preview.setPixmap(QPixmap())
        self._update_session_ui()

    def _windowed_toggled(self, checked: bool, notify: bool = True) -> Any | None:
        self.window.settings.windowed_capture = bool(checked)
        try:
            self.window.settings.save()
        except OSError as error:
            self.windowed_status.setText(f"保存设置失败：{error}")
            return None
        if not checked:
            self.windowed_status.setText("未启用；不会修改游戏分辨率。")
            return None
        result = apply_windowed_capture()
        self.windowed_status.setText(result.message)
        if notify and (result.changed or result.game_running):
            self.window.toast(result.message)
        if getattr(result, "window_resized", False):
            self._reset_session()
        return result

    def sync_windowed(self) -> None:
        self.windowed.blockSignals(True)
        self.windowed.setChecked(bool(getattr(self.window.settings, "windowed_capture", True)))
        self.windowed.blockSignals(False)
        if self.windowed.isChecked():
            self._windowed_toggled(True, notify=False)
        else:
            self.windowed_status.setText("未启用；不会修改游戏分辨率。")

    # ---- 窗口/权限 ----
    def _update_admin(self) -> None:
        if is_admin():
            self.admin_pill.set_status("管理员 ✓", "ok")
            self.admin_button.hide()
        else:
            self.admin_pill.set_status("普通权限 · 点击可能被拦截", "warn")
            self.admin_button.show()

    def _relaunch_admin(self) -> None:
        if relaunch_as_admin(["--no-lock"]):
            self.status.setText("正在以管理员重启…")
            from PySide6.QtWidgets import QApplication

            QApplication.instance().quit()
        else:
            QMessageBox.warning(self, "提权失败", "请右键程序选择「以管理员身份运行」。")

    def reload(self) -> None:
        self.windows.clear()
        self.windows.addItem("请选择游戏窗口（先启动游戏）", None)
        try:
            windows = list_windows()
        except Exception as error:  # noqa: BLE001
            self.log.appendPlainText(f"枚举窗口失败：{error}")
            windows = []
        for item in windows:
            if item.pid == os.getpid():
                continue
            suffix = " · Unity" if item.is_unity else ""
            self.windows.addItem(f"{item.title} ({item.width}x{item.height}){suffix}", item)
        game = find_game_render_window()
        if game is not None:
            for index in range(self.windows.count()):
                data = self.windows.itemData(index)
                if data is not None and data.hwnd == game.hwnd:
                    self.windows.setCurrentIndex(index)
                    break
            self.status.setText("已发现游戏窗口，点击「初始化」。")
        else:
            self.windows.setCurrentIndex(0)
            self.status.setText("没有找到游戏窗口，请先启动游戏。")
            self._reset_session()
        self._update_admin()

    @property
    def selected_window(self) -> WindowInfo | None:
        return self.windows.currentData()

    def _active_window(self) -> WindowInfo | None:
        """初始化后优先用会话里的最新窗口，避免窗口化调整后仍用旧客户区尺寸。"""
        if self._session is not None and self._session.window is not None:
            return self._session.window
        return self.selected_window

    # ---- 任务 ----
    def _begin_task(self, task, sections: list[str]) -> None:
        task.signals.captured.connect(self._auto_captured)
        task.signals.status.connect(self._log)
        task.signals.progress.connect(self._progress)
        task.signals.section_status.connect(self._section_status)
        task.signals.failed.connect(self._failed)
        task.signals.finished.connect(self._finished)
        self._task = task
        self._task_mode = sections[0] if len(sections) == 1 else "sections"
        self._task_stopped = False
        self.window.pool.start(task)
        self.start_button.setEnabled(False)
        self.init_button.setEnabled(False)
        self.pause_button.setEnabled(True)
        self.stop_button.setEnabled(True)
        self.windows.setEnabled(False)
        self.windowed.setEnabled(False)
        self.all_button.setEnabled(False)
        self.none_button.setEnabled(False)
        for widgets in self.section_rows.values():
            widgets["check"].setEnabled(False)
            widgets["recollect"].setEnabled(False)
            widgets["edit"].setEnabled(False)
        self.progress.setRange(0, 0)
        self.status.setText("运行中…")
        self._log("已开始。截图保存在 " + str(app_data_dir() / "auto"))

    def start(self) -> None:
        if self._task is not None:
            return
        if not self._initialized:
            self.initialize()
            if not self._initialized:
                return
        window = self._active_window()
        if window is None:
            QMessageBox.information(self, "自动采集", "没有可用的游戏窗口。")
            return
        sections = self._selected_sections()
        if not sections:
            QMessageBox.information(self, "自动采集", "至少勾选一个采集项。")
            return
        if not is_admin():
            answer = QMessageBox.question(
                self,
                "需要管理员权限",
                "当前不是管理员，点击游戏很可能被系统拦截。\n建议先「以管理员重启」；仍然继续吗？",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        task = AutoSequenceTask(window, app_data_dir() / "auto", "sections", sections=sections)
        self._begin_task(task, sections)

    def start_watch(self) -> None:
        if self._task is not None:
            return
        window = self._active_window()
        if window is None:
            QMessageBox.information(self, "屏幕监听", "先选择游戏窗口。")
            return
        task = AutoCaptureTask(window, app_data_dir() / "auto")
        self._begin_task(task, [])

    def recollect(self, section: str) -> None:
        if self._task is not None:
            return
        if not self._initialized:
            self.initialize()
            if not self._initialized:
                return
        window = self._active_window()
        if window is None:
            return
        answer = QMessageBox.question(
            self,
            "重采确认",
            f"将重新采集「{SECTION_LABELS[section]}」，并替换本机该数据域已有数据。\n"
            "如果中途停止或失败，会恢复原数据。继续吗？",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._recollect_section = section
        self._recollect_snapshot = self.state.section_snapshot(section)
        self.state.clear_section(section)
        self._update_section_rows()
        task = AutoSequenceTask(
            window,
            app_data_dir() / "auto",
            "section",
            sections=[section],
            section=section,
        )
        self._begin_task(task, [section])

    def toggle_pause(self) -> None:
        if self._task is None:
            return
        paused = not self._task.paused
        self._task.set_paused(paused)
        self.pause_button.setText("继续" if paused else "暂停")
        self.status.setText("已暂停" if paused else "运行中…")

    def shutdown(self) -> None:
        """关闭窗口时停止自动采集，避免程序退出后仍向游戏发送点击。"""
        task = self._task
        if task is not None:
            task.cancel()
            self.window.pool.waitForDone(3000)
            self._task = None
        if self._recollect_section:
            # 重采会先清空该域；关闭窗口时还没收到成功信号就恢复旧数据。
            self._restore_recollect_if_needed()
            self._recollect_section = None

    def stop(self) -> None:
        if self._task is not None:
            self._task_stopped = True
            self._task.cancel()
            self.status.setText("正在停止…")

    def _auto_captured(self, path: str, screen: str, result: object, boxes: object, warnings: list) -> None:
        self.window._on_auto_captured(path, screen, result, boxes, warnings)

    def _log(self, message: str) -> None:
        self.log.appendPlainText(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def _progress(self, mode: str, current: int, total: int) -> None:
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(current)
        self.status.setText(f"{mode} {current}/{total}")

    def _section_status(self, section: str, status: str) -> None:
        label = SECTION_LABELS.get(section, section)
        if status == "running":
            self._set_section_pill(section, "进行中", "info")
            self.status.setText(f"正在采集：{label}")
        elif status == "ok":
            self._locked_sections.discard(section)
            self._set_section_pill(section, "已完成", "ok")
        elif status == "locked":
            self._locked_sections.add(section)
            self._set_section_pill(section, "未解锁 · 待开启", "warn")
            self._log(f"! {label} 功能尚未解锁，已跳过；推进主线后再重采")
        elif status == "failed":
            self._set_section_pill(section, "失败", "missing")

    def _failed(self, message: str) -> None:
        self._log("✗ " + message)
        self.status.setText("已停止")
        self._restore_recollect_if_needed()
        self._recollect_section = None
        self._release()

    def _finished(self, count: int) -> None:
        self._log(f"完成：本轮采集 {count} 页。")
        self.status.setText(f"完成：{count} 页")
        if self._recollect_section and (self._task_stopped or self._recollect_section in self._locked_sections):
            self._restore_recollect_if_needed()
        else:
            self._recollect_snapshot = None
        self._recollect_section = None
        self.window._on_auto_completed(count)
        self._release()
        self._update_section_rows()
        if self._locked_sections:
            self.status.setText("完成；部分功能未解锁：" + "、".join(SECTION_LABELS[key] for key in self._locked_sections))

    def _restore_recollect_if_needed(self) -> None:
        if self._recollect_section and self._recollect_snapshot is not None:
            self.state.restore_section(self._recollect_section, self._recollect_snapshot)
            self._log(f"已恢复「{SECTION_LABELS.get(self._recollect_section, self._recollect_section)}」原数据")
        self._recollect_snapshot = None

    def _release(self) -> None:
        self._task = None
        self._task_mode = ""
        self.start_button.setEnabled(self._initialized)
        self.init_button.setEnabled(True)
        self.pause_button.setEnabled(False)
        self.pause_button.setText("暂停")
        self.stop_button.setEnabled(False)
        self.windows.setEnabled(True)
        self.windowed.setEnabled(True)
        self.all_button.setEnabled(True)
        self.none_button.setEnabled(True)
        self.progress.setRange(0, 100)
        for widgets in self.section_rows.values():
            widgets["check"].setEnabled(True)
            widgets["recollect"].setEnabled(self._initialized)
            widgets["edit"].setEnabled(True)
        self._update_session_ui()

    # ---- 手动 ----
    def _pick(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        paths, _ = QFileDialog.getOpenFileNames(self, "选择游戏截图", self.window.settings.last_dir, IMAGE_FILTER)
        if paths:
            self.window.settings.last_dir = str(Path(paths[0]).parent)
            self.window.settings.save()
            self.window.run_parse(paths, mode="auto")

    def _paths(self) -> list[str]:
        return [item.path for item in self.state.images if Path(item.path).is_file()]

    def _open_capture(self) -> None:
        dialog = CaptureDialog(self)
        dialog.captured.connect(lambda screen, path: self.window._on_captured(screen, path))
        dialog.exec()

    def refresh(self) -> None:
        self.strip.set_images(list(self.state.images)[-10:])
        self._update_admin()
        self._update_section_rows()
