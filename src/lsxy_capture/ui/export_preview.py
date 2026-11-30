"""导出结果预览与维护组件。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..dictionaries import DictionarySet
from ..service import dictionaries
from . import payload_ops
from .widgets import PageHeader

KIND_IDS = {"characters": "bid", "chibos": "id", "souls": "id"}


def _name_for(kind: str, entity_id: str) -> str:
    try:
        table = dictionaries().tables.get(kind, [])
    except Exception:
        return ""
    for entry in table:
        if str(entry.get(KIND_IDS.get(kind, "id"))) == str(entity_id):
            return str(entry.get("name") or "")
    return ""


def _table(columns: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(34)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _clear(layout: QVBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


class PayloadPreview(QWidget):
    """只读的结构化导出结果。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(4, 4, 4, 4)
        self.body.setSpacing(10)
        scroll.setWidget(body)
        outer.addWidget(scroll)

    def clear(self) -> None:
        _clear(self.body)

    def set_payload(self, payload: dict[str, Any] | None) -> None:
        self.clear()
        if not payload:
            self.body.addWidget(QLabel("暂无可预览的导出结果。"))
            self.body.addStretch(1)
            return
        player = QLabel(
            f"<b>{payload.get('nickname') or '未命名玩家'}</b> · UID {payload.get('uid') or '未识别'}"
            f" · 降临 {payload.get('playerPlayDays') if payload.get('playerPlayDays') is not None else '—'} 天"
        )
        player.setTextFormat(Qt.TextFormat.RichText)
        player.setObjectName("DomainTitle")
        self.body.addWidget(player)
        schema = QLabel(
            f"{payload.get('schemaVersion') or '无 schema'} · {payload.get('kind') or '无 kind'} · "
            f"JSON {len(str(payload))} 字符"
        )
        schema.setObjectName("Muted")
        self.body.addWidget(schema)

        counts = QLabel(
            f"角色 {len(payload.get('ownedCharacterBids') or [])} · "
            f"奇波 {len(payload.get('ownedChiboIds') or [])} · "
            f"灵子 {len(payload.get('ownedSoulIds') or [])} · "
            f"抽卡 {len(payload.get('gachaRecords') or [])} 条"
        )
        counts.setObjectName("Muted")
        self.body.addWidget(counts)
        missing = []
        if not payload.get("ownedCharacterBids") and not payload.get("buildsByCharacterBid"):
            missing.append("角色")
        if not payload.get("ownedChiboIds"):
            missing.append("奇波")
        if not payload.get("ownedSoulIds") and not payload.get("soulBuildsById"):
            missing.append("灵子")
        if "explorationProgress" not in payload and not payload.get("explorations"):
            missing.append("探索")
        if not payload.get("gachaRecords"):
            missing.append("抽卡")
        if missing:
            skipped = QLabel("本次未包含：" + "、".join(missing) + "（未采集、未解锁或已在导出范围关闭）")
            skipped.setObjectName("Muted")
            skipped.setWordWrap(True)
            self.body.addWidget(skipped)

        build_map = payload.get("buildsByCharacterBid") or {}
        char_table = _table(["BID", "名称", "等级", "武器", "防具", "评分"])
        bids = [str(bid) for bid in payload.get("ownedCharacterBids") or []]
        char_table.setRowCount(len(bids))
        for row, bid in enumerate(bids):
            build = build_map.get(bid) or {}
            values = [
                bid,
                _name_for("characters", bid),
                build.get("level"),
                build.get("weapon"),
                build.get("armor"),
                build.get("equipScore"),
            ]
            for col, value in enumerate(values):
                char_table.setItem(row, col, QTableWidgetItem("—" if value is None else str(value)))
        self.body.addWidget(self._section("角色", char_table))

        chibo_table = _table(["ID", "名称"])
        chibos = [str(item) for item in payload.get("ownedChiboIds") or []]
        chibo_table.setRowCount(len(chibos))
        for row, item in enumerate(chibos):
            chibo_table.setItem(row, 0, QTableWidgetItem(item))
            chibo_table.setItem(row, 1, QTableWidgetItem(_name_for("chibos", item)))
        self.body.addWidget(self._section("奇波", chibo_table))

        soul_builds = payload.get("soulBuildsById") or {}
        soul_table = _table(["ID", "名称", "等级", "进阶"])
        souls = [str(item) for item in payload.get("ownedSoulIds") or []]
        soul_table.setRowCount(len(souls))
        for row, item in enumerate(souls):
            build = soul_builds.get(item) or {}
            values = [item, _name_for("souls", item), build.get("level"), build.get("advance")]
            for col, value in enumerate(values):
                soul_table.setItem(row, col, QTableWidgetItem("—" if value is None else str(value)))
        self.body.addWidget(self._section("灵子", soul_table))

        exploration = QLabel(
            f"全局探索 {payload.get('explorationProgress') if payload.get('explorationProgress') is not None else '—'}% · "
            f"{len(payload.get('explorations') or [])} 个区域"
        )
        exploration.setObjectName("Muted")
        self.body.addWidget(self._section("探索", exploration))

        records = payload.get("gachaRecords") or []
        pools = payload.get("gachaPools") or []
        five = sum(1 for record in records if int(record.get("rarity") or 0) == 5)
        summary = QLabel(f"{len(records)} 条记录 · {len(pools)} 个卡池 · 五星 {five}")
        summary.setObjectName("Muted")
        self.body.addWidget(self._section("抽卡", summary))
        record_table = _table(["时间", "卡池", "物品", "星级"])
        preview_rows = records[:50]
        record_table.setRowCount(len(preview_rows))
        for row, record in enumerate(preview_rows):
            stamp = record.get("createTime")
            time_text = ""
            if isinstance(stamp, (int, float)) and stamp:
                try:
                    time_text = datetime.fromtimestamp(stamp / 1000).strftime("%Y-%m-%d %H:%M")
                except (OSError, ValueError):
                    time_text = str(stamp)
            values = [time_text, record.get("poolName"), record.get("itemName"), record.get("rarity")]
            for col, value in enumerate(values):
                record_table.setItem(row, col, QTableWidgetItem("—" if value is None else str(value)))
        if len(records) > len(preview_rows):
            self.body.addWidget(QLabel(f"仅显示前 {len(preview_rows)} 条，完整内容请查看高级 JSON。"))
        self.body.addWidget(self._section("抽卡明细", record_table))
        self.body.addStretch(1)

    @staticmethod
    def _section(title: str, widget: QWidget) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        label = QLabel(title)
        label.setObjectName("DomainTitle")
        layout.addWidget(label)
        layout.addWidget(widget)
        return box


