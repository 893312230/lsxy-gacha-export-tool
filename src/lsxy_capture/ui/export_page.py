"""导出：范围开关、结构化编辑、高级 JSON、校验、保存/复制。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..health import data_health
from .editors import PlayerEditDialog
from .export_preview import PayloadMaintenance, PayloadPreview
from .pages import Page
from .widgets import PageHeader

SCOPE_LABELS = (
    ("profile", "玩家资料", "昵称 / 降临天数"),
    ("counts", "拥有数量", "角色 / 奇波 / 灵子数量"),
    ("exploration", "探索", "全局百分比 + 区域明细"),
    ("characters", "角色拥有 + 养成", "等级 / 技能 / 武器 / 防具"),
    ("chibos", "奇波拥有", "奇波图鉴 ID"),
    ("souls", "灵子拥有 + 养成", "灵子等级 / 进阶"),
    ("gacha", "抽卡记录", "本次导出的抽卡记录与卡池统计"),
)


def _card(title: str, hint: str = "") -> tuple[QFrame, QVBoxLayout]:
    box = QFrame()
    box.setObjectName("Card")
    layout = QVBoxLayout(box)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(8)
    label = QLabel(title)
    label.setObjectName("DomainTitle")
    layout.addWidget(label)
    if hint:
        note = QLabel(hint)
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)
    return box, layout


def _validate_override(payload: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["JSON 顶层必须是对象"]
    uid = str(payload.get("uid") or "").strip()
    if not uid:
        errors.append("缺少 uid")
    elif not uid.isdigit() or len(uid) > 20:
        errors.append("uid 必须是 1~20 位数字")
    for key in ("ownedCharacterBids", "ownedChiboIds", "ownedSoulIds", "explorations", "gachaRecords"):
        if key in payload and not isinstance(payload[key], list):
            errors.append(f"{key} 必须是数组")
    for key in ("buildsByCharacterBid", "soulBuildsById"):
        if key in payload and not isinstance(payload[key], dict):
            errors.append(f"{key} 必须是对象")
    if "playerCreatedAt" in payload and payload["playerCreatedAt"]:
        import datetime

        try:
            datetime.date.fromisoformat(str(payload["playerCreatedAt"]))
        except ValueError:
            errors.append("playerCreatedAt 必须是 YYYY-MM-DD")
    return errors


class ExportPage(Page):
    def __init__(self, state, window: Any) -> None:
        super().__init__(state, window)
        self._payload: dict[str, Any] | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(14)

        header = PageHeader(
            "导出",
            "先勾选本次要导出的数据域，再检查校验结果。拥有列表 / 养成是整段替换，未收齐时宁可不发。",
        )
        self.rebuild_button = QPushButton("生成 / 刷新")
        self.rebuild_button.clicked.connect(self.build)
        header.add_action(self.rebuild_button)
        self.result_button = QToolButton()
        self.result_button.setText("结果维护")
        self.result_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        result_menu = QMenu(self.result_button)
        result_menu.addAction("预览结果", lambda: self.show_tab("preview"))
        result_menu.addAction("维护结果", lambda: self.show_tab("maintain"))
        result_menu.addSeparator()
        result_menu.addAction("恢复自动生成", self.clear_override)
        self.result_button.setMenu(result_menu)
        header.add_action(self.result_button)
        layout.addWidget(header)

        row = QHBoxLayout()
        row.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(10)
        right = QVBoxLayout()
        right.setSpacing(10)

        # 范围
        scope_box, scope_layout = _card("导出范围", "取消勾选可让某类数据完全不进入 JSON；不会影响本机已采集数据。")
        self.scope_checks: dict[str, QCheckBox] = {}
        for key, label, hint in SCOPE_LABELS:
            check = QCheckBox(f"{label} — {hint}")
            check.setChecked(bool(state.export_options.get(key, True)))
            check.toggled.connect(lambda value, k=key: self._toggle_scope(k, value))
            self.scope_checks[key] = check
            scope_layout.addWidget(check)
        left.addWidget(scope_box)

        # 数据编辑
        edit_box, edit_layout = _card("导出数据", "点「编辑」修改源数据；改完会自动重建 JSON。")
        self.data_rows = QVBoxLayout()
        self.data_rows.setSpacing(6)
        edit_layout.addLayout(self.data_rows)
        left.addWidget(edit_box)

        # 校验
        validate_box, validate_layout = _card("校验")
        self.errors = QListWidget()
        self.errors.setMaximumHeight(110)
        validate_layout.addWidget(self.errors)
        self.summary = QLabel()
        self.summary.setObjectName("Muted")
        self.summary.setWordWrap(True)
        validate_layout.addWidget(self.summary)
        left.addWidget(validate_box)

        # 高级 JSON
        json_box, json_layout = _card(
            "高级 JSON（可编辑）",
            "直接改 JSON 后点「应用修改」，会覆盖自动生成的结果；源数据再变时请重新生成或清除手动修改。",
        )
        self.json_note = QLabel("")
        self.json_note.setObjectName("Muted")
        json_layout.addWidget(self.json_note)
        self.json = QPlainTextEdit()
        self.json.setMinimumHeight(260)
        json_layout.addWidget(self.json)
        json_buttons = QHBoxLayout()
        apply_button = QPushButton("应用修改")
        apply_button.clicked.connect(self.apply_json)
        reset_button = QPushButton("清除手动修改")
        reset_button.setProperty("variant", "ghost")
        reset_button.clicked.connect(self.clear_override)
        copy = QPushButton("复制 JSON")
        copy.setProperty("variant", "ghost")
        copy.clicked.connect(self._copy)
        save = QPushButton("保存文件")
        save.setProperty("variant", "ghost")
        save.clicked.connect(self._save)
        json_buttons.addWidget(apply_button)
        json_buttons.addWidget(reset_button)
        json_buttons.addWidget(copy)
        json_buttons.addWidget(save)
        json_buttons.addStretch(1)
        json_layout.addLayout(json_buttons)
        left.addWidget(json_box, 1)
        row.addLayout(left, 3)

        # 右侧说明
        info_box, info_layout = _card("导出说明", "JSON 只保存在本机；复制或保存文件后自行使用。")
        self.overview = QLabel()
        self.overview.setObjectName("Muted")
        self.overview.setWordWrap(True)
        info_layout.addWidget(self.overview)
        tips = QLabel(
            "· 名录未收齐时，不会包含对应拥有/养成，避免整段替换时覆盖已有数据。\n"
            "· 抽卡记录按卡池+分钟分组，10 条一批；可在「我的数据 → 抽卡记录」逐条校对。\n"
            "· 高级 JSON 修改只影响本次导出，源数据仍保留在草稿里。"
        )
        tips.setObjectName("Muted")
        tips.setWordWrap(True)
        info_layout.addWidget(tips)
        right.addWidget(info_box)
        right.addStretch(1)
        row.addLayout(right, 2)

        settings_tab = QWidget()
        settings_layout = QVBoxLayout(settings_tab)
        settings_layout.setContentsMargins(0, 0, 0, 0)
        settings_layout.addLayout(row, 1)

        self.tabs = QTabWidget()
        self.tabs.addTab(settings_tab, "导出设置")
        self.preview = PayloadPreview()
        self.tabs.addTab(self.preview, "结果预览")
        self.maintain = PayloadMaintenance()
        self.maintain.changed.connect(self._maintenance_changed)
        self.tabs.addTab(self.maintain, "结果维护")
        layout.addWidget(self.tabs, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        outer.addWidget(scroll)

    def show_tab(self, key: str) -> None:
        index = {"settings": 0, "preview": 1, "maintain": 2}.get(key)
        if index is not None:
            self.tabs.setCurrentIndex(index)
            self.build()

    # ---- 范围 ----
    def _toggle_scope(self, key: str, value: bool) -> None:
        self.state.set_export_option(key, value)
        if self.state.payload_override is not None:
            self.state.clear_payload_override()
            self.window.toast("导出范围已变更，已清除手动 JSON 修改")
        self.build()

    # ---- 数据摘要/编辑 ----
    def _clear_rows(self) -> None:
        while self.data_rows.count():
            item = self.data_rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _row(self, label: str, detail: str, action) -> None:
        import html

        line = QFrame()
        line.setObjectName("IssueRow")
        line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(line)
        layout.setContentsMargins(12, 8, 12, 8)
        text = QLabel(f"<b>{html.escape(label)}</b><br><span style='color:#63768a'>{html.escape(detail)}</span>")
        text.setObjectName("IssueTitle")
        text.setTextFormat(Qt.TextFormat.RichText)
        text.setWordWrap(True)
        text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        text.setMinimumHeight(40)
        line.setMinimumHeight(64)
        layout.addWidget(text, 1)
        button = QPushButton("编辑")
        button.setProperty("variant", "ghost")
        button.clicked.connect(action)
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignTop)
        self.data_rows.addWidget(line)

    def _refresh_rows(self) -> None:
        self._clear_rows()
        capture = self.state.capture
        player = capture.player
        self._row(
            "玩家资料",
            f"{player.nickname or '未采集昵称'} · UID {player.uid or '未识别'}",
            self._edit_player,
        )
        self._row(
            "拥有数量",
            f"角色 {capture.counts.characters or '—'} · 奇波 {capture.counts.chibos or '—'} · 灵子 {capture.counts.souls or '—'}",
            self._edit_player,
        )
        self._row(
            "探索",
            f"{capture.exploration.percent if capture.exploration.percent is not None else '—'}% · {len(capture.exploration.regions)} 个区域",
            self._edit_player,
        )
        self._row(
            "角色与养成",
            f"{len(capture.characters)} 名；点编辑去「我的数据 → 角色装备」逐行修改",
            lambda: self.window.go_page("equipment"),
        )
        self._row(
            "奇波 / 灵子",
            f"奇波 {len(capture.chibos)} 只 · 灵子 {len(capture.souls)} 种；去「我的数据 → 名录」编辑",
            lambda: self.window.go_page("roster"),
        )
        self._row(
            "抽卡记录",
            f"{len(capture.records)} 条；去「我的数据 → 抽卡记录」逐条编辑",
            lambda: self.window.go_page("gacha"),
        )

    def _edit_player(self) -> None:
        dialog = PlayerEditDialog(self.state, self)
        if dialog.exec():
            self.window.refresh_all()
            self.build()

    def _maintenance_changed(self, payload: dict[str, Any]) -> None:
        self.state.set_payload_override(payload)
        self.build()
        self.window.toast("导出结果已更新")

    # ---- 构建 ----
    def build(self) -> None:
        result = self.state.payload()
        self._payload = result.get("payload")
        health = data_health(self.state.capture)
        self.errors.clear()
        for error in result.get("errors") or []:
            self.errors.addItem("✗ " + error)
        for warning in health.issues[:10]:
            prefix = "✗ " if warning.severity == "missing" else "!"
            self.errors.addItem(f"{prefix} {warning.label}：{warning.detail}")
        for notice in result.get("notices") or []:
            self.errors.addItem("! " + notice)
        if not self.errors.count():
            self.errors.addItem("✓ 校验通过，可复制或保存 JSON")
        self.summary.setText(" · ".join(result.get("summary") or []))
        if self.state.payload_override is not None:
            self.json_note.setText("手动修改已启用；重新生成会覆盖，点「清除手动修改」恢复自动生成。")
        else:
            self.json_note.setText("")
        self.json.setPlainText(json.dumps(self._payload, ensure_ascii=False, indent=2))
        self._refresh_rows()
        self.preview.set_payload(self._payload)
        self.maintain.set_payload(self._payload)
        capture = self.state.capture
        self.overview.setText(
            f"UID {capture.player.uid or '未识别'} · 角色 {len(capture.characters)} · "
            f"奇波 {len(capture.chibos)} · 灵子 {len(capture.souls)} · 抽卡 {len(capture.records)} 条"
        )

    def refresh(self) -> None:
        self.build()

    # ---- 高级 JSON ----
    def apply_json(self) -> None:
        text = self.json.toPlainText().strip()
        if not text:
            self.window.toast("JSON 为空")
            return
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as error:
            QMessageBox.warning(self, "JSON 格式错误", f"第 {error.lineno} 行：{error.msg}")
            return
        errors = _validate_override(payload)
        if errors:
            QMessageBox.warning(self, "JSON 校验失败", "\n".join(errors))
            return
        self.state.set_payload_override(payload)
        self.window.toast("已应用手动 JSON 修改")
        self.build()

    def clear_override(self) -> None:
        self.state.clear_payload_override()
        self.window.toast("已恢复自动生成")
        self.build()

    # ---- 导出动作 ----
    def _copy(self) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(json.dumps(self._payload, ensure_ascii=False, indent=2))
        self.window.toast("JSON 已复制")
    def _save(self) -> None:
        if not self._payload:
            self.build()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "保存导入 JSON",
            str(Path(self.window.settings.last_dir or str(Path.home())) / "xingyuan-import.json"),
            "JSON (*.json)",
        )
        if path:
            Path(path).write_text(json.dumps(self._payload, ensure_ascii=False, indent=2), encoding="utf-8")
            self.window.toast(f"已保存到 {path}")
