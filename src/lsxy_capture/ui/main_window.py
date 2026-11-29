"""主窗口：品牌栏 + 步骤导航 + 工作区 + 状态栏。"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from PySide6.QtCore import QLockFile, Qt, QThreadPool, QTimer
from PySide6.QtGui import QAction, QIcon, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..ocr_engines import get_engine
from . import theme
from .auto_dialog import AutoDialog
from .capture_dialog import CaptureDialog
from .pages import (
    CountsPage,
    EquipmentPage,
    ExplorationPage,
    ExportPage,
    GachaPage,
    OverviewPage,
    ProfilePage,
    RosterPage,
)
from .phone_dialog import PhoneUploadDialog
from .settings import APP_NAME, APP_VERSION, MINIPROGRAM_NAME, Settings, app_data_dir, asset_path
from .settings_dialog import SettingsDialog
from .state import CaptureState
from .widgets import PreviewDialog, QrCard
from .workers import ParseTask, ParsedImage, UploadTask

log = logging.getLogger(__name__)

NAV = [
    ("overview", "概览"),
    ("profile", "名片"),
    ("equipment", "装备"),
    ("roster", "名录"),
    ("counts", "数量"),
    ("exploration", "探索"),
    ("gacha", "抽卡"),
    ("export", "导出"),
]


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__()
        self.settings = settings or Settings.load()
        self.state = CaptureState()
        self.pool = QThreadPool.globalInstance()
        self._task: ParseTask | None = None
        self._previews: list[PreviewDialog] = []
        self._phone_dialog: PhoneUploadDialog | None = None
        self._auto_dialog: AutoDialog | None = None
        self._draft_path = app_data_dir() / "draft.json"
        self._dirty = False

        self.setWindowTitle(APP_NAME)
        self.resize(1280, 820)
        self.setMinimumSize(1080, 680)
        icon_path = asset_path("icon.png")
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        self._apply_ocr_env()

        self._build_ui()
        self._build_menu()
        if self.settings.restore_draft and self._draft_path.is_file():
            try:
                self.state.load_draft(self._draft_path)
                self.toast("已恢复上次进度")
            except Exception as error:  # noqa: BLE001
                log.warning("恢复草稿失败: %s", error)
        self.refresh_all()

        self._autosave = QTimer(self)
        self._autosave.setInterval(20000)
        self._autosave.timeout.connect(self._save_draft)
        self._autosave.start()

    # ---- 构建 ----
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 顶部品牌栏
        top = QWidget()
        top.setObjectName("TopBar")
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(18, 12, 18, 12)
        logo = QLabel()
        icon_path = asset_path("icon.png")
        if icon_path.is_file():
            pixmap = QPixmap(str(icon_path))
            if not pixmap.isNull():
                logo.setPixmap(pixmap.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        title = QLabel(APP_NAME)
        title.setObjectName("AppTitle")
        subtitle = QLabel(f"本地 OCR · 自动截图 · 生成「{MINIPROGRAM_NAME}」导入 JSON")
        subtitle.setObjectName("AppSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        top_layout.addWidget(logo)
        top_layout.addLayout(title_box)
        top_layout.addStretch(1)

        auto_button = QPushButton("自动采集")
        auto_button.clicked.connect(self.show_auto)
        qr_button = QPushButton("小程序码")
        qr_button.setProperty("variant", "ghost")
        qr_button.clicked.connect(self.show_qr)
        settings_button = QPushButton("设置")
        settings_button.setProperty("variant", "ghost")
        settings_button.clicked.connect(self.show_settings)
        help_button = QPushButton("帮助")
        help_button.setProperty("variant", "ghost")
        help_button.clicked.connect(self.show_help)
        top_layout.addWidget(auto_button)
        top_layout.addWidget(qr_button)
        top_layout.addWidget(settings_button)
        top_layout.addWidget(help_button)
        outer.addWidget(top)
        self.top_bar = top

        # 主体：侧栏 + 页面
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(196)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(0, 12, 0, 12)
        side_layout.setSpacing(0)
        self.nav_buttons: dict[str, QPushButton] = {}
        for key, label in NAV:
            button = QPushButton(label)
            button.setProperty("variant", "nav")
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, k=key: self.go_page(k))
            side_layout.addWidget(button)
            self.nav_buttons[key] = button
        side_layout.addStretch(1)
        status_note = QLabel("识别结果可逐项复核\n导出 JSON 或上传取件码")
        status_note.setObjectName("Muted")
        status_note.setStyleSheet("padding: 12px 16px; font-size: 12px;")
        side_layout.addWidget(status_note)
        body.addWidget(sidebar)
        self.sidebar = sidebar

        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {
            "overview": OverviewPage(self.state, self),
            "profile": ProfilePage(self.state, self),
            "equipment": EquipmentPage(self.state, self),
            "roster": RosterPage(self.state, self),
            "counts": CountsPage(self.state, self),
            "exploration": ExplorationPage(self.state, self),
            "gacha": GachaPage(self.state, self),
            "export": ExportPage(self.state, self),
        }
        for key, _ in NAV:
            self.stack.addWidget(self.pages[key])
        workspace = QWidget()
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(18, 12, 18, 12)
        workspace_layout.addWidget(self.stack)
        body.addWidget(workspace, 1)
        outer.addLayout(body, 1)

        # 状态栏
        status = self.statusBar()
        self.status_label = QLabel("就绪")
        self.progress = QProgressBar()
        self.progress.setFixedWidth(240)
        self.progress.hide()
        self.cancel_button = QPushButton("取消")
        self.cancel_button.setProperty("variant", "ghost")
        self.cancel_button.hide()
        self.cancel_button.clicked.connect(self.cancel_parse)
        self.engine_label = QLabel("")
        self.engine_label.setObjectName("Muted")
        status.addWidget(self.status_label, 1)
        status.addPermanentWidget(self.engine_label)
        status.addPermanentWidget(self.progress)
        status.addPermanentWidget(self.cancel_button)
        self._update_engine_label()
        self.go_page("overview")

    def _build_menu(self) -> None:
        menu = self.menuBar()
        file_menu = menu.addMenu("文件")
        open_action = QAction("打开截图…", self)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(lambda: self.pages["overview"]._pick())
        file_menu.addAction(open_action)
        load_draft = QAction("打开草稿…", self)
        load_draft.triggered.connect(self._open_draft)
        file_menu.addAction(load_draft)
        save_draft = QAction("保存草稿", self)
        save_draft.setShortcut("Ctrl+S")
        save_draft.triggered.connect(self._save_draft)
        file_menu.addAction(save_draft)
        file_menu.addSeparator()
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        capture_menu = menu.addMenu("采集")
        auto_action = QAction("自动采集…", self)
        auto_action.triggered.connect(self.show_auto)
        capture_menu.addAction(auto_action)
        capture_action = QAction("截取游戏窗口…", self)
        capture_action.triggered.connect(self.open_capture)
        capture_menu.addAction(capture_action)
        phone_action = QAction("手机上传…", self)
        phone_action.triggered.connect(self.open_phone)
        capture_menu.addAction(phone_action)

        help_menu = menu.addMenu("帮助")
        help_action = QAction("使用说明", self)
        help_action.triggered.connect(self.show_help)
        help_menu.addAction(help_action)
        qr_action = QAction("小程序码", self)
        qr_action.triggered.connect(self.show_qr)
        help_menu.addAction(qr_action)
        about_action = QAction("关于", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)

    # ---- OCR 环境 ----
    def _apply_ocr_env(self) -> None:
        os.environ["LSXY_OCR_ENGINE"] = self.settings.ocr_engine
        os.environ["LSXY_OCR_CROPS"] = "1" if self.settings.ocr_crops else "0"
        get_engine(self.settings.ocr_engine, reset=True)

    def _update_engine_label(self) -> None:
        label = "PP-OCRv6 small" if self.settings.ocr_engine == "onnxocr" else "RapidOCR"
        self.engine_label.setText(f"OCR：{label}")

    # ---- 导航 ----
    def go_page(self, key: str) -> None:
        if key not in self.pages:
            return
        self.stack.setCurrentWidget(self.pages[key])
        for name, button in self.nav_buttons.items():
            button.setChecked(name == key)
        if key == "export":
            self.pages["export"].refresh()

    # ---- 识别 ----
    def run_parse(
        self,
        paths: list[str],
        *,
        mode: str = "auto",
        screen: str | None = None,
        bag_kind: str | None = None,
        character_name: str | None = None,
    ) -> None:
        paths = [path for path in paths if Path(path).is_file()]
        if not paths:
            self.toast("没有可识别的图片")
            return
        if self._task is not None:
            self.toast("正在识别，请稍候或先取消")
            return
        task = ParseTask(paths, mode=mode, screen=screen, bag_kind=bag_kind, character_name=character_name)
        task.signals.parsed.connect(self._on_parsed)
        task.signals.failed.connect(self._on_failed)
        task.signals.finished.connect(self._on_finished)
        task.signals.cancelled.connect(self._on_cancelled)
        self._task = task
        self.progress.setRange(0, len(paths))
        self.progress.setValue(0)
        self.progress.show()
        self.cancel_button.show()
        self.status_label.setText(f"正在识别 {len(paths)} 张…")
        self.pool.start(task)

    def _on_parsed(self, parsed: ParsedImage) -> None:
        item = parsed.item
        self.state.add_parsed(
            item.path,
            item.screen,
            parsed.result,
            boxes=item.boxes,
            confidence=item.confidence,
            warnings=item.warnings,
            hint=item.hint,
        )
        self._dirty = True
        self.progress.setValue(parsed.index + 1)
        self.pages["overview"].refresh()
        self._update_nav()

    def _on_failed(self, index: int, message: str) -> None:
        log.warning("第 %s 张识别失败: %s", index + 1, message)
        self.toast(f"第 {index + 1} 张识别失败：{message}")

    def _on_finished(self, done: int, total: int) -> None:
        self._finish_task()
        self.status_label.setText(f"识别完成：{done}/{total}")
        self.refresh_all()
        self._save_draft()

    def _on_cancelled(self, done: int, total: int) -> None:
        self._finish_task()
        self.status_label.setText(f"已取消：{done}/{total}")
        self.refresh_all()

    def _finish_task(self) -> None:
        self.progress.hide()
        self.cancel_button.hide()
        self._task = None

    def cancel_parse(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self.status_label.setText("正在取消…")

    # ---- 刷新 ----
    def refresh_all(self, except_page: QWidget | None = None) -> None:
        for page in self.pages.values():
            if page is except_page:
                continue
            page.refresh()
        self._update_nav()
        self._dirty = True

    def reparse_all(self) -> None:
        """刷新本地识别缓存：用已加载的截图重建全部采集结果。"""
        if self._task is not None:
            self.toast("正在识别，请稍候或先取消")
            return
        paths = [item.path for item in self.state.images if Path(item.path).is_file()]
        if not paths:
            self.toast("没有可重新识别的截图")
            return
        complete = dict(self.state.capture.collections_complete)
        self.state.clear()
        self.state.capture.collections_complete.update(complete)
        self.refresh_all()
        self.status_label.setText(f"正在重新识别 {len(paths)} 张…")
        self.run_parse(paths, mode="auto")

    def _update_nav(self) -> None:
        capture = self.state.capture
        suffix = {
            "profile": "✓" if capture.player.uid else "",
            "equipment": f"{len(capture.characters)}" if capture.characters else "",
            "roster": (
                f"{len(capture.characters)}/{len(capture.chibos)}/{len(capture.souls)}"
                if (capture.characters or capture.chibos or capture.souls)
                else ""
            ),
            "counts": "✓" if any((capture.counts.characters, capture.counts.chibos, capture.counts.souls)) else "",
            "exploration": f"{len(capture.exploration.regions)}" if capture.exploration.regions else "",
            "gacha": f"{len(capture.records)}" if capture.records else "",
        }
        for key, label in NAV:
            mark = suffix.get(key)
            self.nav_buttons[key].setText(f"{label}{'  ' + mark if mark else ''}")

    # ---- 预览 ----
    def preview_image(self, path: str) -> None:
        boxes = []
        for item in self.state.images:
            if item.path == path and item.boxes:
                boxes = item.boxes
                break
        dialog = PreviewDialog(path, boxes, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._previews = [window for window in self._previews if window.isVisible()]
        self._previews.append(dialog)
        dialog.show()

    # ---- 上传 ----
    def upload_payload(self, payload: dict[str, Any], url: str, token: str, callback) -> None:
        task = UploadTask(payload, url, token)

        def done(result, error):
            callback(result, error or None)

        task.signals.done.connect(done)
        self.pool.start(task)

    # ---- 对话框 ----
    def show_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            dialog.save()
            self._apply_ocr_env()
            self._update_engine_label()
            self.toast("设置已保存")

    def show_qr(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(f"小程序「{MINIPROGRAM_NAME}」")
        dialog.resize(420, 520)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QrCard(dialog))
        tip = QLabel("在另一台设备上用微信扫码；当前电脑无法扫自己屏幕上的码。")
        tip.setObjectName("Muted")
        tip.setWordWrap(True)
        layout.addWidget(tip)
        close = QPushButton("关闭")
        close.setProperty("variant", "ghost")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    def show_auto(self) -> None:
        if self._auto_dialog is None:
            dialog = AutoDialog(self)
            dialog.captured.connect(self._on_auto_captured)
            dialog.completed.connect(self._on_auto_completed)
            self._auto_dialog = dialog
        self._auto_dialog.show()
        self._auto_dialog.raise_()
        self._auto_dialog.activateWindow()

    def _on_auto_captured(self, path: str, screen: str, result: dict[str, Any], boxes: Any, warnings: list[str]) -> None:
        self.state.add_parsed(
            path,
            screen,
            result or {},
            boxes=boxes or [],
            warnings=list(warnings or []),
            confidence=1.0,
        )
        self._dirty = True
        self.pages["overview"].refresh()
        self._update_nav()
        self.status_label.setText(f"自动采集：{screen}")

    def _on_auto_completed(self, count: int) -> None:
        self.refresh_all()
        self._save_draft()
        self.status_label.setText(f"自动采集完成：{count} 页")

    def show_help(self) -> None:
        QMessageBox.information(
            self,
            "使用说明",
            "1. 打开游戏，点顶部「自动采集」→「屏幕监听」，之后正常翻页面即可；工具会自动截图识别，不用手动截图。\n"
            "2. 角色/灵子/奇波列表可用「自动翻阅」，需先停在对应页面；它会用普通鼠标点击逐项采集。\n"
            "3. 装备页识别不到角色名，请在表格里选择角色并核对 +N。\n"
            "4. 昵称优先使用识别值；识别不到会默认「星临者」，可在名片页修改。\n"
            "5. 导出页可复制/保存 JSON，或上传中转拿 12 位取件码，再到小程序导入。\n\n"
            "隐私：所有截图与 OCR 都在本机完成；只有你主动上传取件码时才会把 JSON 发到你填写的中转地址。",
        )

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "关于",
            f"<b>{APP_NAME}</b> v{APP_VERSION}<br>"
            "非官方玩家工具，与游戏官方无关。<br><br>"
            "只读屏幕 + 本地 OCR，不注入、不读内存、不连接游戏协议。<br>"
            "源码以 MIT 许可证开源。<br><br>"
            f"小程序：{MINIPROGRAM_NAME}",
        )

    def open_capture(self) -> None:
        dialog = CaptureDialog(self)
        dialog.captured.connect(self._on_captured)
        dialog.exec()

    def _on_captured(self, screen: str, path: str) -> None:
        bag_kind = None
        if screen == "bag":
            bag_kind = None
        self.run_parse([path], mode="single", screen=screen, bag_kind=bag_kind)
        self.preview_image(path)

    def open_phone(self) -> None:
        if self._phone_dialog is not None and self._phone_dialog.isVisible():
            self._phone_dialog.raise_()
            return
        self._phone_dialog = PhoneUploadDialog(self.settings.phone_port, self)
        self._phone_dialog.show()

    # ---- 草稿 ----
    def _save_draft(self) -> None:
        if not self._dirty:
            return
        try:
            self.state.save_draft(self._draft_path)
            self._dirty = False
        except Exception as error:  # noqa: BLE001
            log.warning("保存草稿失败: %s", error)

    def _open_draft(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开草稿", str(app_data_dir()), "JSON (*.json)")
        if not path:
            return
        try:
            self.state.load_draft(path)
        except Exception as error:  # noqa: BLE001
            QMessageBox.warning(self, "打开失败", str(error))
            return
        self.refresh_all()
        self.toast("草稿已载入")

    def toast(self, message: str) -> None:
        self.statusBar().showMessage(message, 5000)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_draft()
        if self._auto_dialog is not None:
            self._auto_dialog.shutdown()
        if self._task is not None:
            self._task.cancel()
            self.pool.waitForDone(2000)
        if self._phone_dialog is not None:
            self._phone_dialog.close()
        super().closeEvent(event)