def _int_or(value: Any, default: int = -1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class _PlayerDialog(QDialog):
    def __init__(self, payload: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("编辑导出玩家资料")
        form = QFormLayout(self)
        self.uid = QLineEdit(str(payload.get("uid") or ""))
        self.nickname = QLineEdit(str(payload.get("nickname") or ""))
        self.days = QSpinBox()
        self.days.setRange(-1, 100000)
        self.days.setSpecialValueText("未填写")
        self.days.setValue(_int_or(payload.get("playerPlayDays")))
        self.characters = QSpinBox()
        self.characters.setRange(-1, 100000)
        self.characters.setSpecialValueText("未填写")
        self.characters.setValue(_int_or(payload.get("ownedCharacterCount")))
        self.chibos = QSpinBox()
        self.chibos.setRange(-1, 100000)
        self.chibos.setSpecialValueText("未填写")
        self.chibos.setValue(_int_or(payload.get("ownedChiboCount")))
        self.souls = QSpinBox()
        self.souls.setRange(-1, 100000)
        self.souls.setSpecialValueText("未填写")
        self.souls.setValue(_int_or(payload.get("ownedSoulCount")))
        form.addRow("UID", self.uid)
        form.addRow("昵称", self.nickname)
        form.addRow("降临天数", self.days)
        form.addRow("角色数量", self.characters)
        form.addRow("奇波数量", self.chibos)
        form.addRow("灵子数量", self.souls)
        form.addRow(QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel))

    def fields(self) -> dict[str, Any]:
        def value(spin: QSpinBox) -> int | None:
            return None if spin.value() < 0 else spin.value()

        return {
            "uid": self.uid.text().strip(),
            "nickname": self.nickname.text().strip(),
            "playerPlayDays": value(self.days),
            "ownedCharacterCount": value(self.characters),
            "ownedChiboCount": value(self.chibos),
            "ownedSoulCount": value(self.souls),
        }


class _CharacterDialog(QDialog):
    def __init__(self, bid: str, build: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"编辑角色 {bid}")
        form = QFormLayout(self)
        self.level = QSpinBox()
        self.level.setRange(-1, 200)
        self.level.setSpecialValueText("未填写")
        self.level.setValue(_int_or(build.get("level")))
        self.weapon = QSpinBox()
        self.weapon.setRange(-1, 99)
        self.weapon.setSpecialValueText("未填写")
        self.weapon.setValue(_int_or(build.get("weapon")))
        self.armor = QSpinBox()
        self.armor.setRange(-1, 99)
        self.armor.setSpecialValueText("未填写")
        self.armor.setValue(_int_or(build.get("armor")))
        form.addRow("等级", self.level)
        form.addRow("武器 +N", self.weapon)
        form.addRow("防具 +N", self.armor)
        form.addRow(QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel))

    def fields(self) -> dict[str, Any]:
        def value(spin: QSpinBox) -> int | None:
            return None if spin.value() < 0 else spin.value()

        return {"level": value(self.level), "weapon": value(self.weapon), "armor": value(self.armor)}


