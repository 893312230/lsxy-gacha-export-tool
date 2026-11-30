"""数据编辑对话框：玩家、角色、奇波、灵子、探索区域、抽卡记录。"""

from __future__ import annotations

from typing import Any, Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..model import Character, Chibo, GachaRecord, Region, Soul
from ..normalize import enhancement_score
from ..service import character_options, chibo_options, soul_options


def _combo(labels: Iterable[str], *, current: str = "") -> QComboBox:
    combo = QComboBox()
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    combo.addItems(list(labels))
    completer = combo.completer()
    if completer is not None:
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    if current:
        combo.setCurrentText(current)
    return combo


def _buttons(dialog: QDialog) -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Save).setText("保存")
    box.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


def _line(value: Any = "") -> QLineEdit:
    widget = QLineEdit("" if value is None else str(value))
    return widget


class PlayerEditDialog(QDialog):
    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.setWindowTitle("编辑玩家信息")
        self.resize(440, 520)
        layout = QVBoxLayout(self)
        player = state.capture.player

        form = QFormLayout()
        self.uid = _line(player.uid)
        self.uid.setPlaceholderText("5~20 位数字")
        self.nickname = _line(player.nickname)
        self.play_days = QSpinBox()
        self.play_days.setRange(-1, 100000)
        self.play_days.setSpecialValueText("未采集")
        self.play_days.setValue(player.play_days if player.play_days is not None else -1)
        form.addRow("UID", self.uid)
        form.addRow("昵称", self.nickname)
        form.addRow("降临天数", self.play_days)
        layout.addLayout(form)

        counts_box = QGroupBox("拥有数量")
        counts_form = QFormLayout(counts_box)
        self.counts: dict[str, QSpinBox] = {}
        for key, label in (("characters", "角色"), ("chibos", "奇波"), ("souls", "灵子")):
            spin = QSpinBox()
            spin.setRange(-1, 100000)
            spin.setSpecialValueText("未采集")
            value = getattr(state.capture.counts, key)
            spin.setValue(value if value is not None else -1)
            self.counts[key] = spin
            counts_form.addRow(label, spin)
        layout.addWidget(counts_box)

        explore_box = QGroupBox("探索")
        explore_form = QFormLayout(explore_box)
        self.percent = QDoubleSpinBox()
        self.percent.setRange(-1, 100)
        self.percent.setDecimals(1)
        self.percent.setSpecialValueText("未采集")
        self.percent.setValue(state.capture.exploration.percent if state.capture.exploration.percent is not None else -1)
        self.level = QSpinBox()
        self.level.setRange(-1, 999)
        self.level.setSpecialValueText("未采集")
        self.level.setValue(state.capture.exploration.level if state.capture.exploration.level is not None else -1)
        explore_form.addRow("全局探索度 %", self.percent)
        explore_form.addRow("探索等级", self.level)
        layout.addWidget(explore_box)
        layout.addStretch(1)
        layout.addWidget(_buttons(self))

    def accept(self) -> None:  # noqa: N802
        uid = self.uid.text().strip()
        if uid and (not uid.isdigit() or len(uid) > 20):
            QMessageBox.warning(self, "UID 格式", "UID 必须是 1~20 位数字，或留空。")
            return
        self.state.set_profile(
            uid=uid,
            nickname=self.nickname.text().strip(),
        )
        if self.play_days.value() < 0:
            self.state.capture.player.play_days = None
        else:
            self.state.capture.player.play_days = self.play_days.value()
        for key, spin in self.counts.items():
            self.state.set_count(key, None if spin.value() < 0 else spin.value())
        self.state.set_exploration(
            percent=None if self.percent.value() < 0 else self.percent.value(),
            level=None if self.level.value() < 0 else self.level.value(),
        )
        super().accept()


