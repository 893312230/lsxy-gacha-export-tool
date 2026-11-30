"""客户端各功能页面。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..model import GachaRecord, Region
from ..normalize import collection_status, enhancement_score
from ..service import character_options, chibo_options, soul_options
from . import theme
from .editors import (
    CharacterEditDialog,
    ChiboEditDialog,
    GachaRecordEditDialog,
    RegionEditDialog,
    SoulEditDialog,
)
from .state import CaptureState
from .widgets import ImageStrip

IMAGE_FILTER = "图片 (*.png *.jpg *.jpeg *.webp *.bmp)"
SCREEN_LABELS = {
    "profile": "名片",
    "equipment": "装备",
    "character": "角色详情",
    "bag": "数量",
    "souls": "灵子",
    "chibos": "奇波",
    "exploration": "探索",
    "gacha": "抽卡",
}


def _search_combo(labels: list[str]) -> QComboBox:
    """可输入过滤的下拉框（角色/奇波/灵子数量较多）。"""
    combo = QComboBox()
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    combo.addItems(labels)
    completer = combo.completer()
    if completer is not None:
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    return combo


def _skill_text(skill_levels: dict[str, int]) -> str:
    if not skill_levels:
        return "—"
    parts = []
    for key in sorted(skill_levels, key=lambda item: int(item) if str(item).isdigit() else 99):
        value = skill_levels[key]
        parts.append("Max" if value >= 10 else str(value))
    return "/".join(parts)


def _display_time(value: str) -> str:
    """ISO 时间 -> 本地可读的 YYYY-MM-DD HH:MM。"""
    text = (value or "").strip()
    if not text:
        return ""
    try:
        from datetime import datetime

        parsed = datetime.fromisoformat(text)
        return parsed.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return text.replace("T", " ")[:16]


def _scrollable(inner: QWidget) -> QWidget:
    from PySide6.QtWidgets import QScrollArea

    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(inner)
    return area


def _card(title: str, hint: str | None = None) -> tuple[QGroupBox, QVBoxLayout]:
    box = QGroupBox(title)
    layout = QVBoxLayout(box)
    layout.setContentsMargins(14, 16, 14, 12)
    layout.setSpacing(8)
    if hint:
        label = QLabel(hint)
        label.setObjectName("PageHint")
        label.setWordWrap(True)
        layout.addWidget(label)
    return box, layout


def _table(columns: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(38)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.horizontalHeader().setStretchLastSection(True)
    table.horizontalHeader().setDefaultSectionSize(110)
    return table


class Page(QWidget):
    def __init__(self, state: CaptureState, window: Any) -> None:
        super().__init__()
        self.state = state
        self.window = window

    def refresh(self) -> None:  # pragma: no cover - GUI 回调
        pass


class ProfilePage(Page):
    def __init__(self, state: CaptureState, window: Any) -> None:
        super().__init__(state, window)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(12)
        title = QLabel("名片 / 玩家信息")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        box, form = _card("玩家信息", "UID 与昵称优先用识别结果；识别不到可手动填写，昵称留空时导出使用默认「星临者」。")
        self.uid = QLineEdit()
        self.uid.setPlaceholderText("如 10000000001")
        self.nickname = QLineEdit()
        self.nickname.setPlaceholderText("如 非酋的眼泪")
        row = QFormLayout()
        row.addRow("UID", self.uid)
        row.addRow("昵称", self.nickname)
        form.addLayout(row)
        self.uid.editingFinished.connect(self._save)
        self.nickname.editingFinished.connect(self._save)

        buttons = QHBoxLayout()
        pick = QPushButton("选择名片截图识别")
        pick.clicked.connect(self._pick)
        detect = QPushButton("从已有截图识别")
        detect.setProperty("variant", "ghost")
        detect.clicked.connect(self._from_existing)
        buttons.addWidget(pick)
        buttons.addWidget(detect)
        buttons.addStretch(1)
        form.addLayout(buttons)
        self.status = QLabel()
        self.status.setObjectName("Muted")
        form.addWidget(self.status)
        layout.addWidget(box)

        strip_box, strip_layout = _card("名片截图", "双击缩略图可放大查看 OCR 框。")
        self.strip = ImageStrip()
        self.strip.previewRequested.connect(self.window.preview_image)
        strip_layout.addWidget(self.strip)
        layout.addWidget(strip_box, 1)
        outer.addWidget(_scrollable(body))

    def _pick(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择名片截图", self.window.settings.last_dir, IMAGE_FILTER)
        if paths:
            self.window.run_parse(paths[:3], mode="single", screen="profile")

    def _from_existing(self) -> None:
        paths = [item.path for item in self.state.images if item.screen in (None, "profile")]
        if not paths:
            self.window.toast("还没有名片/主界面截图")
            return
        self.window.run_parse(paths, mode="single", screen="profile")

    def _save(self) -> None:
        self.state.set_profile(
            uid=self.uid.text().strip(),
            nickname=self.nickname.text().strip(),
        )
        self.window.refresh_all(except_page=self)

    def refresh(self) -> None:
        player = self.state.capture.player
        for widget, value in ((self.uid, player.uid), (self.nickname, player.nickname)):
            widget.blockSignals(True)
            widget.setText(value or "")
            widget.blockSignals(False)
        self.status.setText("信息已就绪" if player.uid else "建议补填 UID")
        self.strip.set_images([item for item in self.state.images if item.screen in ("profile", None)])


class EquipmentPage(Page):
    def __init__(self, state: CaptureState, window: Any) -> None:
        super().__init__(state, window)
        self._options = character_options()
        self._by_label = {f"{item['name']}  ({item['bid']})": item for item in self._options}
        self._by_bid = {item["bid"]: label for label, item in self._by_label.items()}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(12)
        title = QLabel("角色装备")
        title.setObjectName("PageTitle")
        hint = QLabel("每个角色截一张「装备」页；装备页不显示角色名，识别后请在表格里选择角色。空槽记为 +0。")
        hint.setObjectName("PageHint")
        hint.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        pick = QPushButton("添加装备截图")
        pick.clicked.connect(self._pick)
        remove = QPushButton("删除选中角色")
        remove.setProperty("variant", "ghost")
        remove.clicked.connect(self._remove)
        buttons.addWidget(pick)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.table = _table(["角色", "武器 +N", "防具 +N", "养成评分", "来源"])
        self.table.setMinimumHeight(320)
        self.table.doubleClicked.connect(self._edit_row)
        layout.addWidget(self.table, 1)

        strip_box, strip_layout = _card("装备截图")
        self.strip = ImageStrip()
        self.strip.previewRequested.connect(self.window.preview_image)
        strip_layout.addWidget(self.strip)
        layout.addWidget(strip_box)
        outer.addWidget(_scrollable(body))

    def _pick(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择装备页截图", self.window.settings.last_dir, IMAGE_FILTER)
        if paths:
            self.window.run_parse(paths, mode="single", screen="equipment")

    def _remove(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self.state.capture.characters):
            self.state.remove_character_at(row)
            self.window.refresh_all(except_page=self)

    def _edit_row(self) -> None:
        row = self.table.currentRow()
        characters = self.state.capture.characters
        if not (0 <= row < len(characters)):
            return
        dialog = CharacterEditDialog(self.state, characters[row], self)
        if dialog.exec():
            self.window.refresh_all(except_page=self)
            self.window.toast("角色已更新")

    def _assign(self, row: int, label: str) -> None:
        if row >= len(self.state.capture.characters):
            return
        entry = self._by_label.get(label)
        if not entry:
            return
        self.state.set_character_bid(self.state.capture.characters[row], entry["bid"], entry["name"])
        self.window.refresh_all(except_page=self)

    def _level_changed(self, row: int, column: int, value: int) -> None:
        characters = self.state.capture.characters
        if row >= len(characters):
            return
        character = characters[row]
        if column == 1:
            character.weapon = value
        else:
            character.armor = value
        character.equip_score = enhancement_score(character.weapon, character.armor)
        self.window.refresh_all(except_page=self)

    def refresh(self) -> None:
        characters = self.state.capture.characters
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(characters))
        for row, character in enumerate(characters):
            combo = QComboBox()
            combo.setEditable(False)
            combo.addItem("未指定")
            for label in self._by_label:
                combo.addItem(label)
            current = self._by_bid.get(character.bid) if character.bid else None
            combo.blockSignals(True)
            combo.setCurrentText(current if current in self._by_label else "未指定")
            combo.blockSignals(False)
            combo.currentTextChanged.connect(lambda text, r=row: self._assign(r, text))
            self.table.setCellWidget(row, 0, combo)

            weapon = QSpinBox()
            weapon.setRange(0, 99)
            weapon.setValue(character.weapon or 0)
            weapon.valueChanged.connect(lambda value, r=row: self._level_changed(r, 1, value))
            self.table.setCellWidget(row, 1, weapon)

            armor = QSpinBox()
            armor.setRange(0, 99)
            armor.setValue(character.armor or 0)
            armor.valueChanged.connect(lambda value, r=row: self._level_changed(r, 2, value))
            self.table.setCellWidget(row, 2, armor)

            score = enhancement_score(character.weapon, character.armor)
            self.table.setItem(row, 3, QTableWidgetItem("—" if score is None else str(score)))
            source = self.state.capture.provenance.screens.get("equipment", [])
            self.table.setItem(row, 4, QTableWidgetItem(f"{len(source)} 张截图" if source else "手动"))
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(4, 120)
        self.strip.set_images([item for item in self.state.images if item.screen == "equipment"])


class RosterPage(Page):
    """角色 / 奇波 / 灵子名录：补齐导出需要的拥有与养成数据。

    拥有列表和养成数据在导出时是整段输出，所以这里让用户确认名录是否收齐；
    不完整时导出会跳过对应数据域，避免用部分数据覆盖已有记录。
    """

    def __init__(self, state: CaptureState, window: Any) -> None:
        super().__init__(state, window)
        self._characters = character_options()
        self._char_labels = {f"{item['name']}  ({item['bid']})": item for item in self._characters}
        self._char_by_bid = {item["bid"]: label for label, item in self._char_labels.items()}
        self._chibos = chibo_options()
        self._chibo_labels = {f"{item['name']}  ({item['id']})": item for item in self._chibos}
        self._chibo_by_id = {item["id"]: label for label, item in self._chibo_labels.items()}
        self._souls = soul_options()
        self._soul_labels = {f"{item['name']}  ({item['id']})": item for item in self._souls}
        self._soul_by_id = {item["id"]: label for label, item in self._soul_labels.items()}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(12)
        title = QLabel("角色 / 奇波 / 灵子名录")
        title.setObjectName("PageTitle")
        hint = QLabel(
            "补充导出需要的拥有与养成数据。角色详情页可识别等级与 5 个技能；"
            "灵子/奇波页各识别当前选中项。名录收齐后再勾选「完整」，导出才会包含拥有列表。"
        )
        hint.setObjectName("PageHint")
        hint.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(hint)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_characters(), "角色")
        self.tabs.addTab(self._build_chibos(), "奇波")
        self.tabs.addTab(self._build_souls(), "灵子")
        layout.addWidget(self.tabs, 1)
        outer.addWidget(_scrollable(body))

    # ---- 页面构建 ----
    def _build_characters(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        self.char_add = _search_combo(list(self._char_labels))
        self.char_add.setFixedWidth(260)
        self.char_level = QSpinBox()
        self.char_level.setRange(1, 90)
        self.char_level.setPrefix("Lv.")
        add = QPushButton("添加角色")
        add.clicked.connect(self._add_character)
        pick = QPushButton("识别角色详情截图")
        pick.setProperty("variant", "ghost")
        pick.clicked.connect(lambda: self._pick("character", "选择角色详情截图"))
        clear = QPushButton("清空角色")
        clear.setProperty("variant", "ghost")
        clear.clicked.connect(lambda: self._clear("characters"))
        bar.addWidget(self.char_add)
        bar.addWidget(self.char_level)
        bar.addWidget(add)
        bar.addWidget(pick)
        bar.addStretch(1)
        bar.addWidget(clear)
        layout.addLayout(bar)

        self.char_status = QLabel()
        self.char_status.setObjectName("Muted")
        self.char_status.setWordWrap(True)
        layout.addWidget(self.char_status)

        self.char_table = _table(["角色（可指定）", "识别名", "等级", "技能", "武器", "防具", "操作"])
        self.char_table.setMinimumHeight(300)
        self.char_table.doubleClicked.connect(self._edit_character_row)
        layout.addWidget(self.char_table, 1)

        self.char_complete = QCheckBox("角色名录已完整（允许导出拥有角色与养成）")
        self.char_complete.toggled.connect(lambda value: self._set_complete("characters", value))
        layout.addWidget(self.char_complete)
        return page

    def _build_chibos(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(8)
        bar = QHBoxLayout()
        self.chibo_add = _search_combo(list(self._chibo_labels))
        self.chibo_add.setFixedWidth(260)
        self.chibo_level = QSpinBox()
        self.chibo_level.setRange(1, 30)
        self.chibo_level.setPrefix("Lv.")
        add = QPushButton("添加奇波")
        add.clicked.connect(self._add_chibo)
        pick = QPushButton("识别奇波小屋截图")
        pick.setProperty("variant", "ghost")
        pick.clicked.connect(lambda: self._pick("chibos", "选择奇波小屋截图"))
        clear = QPushButton("清空奇波")
        clear.setProperty("variant", "ghost")
        clear.clicked.connect(lambda: self._clear("chibos"))
        bar.addWidget(self.chibo_add)
        bar.addWidget(self.chibo_level)
        bar.addWidget(add)
        bar.addWidget(pick)
        bar.addStretch(1)
        bar.addWidget(clear)
        layout.addLayout(bar)

        self.chibo_status = QLabel()
        self.chibo_status.setObjectName("Muted")
        self.chibo_status.setWordWrap(True)
        layout.addWidget(self.chibo_status)

        self.chibo_table = _table(["奇波（可指定）", "识别名", "ID", "等级", "操作"])
        self.chibo_table.setMinimumHeight(260)
        self.chibo_table.doubleClicked.connect(self._edit_chibo_row)
        layout.addWidget(self.chibo_table, 1)

        self.chibo_complete = QCheckBox("奇波名录已完整（允许导出拥有奇波）")
        self.chibo_complete.toggled.connect(lambda value: self._set_complete("chibos", value))
        layout.addWidget(self.chibo_complete)
        return page

    def _build_souls(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(8)
        bar = QHBoxLayout()
        self.soul_add = _search_combo(list(self._soul_labels))
        self.soul_add.setFixedWidth(260)
        self.soul_level = QSpinBox()
        self.soul_level.setRange(0, 100)
        self.soul_level.setPrefix("Lv.")
        self.soul_advance = QSpinBox()
        self.soul_advance.setRange(0, 100)
        self.soul_advance.setPrefix("进阶 ")
        add = QPushButton("添加灵子")
        add.clicked.connect(self._add_soul)
        pick = QPushButton("识别灵子背包截图")
        pick.setProperty("variant", "ghost")
        pick.clicked.connect(lambda: self._pick("souls", "选择灵子背包截图"))
        clear = QPushButton("清空灵子")
        clear.setProperty("variant", "ghost")
        clear.clicked.connect(lambda: self._clear("souls"))
        bar.addWidget(self.soul_add)
        bar.addWidget(self.soul_level)
        bar.addWidget(self.soul_advance)
        bar.addWidget(add)
        bar.addWidget(pick)
        bar.addStretch(1)
        bar.addWidget(clear)
        layout.addLayout(bar)

        self.soul_status = QLabel()
        self.soul_status.setObjectName("Muted")
        self.soul_status.setWordWrap(True)
        layout.addWidget(self.soul_status)

        self.soul_table = _table(["灵子（可指定）", "识别名", "ID", "等级", "进阶", "操作"])
        self.soul_table.setMinimumHeight(260)
        self.soul_table.doubleClicked.connect(self._edit_soul_row)
        layout.addWidget(self.soul_table, 1)

        self.soul_complete = QCheckBox("灵子名录已完整（允许导出拥有灵子与养成）")
        self.soul_complete.toggled.connect(lambda value: self._set_complete("souls", value))
        layout.addWidget(self.soul_complete)
        return page

    # ---- 操作 ----
    def _pick(self, screen: str, title: str) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, title, self.window.settings.last_dir, IMAGE_FILTER)
        if not paths:
            return
        self.window.settings.last_dir = str(Path(paths[0]).parent)
        self.window.settings.save()
        self.window.run_parse(paths, mode="single", screen=screen)

    def _set_complete(self, kind: str, value: bool) -> None:
        self.state.set_collection_complete(kind, value)
        self.window.refresh_all(except_page=self)

    def _assign_character(self, character: Any, label: str) -> None:
        entry = self._char_labels.get(label)
        if not entry:
            return
        self.state.set_character_bid(character, entry["bid"], entry["name"])
        self.window.refresh_all(except_page=self)

    def _assign_chibo(self, chibo: Any, label: str) -> None:
        entry = self._chibo_labels.get(label)
        if not entry:
            return
        chibo.config_id = entry["id"]
        chibo.name = entry["name"]
        self.window.refresh_all(except_page=self)

    def _assign_soul(self, soul: Any, label: str) -> None:
        entry = self._soul_labels.get(label)
        if not entry:
            return
        soul.id = entry["id"]
        soul.name = entry["name"]
        self.window.refresh_all(except_page=self)

    def _add_character(self) -> None:
        entry = self._char_labels.get(self.char_add.currentText())
        if not entry:
            return
        self.state.upsert_character(bid=entry["bid"], name=entry["name"], level=self.char_level.value())
        self.window.refresh_all(except_page=self)

    def _add_chibo(self) -> None:
        entry = self._chibo_labels.get(self.chibo_add.currentText())
        if not entry:
            return
        self.state.upsert_chibo(config_id=entry["id"], name=entry["name"], level=self.chibo_level.value())
        self.window.refresh_all(except_page=self)

    def _add_soul(self) -> None:
        entry = self._soul_labels.get(self.soul_add.currentText())
        if not entry:
            return
        self.state.upsert_soul(
            soul_id=entry["id"],
            name=entry["name"],
            level=self.soul_level.value(),
            advance=self.soul_advance.value(),
        )
        self.window.refresh_all(except_page=self)

    def _clear(self, kind: str) -> None:
        labels = {"characters": "角色", "chibos": "奇波", "souls": "灵子"}
        if QMessageBox.question(self, "清空", f"确定清空全部{labels[kind]}记录？") != QMessageBox.StandardButton.Yes:
            return
        getattr(self.state.capture, kind).clear()
        self.window.refresh_all(except_page=self)

    def _edit_character_row(self) -> None:
        row = self.char_table.currentRow()
        characters = self.state.capture.characters
        if not (0 <= row < len(characters)):
            return
        dialog = CharacterEditDialog(self.state, characters[row], self)
        if dialog.exec():
            self.window.refresh_all(except_page=self)

    def _edit_chibo_row(self) -> None:
        row = self.chibo_table.currentRow()
        chibos = self.state.capture.chibos
        if not (0 <= row < len(chibos)):
            return
        dialog = ChiboEditDialog(self.state, chibos[row], self)
        if dialog.exec():
            self.window.refresh_all(except_page=self)

    def _edit_soul_row(self) -> None:
        row = self.soul_table.currentRow()
        souls = self.state.capture.souls
        if not (0 <= row < len(souls)):
            return
        dialog = SoulEditDialog(self.state, souls[row], self)
        if dialog.exec():
            self.window.refresh_all(except_page=self)

    # ---- 刷新 ----
    def refresh(self) -> None:
        status = collection_status(self.state.capture)
        self._refresh_characters(status["characters"])
        self._refresh_chibos(status["chibos"])
        self._refresh_souls(status["souls"])
        for kind, box in (
            ("characters", self.char_complete),
            ("chibos", self.chibo_complete),
            ("souls", self.soul_complete),
        ):
            info = status[kind]
            box.blockSignals(True)
            box.setChecked(bool(info["complete"]))
            # 角色/奇波有背包数量时，没收齐就不允许勾选（勾了也不会覆盖）。
            box.setEnabled(
                kind == "souls"
                or not info["expected"]
                or info["known"] >= info["expected"]
            )
            box.blockSignals(False)

    @staticmethod
    def _status_text(label: str, info: dict[str, Any]) -> str:
        expected = info["expected"]
        progress = f"{info['known']}/{expected}" if expected else str(info["known"])
        if not info["rows"]:
            return f"未采集{label}。"
        if info["complete"]:
            return f"{label} {progress} · 名录完整，导出时会包含{label}拥有/养成。"
        return (
            f"{label} {progress} · 未收齐，导出时不会包含{label}拥有/养成。"
        )

    def _refresh_characters(self, info: dict[str, Any]) -> None:
        characters = self.state.capture.characters
        self.char_status.setText(self._status_text("角色", info))
        self.char_table.setRowCount(0)
        self.char_table.setRowCount(len(characters))
        for row, character in enumerate(characters):
            combo = _search_combo(list(self._char_labels))
            combo.insertItem(0, "未指定")
            combo.blockSignals(True)
            current = self._char_by_bid.get(character.bid) if character.bid else None
            combo.setCurrentText(current if current in self._char_labels else "未指定")
            combo.blockSignals(False)
            combo.currentTextChanged.connect(lambda text, c=character: self._assign_character(c, text))
            self.char_table.setCellWidget(row, 0, combo)
            self.char_table.setItem(row, 1, QTableWidgetItem(character.name or "未识别"))
            level = QTableWidgetItem("—" if character.level is None else str(character.level))
            if character.level is None:
                level.setForeground(QColor(theme.MUTED))
            self.char_table.setItem(row, 2, level)
            self.char_table.setItem(row, 3, QTableWidgetItem(_skill_text(character.skill_levels)))
            self.char_table.setItem(row, 4, QTableWidgetItem("—" if character.weapon is None else f"+{character.weapon}"))
            self.char_table.setItem(row, 5, QTableWidgetItem("—" if character.armor is None else f"+{character.armor}"))
            delete = QPushButton("删除")
            delete.setProperty("variant", "ghost")
            delete.clicked.connect(lambda _=False, c=character: (self.state.remove_character(c), self.window.refresh_all(except_page=self)))
            self.char_table.setCellWidget(row, 6, delete)
        self.char_table.resizeColumnsToContents()
        self.char_table.horizontalHeader().setStretchLastSection(False)
        self.char_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.char_table.setColumnWidth(6, 88)

    def _refresh_chibos(self, info: dict[str, Any]) -> None:
        chibos = self.state.capture.chibos
        self.chibo_status.setText(self._status_text("奇波", info))
        self.chibo_table.setRowCount(0)
        self.chibo_table.setRowCount(len(chibos))
        for row, chibo in enumerate(chibos):
            combo = _search_combo(list(self._chibo_labels))
            combo.insertItem(0, "未指定")
            combo.blockSignals(True)
            current = self._chibo_by_id.get(chibo.config_id) if chibo.config_id else None
            combo.setCurrentText(current if current in self._chibo_labels else "未指定")
            combo.blockSignals(False)
            combo.currentTextChanged.connect(lambda text, c=chibo: self._assign_chibo(c, text))
            self.chibo_table.setCellWidget(row, 0, combo)
            self.chibo_table.setItem(row, 1, QTableWidgetItem(chibo.name or "未识别"))
            self.chibo_table.setItem(row, 2, QTableWidgetItem(chibo.config_id or "—"))
            self.chibo_table.setItem(row, 3, QTableWidgetItem("—" if chibo.level is None else str(chibo.level)))
            delete = QPushButton("删除")
            delete.setProperty("variant", "ghost")
            delete.clicked.connect(lambda _=False, c=chibo: (self.state.remove_chibo(c), self.window.refresh_all(except_page=self)))
            self.chibo_table.setCellWidget(row, 4, delete)
        self.chibo_table.resizeColumnsToContents()
        self.chibo_table.horizontalHeader().setStretchLastSection(False)
        self.chibo_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.chibo_table.setColumnWidth(4, 88)

    def _refresh_souls(self, info: dict[str, Any]) -> None:
        souls = self.state.capture.souls
        self.soul_status.setText(self._status_text("灵子", info))
        self.soul_table.setRowCount(0)
        self.soul_table.setRowCount(len(souls))
        for row, soul in enumerate(souls):
            combo = _search_combo(list(self._soul_labels))
            combo.insertItem(0, "未指定")
            combo.blockSignals(True)
            current = self._soul_by_id.get(soul.id) if soul.id else None
            combo.setCurrentText(current if current in self._soul_labels else "未指定")
            combo.blockSignals(False)
            combo.currentTextChanged.connect(lambda text, c=soul: self._assign_soul(c, text))
            self.soul_table.setCellWidget(row, 0, combo)
            self.soul_table.setItem(row, 1, QTableWidgetItem(soul.name or "未识别"))
            self.soul_table.setItem(row, 2, QTableWidgetItem(soul.id or "—"))
            self.soul_table.setItem(row, 3, QTableWidgetItem("—" if soul.level is None else str(soul.level)))
            self.soul_table.setItem(row, 4, QTableWidgetItem("—" if soul.advance is None else str(soul.advance)))
            delete = QPushButton("删除")
            delete.setProperty("variant", "ghost")
            delete.clicked.connect(lambda _=False, c=soul: (self.state.remove_soul(c), self.window.refresh_all(except_page=self)))
            self.soul_table.setCellWidget(row, 5, delete)
        self.soul_table.resizeColumnsToContents()
        self.soul_table.horizontalHeader().setStretchLastSection(False)
        self.soul_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.soul_table.setColumnWidth(5, 88)


class CountsPage(Page):
    KINDS = (("characters", "角色"), ("chibos", "奇波"), ("souls", "灵子"))

    def __init__(self, state: CaptureState, window: Any) -> None:
        super().__init__(state, window)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(12)
        title = QLabel("拥有数量")
        title.setObjectName("PageTitle")
        hint = QLabel("背包/图鉴页让「库存」或「拥有数量」可见；识别不到可以直接填。")
        hint.setObjectName("PageHint")
        hint.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(hint)

        box, form = _card("数量")
        self.inputs: dict[str, QLineEdit] = {}
        for kind, label in self.KINDS:
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            field = QLineEdit()
            field.setPlaceholderText("未采集")
            field.setFixedWidth(160)
            field.editingFinished.connect(self._save)
            self.inputs[kind] = field
            row.addWidget(field)
            button = QPushButton(f"识别{label}截图")
            button.setProperty("variant", "ghost")
            button.clicked.connect(lambda _=False, k=kind: self._pick(k))
            row.addWidget(button)
            row.addStretch(1)
            form.addLayout(row)
        layout.addWidget(box)

        strip_box, strip_layout = _card("数量截图")
        self.strip = ImageStrip()
        self.strip.previewRequested.connect(self.window.preview_image)
        strip_layout.addWidget(self.strip)
        layout.addWidget(strip_box, 1)
        outer.addWidget(_scrollable(body))

    def _pick(self, kind: str) -> None:
        label = dict(self.KINDS)[kind]
        paths, _ = QFileDialog.getOpenFileNames(self, f"选择{label}数量截图", self.window.settings.last_dir, IMAGE_FILTER)
        if paths:
            self.window.run_parse(paths[:3], mode="single", screen="bag", bag_kind=kind)

    def _save(self) -> None:
        for kind, field in self.inputs.items():
            text = field.text().strip()
            if not text:
                self.state.set_count(kind, None)
            elif text.isdigit():
                self.state.set_count(kind, int(text))
            else:
                self.window.toast("数量只能填数字")
                return
        self.window.refresh_all(except_page=self)

    def refresh(self) -> None:
        counts = self.state.capture.counts
        for kind, field in self.inputs.items():
            value = getattr(counts, kind)
            field.blockSignals(True)
            field.setText("" if value is None else str(value))
            field.blockSignals(False)
        self.strip.set_images([item for item in self.state.images if item.screen == "bag"])


class ExplorationPage(Page):
    def __init__(self, state: CaptureState, window: Any) -> None:
        super().__init__(state, window)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(12)
        title = QLabel("探索")
        title.setObjectName("PageTitle")
        hint = QLabel("冒险地图 → 探索度面板。游戏按子区域统计，全局百分比取区域平均值。")
        hint.setObjectName("PageHint")
        hint.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(hint)

        box, form = _card("探索度")
        form_row = QHBoxLayout()
        form_row.addWidget(QLabel("全局探索度"))
        self.percent = QDoubleSpinBox()
        self.percent.setRange(-1, 100)
        self.percent.setDecimals(1)
        self.percent.setSpecialValueText("未采集")
        self.percent.setValue(-1)
        self.percent.valueChanged.connect(self._save)
        form_row.addWidget(self.percent)
        form_row.addWidget(QLabel("等级"))
        self.level = QSpinBox()
        self.level.setRange(-1, 999)
        self.level.setSpecialValueText("未采集")
        self.level.setValue(-1)
        self.level.valueChanged.connect(self._save)
        form_row.addWidget(self.level)
        pick = QPushButton("识别探索截图")
        pick.clicked.connect(self._pick)
        form_row.addWidget(pick)
        form_row.addStretch(1)
        form.addLayout(form_row)
        layout.addWidget(box)

        table_box, table_layout = _card("区域")
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["区域", "探索度 %", "等级"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemChanged.connect(self._regions_changed)
        self.table.doubleClicked.connect(self._edit_region)
        table_layout.addWidget(self.table)
        buttons = QHBoxLayout()
        add = QPushButton("添加区域")
        add.setProperty("variant", "ghost")
        add.clicked.connect(self._add_region)
        remove = QPushButton("删除选中")
        remove.setProperty("variant", "ghost")
        remove.clicked.connect(self._remove_region)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        table_layout.addLayout(buttons)
        layout.addWidget(table_box, 1)
        outer.addWidget(_scrollable(body))

    def _pick(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择探索截图", self.window.settings.last_dir, IMAGE_FILTER)
        if paths:
            self.window.run_parse(paths[:3], mode="single", screen="exploration")

    def _save(self) -> None:
        percent = None if self.percent.value() < 0 else self.percent.value()
        level = None if self.level.value() < 0 else self.level.value()
        self.state.set_exploration(percent=percent, level=level)
        self.window.refresh_all(except_page=self)

    def _collect_regions(self) -> list[Region]:
        regions = []
        for row in range(self.table.rowCount()):
            name_item = self.table.item(row, 0)
            percent_item = self.table.item(row, 1)
            level_item = self.table.item(row, 2)
            if not name_item or not name_item.text().strip():
                continue
            try:
                percent = float(percent_item.text()) if percent_item and percent_item.text().strip() else None
            except ValueError:
                percent = None
            try:
                level = int(level_item.text()) if level_item and level_item.text().strip() else None
            except ValueError:
                level = None
            name = name_item.text().strip()
            regions.append(Region(map_id=f"name:{name}", name=name, percent=percent, level=level))
        return regions

    def _add_region(self) -> None:
        self.table.insertRow(self.table.rowCount())
        self.table.setItem(self.table.rowCount() - 1, 0, QTableWidgetItem("新区域"))
        self.table.setItem(self.table.rowCount() - 1, 1, QTableWidgetItem("0"))

    def _regions_changed(self, _item: QTableWidgetItem) -> None:
        self.state.set_exploration(
            percent=self.state.capture.exploration.percent,
            level=self.state.capture.exploration.level,
            regions=self._collect_regions(),
        )

    def _remove_region(self) -> None:
        rows = sorted({index.row() for index in self.table.selectedIndexes()}, reverse=True)
        for row in rows:
            self.table.removeRow(row)
        self.state.set_exploration(percent=self.state.capture.exploration.percent, level=self.state.capture.exploration.level, regions=self._collect_regions())
        self.window.refresh_all(except_page=self)

    def _edit_region(self) -> None:
        row = self.table.currentRow()
        regions = self.state.capture.exploration.regions
        if not (0 <= row < len(regions)):
            return
        dialog = RegionEditDialog(regions[row], self)
        if dialog.exec():
            self.state.set_exploration(
                percent=self.state.capture.exploration.percent,
                level=self.state.capture.exploration.level,
                regions=regions,
            )
            self.window.refresh_all(except_page=self)

    def refresh(self) -> None:
        exploration = self.state.capture.exploration
        self.percent.blockSignals(True)
        self.level.blockSignals(True)
        self.percent.setValue(-1 if exploration.percent is None else exploration.percent)
        self.level.setValue(-1 if exploration.level is None else exploration.level)
        self.percent.blockSignals(False)
        self.level.blockSignals(False)
        self.table.blockSignals(True)
        self.table.setRowCount(len(exploration.regions))
        for row, region in enumerate(exploration.regions):
            self.table.setItem(row, 0, QTableWidgetItem(region.name or region.map_id))
            self.table.setItem(row, 1, QTableWidgetItem("" if region.percent is None else str(region.percent)))
            self.table.setItem(row, 2, QTableWidgetItem("" if region.level is None else str(region.level)))
        self.table.blockSignals(False)


class GachaPage(Page):
    POOLS = [
        ("全部", None),
        ("桃笺为契", "xianding"),
        ("绯影入怀", "jidian"),
        ("始源观测", "newbie"),
        ("恒常观测", "char-standard"),
        ("恒序观测", "soul-standard"),
    ]

    def __init__(self, state: CaptureState, window: Any) -> None:
        super().__init__(state, window)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(12)
        title = QLabel("抽卡记录")
        title.setObjectName("PageTitle")
        hint = QLabel("每个卡池每页截一张；同一页重复截图会自动跳过，同名奖励不会被误删。")
        hint.setObjectName("PageHint")
        hint.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        pick = QPushButton("添加抽卡截图")
        pick.clicked.connect(self._pick)
        add = QPushButton("手动补一条")
        add.setProperty("variant", "ghost")
        add.clicked.connect(self._add_record)
        clear = QPushButton("清空记录")
        clear.setProperty("variant", "ghost")
        clear.clicked.connect(self._clear)
        self.filter = QComboBox()
        for label, _ in self.POOLS:
            self.filter.addItem(label)
        self.filter.currentIndexChanged.connect(lambda _index: self.refresh())
        buttons.addWidget(pick)
        buttons.addWidget(add)
        buttons.addWidget(clear)
        buttons.addStretch(1)
        buttons.addWidget(QLabel("卡池"))
        buttons.addWidget(self.filter)
        layout.addLayout(buttons)

        self.summary = QLabel()
        self.summary.setObjectName("Muted")
        layout.addWidget(self.summary)

        self.table = _table(["时间", "类型", "名称", "稀有度", "卡池", "操作"])
        self.table.setMinimumHeight(360)
        self.table.doubleClicked.connect(self._edit_record_row)
        layout.addWidget(self.table, 1)

        strip_box, strip_layout = _card("抽卡截图")
        self.strip = ImageStrip()
        self.strip.previewRequested.connect(self.window.preview_image)
        strip_layout.addWidget(self.strip)
        layout.addWidget(strip_box)
        outer.addWidget(_scrollable(body))

    def _pick(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择抽卡历史截图", self.window.settings.last_dir, IMAGE_FILTER)
        if paths:
            self.window.run_parse(paths, mode="single", screen="gacha")

    def _clear(self) -> None:
        if QMessageBox.question(self, "清空", "确定清空所有抽卡记录？") == QMessageBox.StandardButton.Yes:
            self.state.clear_records()
            self.window.refresh_all()

    def _delete(self, record: GachaRecord) -> None:
        for index, item in enumerate(self.state.capture.records):
            if item is record:
                self.state.remove_record(index)
                break
        else:
            return
        self.window.refresh_all(except_page=self)

    def _visible_records(self) -> list[GachaRecord]:
        pool_id = self.POOLS[self.filter.currentIndex()][1]
        records = [record for record in self.state.capture.records if pool_id is None or record.pool_id == pool_id]
        records.sort(key=lambda record: record.gacha_time, reverse=True)
        return records

    def _add_record(self) -> None:
        pool_id = self.POOLS[self.filter.currentIndex()][1] or "xianding"
        record = GachaRecord(
            gacha_time=datetime.now().strftime("%Y-%m-%dT%H:%M+08:00"),
            pool_id=pool_id,
            item_type=1,
            item_id="",
            rarity=3,
            item_name="",
        )
        self.state.add_record(record)
        dialog = GachaRecordEditDialog(self.state, record, self)
        if dialog.exec():
            self.window.refresh_all(except_page=self)
        else:
            self.state.remove_record(len(self.state.capture.records) - 1)
            self.refresh()

    def _edit_record_row(self) -> None:
        row = self.table.currentRow()
        records = self._visible_records()
        if not (0 <= row < len(records)):
            return
        dialog = GachaRecordEditDialog(self.state, records[row], self)
        if dialog.exec():
            self.window.refresh_all(except_page=self)

    def refresh(self) -> None:
        records = self._visible_records()
        self.table.setRowCount(0)
        self.table.setRowCount(len(records))
        for row, record in enumerate(records):
            pool_name = next((label for label, pid in self.POOLS if pid == record.pool_id), record.pool_id)
            values = [
                _display_time(record.gacha_time),
                "灵子" if record.item_type == 9 else "角色",
                record.item_name or record.item_id,
                "★" * int(record.rarity or 0),
                pool_name,
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if column == 3:
                    cell.setForeground(QColor(theme.GOLD if record.rarity == 5 else theme.TEXT))
                self.table.setItem(row, column, cell)
            delete = QPushButton("删除")
            delete.setProperty("variant", "ghost")
            delete.setFixedHeight(26)
            delete.clicked.connect(lambda _=False, r=record: self._delete(r))
            self.table.setCellWidget(row, 5, delete)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 150)
        self.table.setColumnWidth(5, 88)
        five = sum(1 for record in self.state.capture.records if record.rarity == 5)
        pools = len({record.pool_id for record in self.state.capture.records})
        self.summary.setText(f"共 {len(self.state.capture.records)} 条 · {pools} 个卡池 · 五星 {five} 个")
        self.strip.set_images([item for item in self.state.images if item.screen == "gacha"])