class _AddEntryDialog(QDialog):
    def __init__(self, kind: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle({"characters": "添加角色", "chibos": "添加奇波", "souls": "添加灵子"}.get(kind, "添加条目"))
        self.kind = kind
        self.set = dictionaries()
        form = QFormLayout(self)
        self.combo = QComboBox()
        self.combo.setEditable(True)
        self.combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.entries: dict[str, str] = {}
        id_key = KIND_IDS[kind]
        for entry in self.set.tables.get(kind, []):
            entity_id = str(entry.get(id_key) or "")
            name = str(entry.get("name") or "")
            if entity_id and name:
                label = f"{name} · {entity_id}"
                self.combo.addItem(label)
                self.entries[label] = entity_id
        form.addRow("选择", self.combo)
        form.addRow(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel))

    def selected_id(self) -> str:
        text = self.combo.currentText().strip()
        if text in self.entries:
            return self.entries[text]
        return text.rsplit("·", 1)[-1].strip()


class PayloadMaintenance(QWidget):
    """对最终 payload 做单条删除/编辑；所有改动以 changed 信号交给导出页。"""

    changed = Signal(dict)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._payload: dict[str, Any] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(8)
        hint = QLabel("维护的是本次导出结果，不会改源数据；删除/修改后立即反映到预览和 JSON。")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        self.tabs = QTabWidget()
        self.player_label = QLabel("")
        self.player_label.setObjectName("Muted")
        player_tab = QWidget()
        player_layout = QVBoxLayout(player_tab)
        player_layout.addWidget(self.player_label)
        edit_player = QPushButton("编辑玩家/数量")
        edit_player.setProperty("variant", "ghost")
        edit_player.clicked.connect(self._edit_player)
        player_layout.addWidget(edit_player, alignment=Qt.AlignmentFlag.AlignLeft)
        player_layout.addStretch(1)
        self.tabs.addTab(player_tab, "玩家")

        char_tab = QWidget()
        char_layout = QVBoxLayout(char_tab)
        self.char_table = _table(["BID", "名称", "等级", "武器", "防具"])
        char_layout.addWidget(self.char_table)
        char_buttons = QHBoxLayout()
        add = QPushButton("添加角色")
        add.clicked.connect(self._add_character)
        edit = QPushButton("编辑选中")
        edit.setProperty("variant", "ghost")
        edit.clicked.connect(self._edit_character)
        remove = QPushButton("删除选中")
        remove.setProperty("variant", "danger")
        remove.clicked.connect(self._remove_characters)
        clear = QPushButton("清空角色")
        clear.setProperty("variant", "danger")
        clear.clicked.connect(lambda: self._clear_domain("characters", "清空角色"))
        char_buttons.addWidget(add)
        char_buttons.addWidget(edit)
        char_buttons.addWidget(remove)
        char_buttons.addWidget(clear)
        char_buttons.addStretch(1)
        char_layout.addLayout(char_buttons)
        self.tabs.addTab(char_tab, "角色")

        pet_tab = QWidget()
        pet_layout = QVBoxLayout(pet_tab)
        self.chibo_table = _table(["ID", "名称"])
        pet_layout.addWidget(self.chibo_table)
        chibo_buttons = QHBoxLayout()
        add_chibo = QPushButton("添加奇波")
        add_chibo.clicked.connect(lambda: self._add_simple("chibos"))
        del_chibo = QPushButton("删除选中奇波")
        del_chibo.setProperty("variant", "danger")
        del_chibo.clicked.connect(lambda: self._remove_simple("chibos"))
        clear_chibo = QPushButton("清空奇波")
        clear_chibo.setProperty("variant", "danger")
        clear_chibo.clicked.connect(lambda: self._clear_domain("chibos", "清空奇波"))
        chibo_buttons.addWidget(add_chibo)
        chibo_buttons.addWidget(del_chibo)
        chibo_buttons.addWidget(clear_chibo)
        chibo_buttons.addStretch(1)
        pet_layout.addLayout(chibo_buttons)
        self.soul_table = _table(["ID", "名称", "等级", "进阶"])
        pet_layout.addWidget(self.soul_table)
        soul_buttons = QHBoxLayout()
        add_soul = QPushButton("添加灵子")
        add_soul.clicked.connect(lambda: self._add_simple("souls"))
        del_soul = QPushButton("删除选中灵子")
        del_soul.setProperty("variant", "danger")
        del_soul.clicked.connect(lambda: self._remove_simple("souls"))
        clear_soul = QPushButton("清空灵子")
        clear_soul.setProperty("variant", "danger")
        clear_soul.clicked.connect(lambda: self._clear_domain("souls", "清空灵子"))
        soul_buttons.addWidget(add_soul)
        soul_buttons.addWidget(del_soul)
        soul_buttons.addWidget(clear_soul)
        soul_buttons.addStretch(1)
        pet_layout.addLayout(soul_buttons)
        self.tabs.addTab(pet_tab, "奇波 / 灵子")

        explore_tab = QWidget()
        explore_layout = QVBoxLayout(explore_tab)
        self.explore_label = QLabel("")
        self.explore_label.setObjectName("Muted")
        explore_layout.addWidget(self.explore_label)
        self.region_table = _table(["mapId", "名称", "探索度"])
        explore_layout.addWidget(self.region_table)
        explore_buttons = QHBoxLayout()
        edit_percent = QPushButton("编辑全局探索度")
        edit_percent.clicked.connect(self._edit_exploration)
        add_region = QPushButton("添加区域")
        add_region.clicked.connect(self._add_region)
        remove_region = QPushButton("删除选中区域")
        remove_region.setProperty("variant", "danger")
        remove_region.clicked.connect(self._remove_regions)
        clear_region = QPushButton("清空探索")
        clear_region.setProperty("variant", "danger")
        clear_region.clicked.connect(lambda: self._clear_domain("exploration", "清空探索"))
        explore_buttons.addWidget(edit_percent)
        explore_buttons.addWidget(add_region)
        explore_buttons.addWidget(remove_region)
        explore_buttons.addWidget(clear_region)
        explore_buttons.addStretch(1)
        explore_layout.addLayout(explore_buttons)
        self.tabs.addTab(explore_tab, "探索")

        gacha_tab = QWidget()
        gacha_layout = QVBoxLayout(gacha_tab)
        self.gacha_table = _table(["时间", "卡池", "物品", "星级"])
        gacha_layout.addWidget(self.gacha_table)
        gacha_buttons = QHBoxLayout()
        remove = QPushButton("删除选中记录")
        remove.setProperty("variant", "danger")
        remove.clicked.connect(self._remove_records)
        clear = QPushButton("清空抽卡记录")
        clear.setProperty("variant", "danger")
        clear.clicked.connect(self._clear_gacha)
        gacha_buttons.addWidget(remove)
        gacha_buttons.addWidget(clear)
        gacha_buttons.addStretch(1)
        gacha_layout.addLayout(gacha_buttons)
        self.tabs.addTab(gacha_tab, "抽卡")

        outer.addWidget(self.tabs, 1)

    def set_payload(self, payload: dict[str, Any] | None) -> None:
        self._payload = payload_ops.copy_payload(payload or {})
        self._refresh()

    def _refresh(self) -> None:
        payload = self._payload
        if not payload:
            self.player_label.setText("暂无可维护的导出结果。")
            for table in (self.char_table, self.chibo_table, self.soul_table, self.region_table, self.gacha_table):
                table.setRowCount(0)
            return
        self.player_label.setText(
            f"UID {payload.get('uid') or '未识别'} · 昵称 {payload.get('nickname') or '—'} · "
            f"降临 {payload.get('playerPlayDays') if payload.get('playerPlayDays') is not None else '—'} 天"
        )
        build_map = payload.get("buildsByCharacterBid") or {}
        bids = [str(item) for item in payload.get("ownedCharacterBids") or []]
        self.char_table.setRowCount(len(bids))
        for row, bid in enumerate(bids):
            build = build_map.get(bid) or {}
            values = [bid, _name_for("characters", bid), build.get("level"), build.get("weapon"), build.get("armor")]
            for col, value in enumerate(values):
                item = QTableWidgetItem("—" if value is None else str(value))
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, bid)
                self.char_table.setItem(row, col, item)

        chibos = [str(item) for item in payload.get("ownedChiboIds") or []]
        self.chibo_table.setRowCount(len(chibos))
        for row, item in enumerate(chibos):
            cell = QTableWidgetItem(item)
            cell.setData(Qt.ItemDataRole.UserRole, item)
            self.chibo_table.setItem(row, 0, cell)
            self.chibo_table.setItem(row, 1, QTableWidgetItem(_name_for("chibos", item)))

        soul_builds = payload.get("soulBuildsById") or {}
        souls = [str(item) for item in payload.get("ownedSoulIds") or []]
        self.soul_table.setRowCount(len(souls))
        for row, item in enumerate(souls):
            build = soul_builds.get(item) or {}
            values = [item, _name_for("souls", item), build.get("level"), build.get("advance")]
            for col, value in enumerate(values):
                cell = QTableWidgetItem("—" if value is None else str(value))
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, item)
                self.soul_table.setItem(row, col, cell)

        self.explore_label.setText(
            f"全局探索度 {payload.get('explorationProgress') if payload.get('explorationProgress') is not None else '—'}%"
        )
        regions = payload.get("explorations") or []
        self.region_table.setRowCount(len(regions))
        for row, region in enumerate(regions):
            values = [region.get("mapId"), region.get("name"), region.get("percent")]
            for col, value in enumerate(values):
                cell = QTableWidgetItem("—" if value is None else str(value))
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, str(region.get("mapId") or ""))
                self.region_table.setItem(row, col, cell)

        records = payload.get("gachaRecords") or []
        self.gacha_table.setRowCount(len(records))
        for row, record in enumerate(records):
            stamp = record.get("createTime")
            time_text = ""
            if isinstance(stamp, (int, float)) and stamp:
                try:
                    time_text = datetime.fromtimestamp(stamp / 1000).strftime("%Y-%m-%d %H:%M")
                except (OSError, ValueError):
                    time_text = str(stamp)
            values = [time_text, record.get("poolName"), record.get("itemName"), record.get("rarity")]
            for col, value in enumerate(values):
                cell = QTableWidgetItem("—" if value is None else str(value))
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, record)
                self.gacha_table.setItem(row, col, cell)

    def _apply(self, payload: dict[str, Any]) -> None:
        self._payload = payload
        self._refresh()
        self.changed.emit(payload_ops.copy_payload(payload))

    def _edit_player(self) -> None:
        dialog = _PlayerDialog(self._payload, self)
        if dialog.exec():
            self._apply(payload_ops.update_player(self._payload, **dialog.fields()))

    def _selected_bids(self) -> list[str]:
        return [
            str(self.char_table.item(index.row(), 0).data(Qt.ItemDataRole.UserRole))
            for index in self.char_table.selectionModel().selectedRows()
            if self.char_table.item(index.row(), 0) is not None
        ]

    def _selected_ids(self, table: QTableWidget) -> list[str]:
        return [
            str(table.item(index.row(), 0).data(Qt.ItemDataRole.UserRole))
            for index in table.selectionModel().selectedRows()
            if table.item(index.row(), 0) is not None
        ]

    def _add_character(self) -> None:
        dialog = _AddEntryDialog("characters", self)
        if not dialog.exec():
            return
        bid = dialog.selected_id()
        if bid:
            self._apply(payload_ops.add_character(self._payload, bid))

    def _edit_character(self) -> None:
        bids = self._selected_bids()
        if not bids:
            return
        bid = bids[0]
        build = (self._payload.get("buildsByCharacterBid") or {}).get(bid) or {}
        dialog = _CharacterDialog(bid, build, self)
        if dialog.exec():
            self._apply(payload_ops.update_character(self._payload, bid, **dialog.fields()))

    def _remove_characters(self) -> None:
        bids = self._selected_bids()
        if not bids or QMessageBox.question(self, "删除角色", f"从导出结果移除 {len(bids)} 个角色？") != QMessageBox.StandardButton.Yes:
            return
        payload = self._payload
        for bid in bids:
            payload = payload_ops.remove_character(payload, bid)
        self._apply(payload)

    def _add_simple(self, kind: str) -> None:
        dialog = _AddEntryDialog(kind, self)
        if not dialog.exec():
            return
        entity_id = dialog.selected_id()
        if entity_id:
            self._apply(
                payload_ops.add_chibo(self._payload, entity_id)
                if kind == "chibos"
                else payload_ops.add_soul(self._payload, entity_id)
            )

    def _remove_simple(self, kind: str) -> None:
        table = self.chibo_table if kind == "chibos" else self.soul_table
        ids = self._selected_ids(table)
        if not ids or QMessageBox.question(self, "删除条目", f"移除 {len(ids)} 项？") != QMessageBox.StandardButton.Yes:
            return
        payload = self._payload
        for entity_id in ids:
            payload = (
                payload_ops.remove_chibo(payload, entity_id)
                if kind == "chibos"
                else payload_ops.remove_soul(payload, entity_id)
            )
        self._apply(payload)

    def _clear_domain(self, domain: str, label: str) -> None:
        if QMessageBox.question(self, label, f"从导出结果移除全部{label.removeprefix('清空')}？") == QMessageBox.StandardButton.Yes:
            self._apply(payload_ops.clear_domain(self._payload, domain))

    def _edit_exploration(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        value, ok = QInputDialog.getDouble(
            self,
            "全局探索度",
            "百分比（0~100；取消/空表示未采集）：",
            float(self._payload.get("explorationProgress") or 0),
            0,
            100,
            1,
        )
        if ok:
            self._apply(payload_ops.update_exploration(self._payload, value))

    def _add_region(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, "添加探索区域", "区域名：")
        if not ok or not name.strip():
            return
        percent, ok = QInputDialog.getDouble(self, "添加探索区域", "探索度 %：", 0, 0, 100, 1)
        if ok:
            self._apply(payload_ops.add_region(self._payload, name, percent))

    def _remove_regions(self) -> None:
        ids = self._selected_ids(self.region_table)
        if not ids or QMessageBox.question(self, "删除区域", f"移除 {len(ids)} 个区域？") != QMessageBox.StandardButton.Yes:
            return
        payload = self._payload
        for map_id in ids:
            payload = payload_ops.remove_region(payload, map_id)
        self._apply(payload)

    def _remove_records(self) -> None:
        rows = self.gacha_table.selectionModel().selectedRows()
        if not rows or QMessageBox.question(self, "删除抽卡记录", f"移除 {len(rows)} 条记录？") != QMessageBox.StandardButton.Yes:
            return
        payload = self._payload
        selected = sorted((index.row() for index in rows), reverse=True)
        for row in selected:
            cell = self.gacha_table.item(row, 0)
            record = cell.data(Qt.ItemDataRole.UserRole) if cell is not None else None
            record_id = str(record.get("id")) if isinstance(record, dict) and record.get("id") else None
            payload = payload_ops.remove_gacha_record(payload, record_id, row)
            # remove by id already removes one; ensure row fallback for missing ids
        self._apply(payload)

    def _clear_gacha(self) -> None:
        if QMessageBox.question(self, "清空抽卡", "从导出结果移除全部抽卡记录？") == QMessageBox.StandardButton.Yes:
            self._apply(payload_ops.clear_gacha(self._payload))