class CharacterEditDialog(QDialog):
    SKILLS = ("1", "2", "3", "4", "5")
    STATS = (
        ("hp", "生命"),
        ("atk", "攻击"),
        ("def", "防御"),
        ("breakPower", "破韧值"),
        ("critRate", "暴击率"),
        ("overlimit", "超限强度"),
    )

    def __init__(self, state, character: Character, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.character = character
        self.setWindowTitle("编辑角色与养成")
        self.resize(560, 640)
        layout = QVBoxLayout(self)
        options = character_options()
        self._labels = {f"{item['name']}  ({item['bid']})": item for item in options}
        self._by_bid = {item["bid"]: label for label, item in self._labels.items()}

        identity = QFormLayout()
        self.role = _combo(self._labels, current=self._by_bid.get(character.bid, ""))
        self.role.setPlaceholderText("搜索角色名/BID")
        self.name = _line(character.name)
        self.level = QSpinBox()
        self.level.setRange(1, 90)
        self.level.setValue(character.level or 1)
        self.rank = QSpinBox()
        self.rank.setRange(0, 6)
        self.rank.setValue(character.rank or 0)
        self.bond = QSpinBox()
        self.bond.setRange(0, 10)
        self.bond.setValue(character.bond or 0)
        self.spirit = QCheckBox("灵基已激活")
        self.spirit.setChecked(bool(character.spirit))
        identity.addRow("角色（可搜索）", self.role)
        identity.addRow("名称", self.name)
        identity.addRow("等级", self.level)
        identity.addRow("突破", self.rank)
        identity.addRow("好感", self.bond)
        identity.addRow("", self.spirit)
        layout.addLayout(identity)

        equip_box = QGroupBox("装备强化（自制评分）")
        equip = QFormLayout(equip_box)
        self.weapon = QSpinBox()
        self.weapon.setRange(0, 80)
        self.weapon.setValue(character.weapon or 0)
        self.armor = QSpinBox()
        self.armor.setRange(0, 90)
        self.armor.setValue(character.armor or 0)
        self.score = QSpinBox()
        self.score.setRange(0, 110)
        self.score.setValue(character.equip_score if character.equip_score is not None else 0)
        auto = QPushButton("按 +N 重算")
        auto.setProperty("variant", "ghost")
        auto.clicked.connect(self._recompute_score)
        score_row = QHBoxLayout()
        score_row.addWidget(self.score)
        score_row.addWidget(auto)
        equip.addRow("武器 +N", self.weapon)
        equip.addRow("防具 +N", self.armor)
        equip.addRow("养成评分", score_row)
        layout.addWidget(equip_box)

        skills_box = QGroupBox("战斗技能（0 = 未采集，10 = Max）")
        skills = QHBoxLayout(skills_box)
        self.skills: dict[str, QSpinBox] = {}
        for index, key in enumerate(self.SKILLS):
            spin = QSpinBox()
            spin.setRange(0, 10)
            spin.setSpecialValueText("—")
            spin.setPrefix(f"{index + 1}: ")
            spin.setValue(int(character.skill_levels.get(key) or 0))
            self.skills[key] = spin
            skills.addWidget(spin)
        layout.addWidget(skills_box)

        stats_box = QGroupBox("六维（留空表示未采集）")
        stats = QFormLayout(stats_box)
        self.stats: dict[str, QLineEdit] = {}
        for key, label in self.STATS:
            value = character.stats.get(key)
            field = _line("" if value is None else value)
            self.stats[key] = field
            stats.addRow(label, field)
        layout.addWidget(stats_box)
        layout.addStretch(1)
        layout.addWidget(_buttons(self))

    def _recompute_score(self) -> None:
        score = enhancement_score(self.weapon.value(), self.armor.value())
        self.score.setValue(score or 0)

    def _selected_role(self) -> dict[str, str] | None:
        return self._labels.get(self.role.currentText().strip())

    def accept(self) -> None:  # noqa: N802
        role = self._selected_role()
        bid = role["bid"] if role else self.character.bid
        name = role["name"] if role else self.name.text().strip()
        if not name:
            QMessageBox.warning(self, "角色", "请选择或填写角色名称。")
            return
        skill_levels = {key: spin.value() for key, spin in self.skills.items() if spin.value() > 0}
        stats: dict[str, Any] = {}
        for key, field in self.stats.items():
            text = field.text().strip()
            if not text:
                continue
            try:
                stats[key] = float(text) if "." in text else int(text)
            except ValueError:
                QMessageBox.warning(self, "六维", f"{key} 必须是数字。")
                return
        self.state.edit_character(
            self.character,
            bid=bid,
            name=name,
            level=self.level.value(),
            rank=self.rank.value(),
            bond=self.bond.value(),
            spirit=self.spirit.isChecked(),
            weapon=self.weapon.value(),
            armor=self.armor.value(),
            equip_score=self.score.value(),
            skill_levels=skill_levels,
            stats=stats,
        )
        super().accept()


class SoulEditDialog(QDialog):
    def __init__(self, state, soul: Soul, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.soul = soul
        self.setWindowTitle("编辑灵子")
        self.resize(420, 280)
        layout = QVBoxLayout(self)
        options = soul_options()
        self._labels = {f"{item['name']}  ({item['id']})": item for item in options}
        self._by_id = {item["id"]: label for label, item in self._labels.items()}
        form = QFormLayout()
        self.soul_id = _combo(self._labels, current=self._by_id.get(soul.id, ""))
        self.name = _line(soul.name)
        self.level = QSpinBox()
        self.level.setRange(0, 100)
        self.level.setValue(soul.level or 0)
        self.advance = QSpinBox()
        self.advance.setRange(0, 100)
        self.advance.setValue(soul.advance or 0)
        form.addRow("灵子（可搜索）", self.soul_id)
        form.addRow("名称", self.name)
        form.addRow("等级", self.level)
        form.addRow("进阶", self.advance)
        layout.addLayout(form)
        layout.addStretch(1)
        layout.addWidget(_buttons(self))

    def accept(self) -> None:  # noqa: N802
        entry = self._labels.get(self.soul_id.currentText().strip())
        soul_id = entry["id"] if entry else self.soul.id
        name = entry["name"] if entry else self.name.text().strip()
        if not soul_id and not name:
            QMessageBox.warning(self, "灵子", "请选择或填写灵子。")
            return
        self.state.edit_soul(self.soul, id=soul_id, name=name, level=self.level.value(), advance=self.advance.value())
        super().accept()


class ChiboEditDialog(QDialog):
    def __init__(self, state, chibo: Chibo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.chibo = chibo
        self.setWindowTitle("编辑奇波")
        self.resize(420, 240)
        layout = QVBoxLayout(self)
        options = chibo_options()
        self._labels = {f"{item['name']}  ({item['id']})": item for item in options}
        self._by_id = {item["id"]: label for label, item in self._labels.items()}
        form = QFormLayout()
        self.config_id = _combo(self._labels, current=self._by_id.get(chibo.config_id, ""))
        self.name = _line(chibo.name)
        self.level = QSpinBox()
        self.level.setRange(0, 30)
        self.level.setValue(chibo.level or 0)
        form.addRow("奇波（可搜索）", self.config_id)
        form.addRow("名称", self.name)
        form.addRow("等级", self.level)
        layout.addLayout(form)
        layout.addStretch(1)
        layout.addWidget(_buttons(self))

    def accept(self) -> None:  # noqa: N802
        entry = self._labels.get(self.config_id.currentText().strip())
        config_id = entry["id"] if entry else self.chibo.config_id
        name = entry["name"] if entry else self.name.text().strip()
        if not config_id and not name:
            QMessageBox.warning(self, "奇波", "请选择或填写奇波。")
            return
        self.state.edit_chibo(self.chibo, config_id=config_id, name=name, level=self.level.value())
        super().accept()


class RegionEditDialog(QDialog):
    def __init__(self, region: Region, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.region = region
        self.setWindowTitle("编辑探索区域")
        self.resize(400, 260)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = _line(region.name)
        self.percent = QDoubleSpinBox()
        self.percent.setRange(0, 100)
        self.percent.setDecimals(1)
        self.percent.setValue(region.percent or 0)
        self.level = QSpinBox()
        self.level.setRange(0, 100)
        self.level.setValue(region.level or 0)
        self.missions_done = QSpinBox()
        self.missions_done.setRange(0, 100000)
        self.missions_done.setValue(region.missions_done or 0)
        self.missions_total = QSpinBox()
        self.missions_total.setRange(0, 100000)
        self.missions_total.setValue(region.missions_total or 0)
        form.addRow("区域名", self.name)
        form.addRow("探索度 %", self.percent)
        form.addRow("等级", self.level)
        form.addRow("已完成任务", self.missions_done)
        form.addRow("任务总数", self.missions_total)
        layout.addLayout(form)
        layout.addStretch(1)
        layout.addWidget(_buttons(self))

    def accept(self) -> None:  # noqa: N802
        name = self.name.text().strip()
        if not name:
            QMessageBox.warning(self, "区域", "区域名不能为空。")
            return
        self.region.name = name
        self.region.map_id = f"name:{name}"
        self.region.percent = self.percent.value()
        self.region.level = self.level.value()
        self.region.missions_done = self.missions_done.value() or None
        self.region.missions_total = self.missions_total.value() or None
        super().accept()


class GachaRecordEditDialog(QDialog):
    POOLS = (
        ("桃笺为契", "xianding"),
        ("绯影入怀", "jidian"),
        ("始源观测", "newbie"),
        ("恒常观测", "char-standard"),
        ("恒序观测", "soul-standard"),
    )

    def __init__(self, state, record: GachaRecord, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.record = record
        self.setWindowTitle("编辑抽卡记录")
        self.resize(460, 360)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.time = _line(record.gacha_time)
        self.time.setPlaceholderText("如 2026-11-26T12:53+08:00")
        self.pool = QComboBox()
        for label, pool_id in self.POOLS:
            self.pool.addItem(label, pool_id)
        current = next((index for index, (_label, pool_id) in enumerate(self.POOLS) if pool_id == record.pool_id), 0)
        self.pool.setCurrentIndex(current)
        self.item_type = QComboBox()
        self.item_type.addItem("角色", 1)
        self.item_type.addItem("灵子", 9)
        self.item_type.setCurrentIndex(0 if record.item_type == 1 else 1)
        self.item_name = _line(record.item_name)
        self.item_id = _line(record.item_id)
        self.rarity = QSpinBox()
        self.rarity.setRange(3, 5)
        self.rarity.setValue(record.rarity)
        self.is_up = QCheckBox("UP 对象")
        self.is_up.setChecked(bool(record.is_up))
        form.addRow("抽卡时间", self.time)
        form.addRow("卡池", self.pool)
        form.addRow("类型", self.item_type)
        form.addRow("名称", self.item_name)
        form.addRow("物品 ID", self.item_id)
        form.addRow("稀有度", self.rarity)
        form.addRow("", self.is_up)
        layout.addLayout(form)
        layout.addStretch(1)
        layout.addWidget(_buttons(self))

    def accept(self) -> None:  # noqa: N802
        name = self.item_name.text().strip()
        if not name:
            QMessageBox.warning(self, "记录", "物品名称不能为空。")
            return
        self.state.edit_record(
            self.record,
            gacha_time=self.time.text().strip(),
            gacha_time_raw=None,
            pool_id=self.pool.currentData(),
            item_type=self.item_type.currentData(),
            item_name=name,
            item_id=self.item_id.text().strip(),
            rarity=self.rarity.value(),
            is_up=self.is_up.isChecked(),
        )
        super().accept()


__all__ = [
    "ChiboEditDialog",
    "CharacterEditDialog",
    "GachaRecordEditDialog",
    "PlayerEditDialog",
    "RegionEditDialog",
    "SoulEditDialog",
]
