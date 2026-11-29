"""角色-装备页解析：角色名、武器/防具强化等级，可选的六维面板。

M0 实机确认：当前 UI **没有「装备评分」**，只有武器/防具的 ``+N`` 强化等级；
空装备槽没有 ``+N``，但页面右下有「一键装备」按钮，以此把空槽确定为 ``+0``。
``score`` 解析保留，供后续深度模式/旧截图兼容。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..dictionaries import DictionarySet
from ..ocr import Box, find_box, right_of

SCORE_RE = re.compile(r"(?:装备评分|评分)\s*[:：]?\s*(\d{1,5})")
NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
STAT_LABELS = {
    "生命": "hp",
    "攻击": "atk",
    "防御": "def",
    "破韧值": "breakPower",
    "暴击率": "critRate",
    "超限强度": "overlimit",
}
UI_TEXT_BLACKLIST = (
    "装备评分",
    "评分",
    "详情",
    "星赐",
    "装备",
    "定弦",
    "资料",
    "等级",
    "突破",
)
# 「一键装备」只在角色-装备页出现；用它判断当前确实是装备页，
# 这样空装备槽（页面上没有任何 +N）才能确定记为 +0，而不是误判成未采集。
EQUIP_PAGE_ANCHORS = ("一键装备",)


@dataclass
class EquipmentResult:
    character_name: str | None = None
    character_bid: str | None = None
    score: int | None = None
    weapon: int | None = None
    armor: int | None = None
    stats: dict[str, Any] = field(default_factory=dict)
    low_confidence: list[str] = field(default_factory=list)


def _number(text: str) -> float | None:
    match = NUMBER_RE.search(text or "")
    if not match:
        return None
    return float(match.group(0))


def parse_score(boxes: list[Box]) -> int | None:
    for anchor in boxes:
        match = SCORE_RE.search(anchor["text"])
        if match:
            return int(match.group(1))
    for label in ("装备评分", "评分"):
        anchor = find_box(boxes, label)
        if not anchor:
            continue
        value = right_of(boxes, anchor)
        if value:
            number = _number(value["text"])
            if number is not None:
                return int(number)
    return None


def parse_stats(boxes: list[Box]) -> dict[str, Any]:
    stats: dict[str, Any] = {}
    for label, key in STAT_LABELS.items():
        anchor = find_box(boxes, label, exact=True)
        if not anchor:
            continue
        value = right_of(boxes, anchor)
        if not value:
            continue
        number = _number(value["text"])
        if number is None:
            continue
        stats[key] = number if key == "critRate" else int(number)
    return stats


def guess_character(
    boxes: list[Box], dicts: DictionarySet
) -> tuple[str | None, str | None, float]:
    """在页面文字里找最可能的角色名（词典精确/前缀命中优先）。"""
    best: tuple[str | None, str | None, float] = (None, None, 0.0)
    for box in boxes:
        text = box["text"].strip().strip("「」")
        if not text or len(text) < 2 or len(text) > 12 or any(word in text for word in UI_TEXT_BLACKLIST):
            continue
        match = dicts.match("characters", text)
        if match.entry and match.score > best[2]:
            best = (match.name, match.id, match.score)
    return best


PLUS_RE = re.compile(r"^\s*\+\s*(\d{1,3})\s*$")


def parse_plus_levels(boxes: list[Box]) -> tuple[int | None, int | None]:
    """装备总览页的两个强化等级（武器、防具）。"""
    hits = []
    for box in boxes:
        match = PLUS_RE.match(box["text"])
        if match:
            hits.append((box["y"], box["x"], int(match.group(1))))
    hits.sort()
    weapon = hits[0][2] if len(hits) >= 1 else None
    armor = hits[1][2] if len(hits) >= 2 else None
    return weapon, armor


def is_equipment_page(boxes: list[Box]) -> bool:
    return any(find_box(boxes, anchor) for anchor in EQUIP_PAGE_ANCHORS)


def parse_equipment_page(boxes: list[Box], dicts: DictionarySet) -> EquipmentResult:
    result = EquipmentResult()
    result.weapon, result.armor = parse_plus_levels(boxes)
    if is_equipment_page(boxes):
        # 空槽没有任何 +N 文本，按未强化(+0)记录；有装备的角色仍有 +N 可解析。
        if result.weapon is None:
            result.weapon = 0
        if result.armor is None:
            result.armor = 0
    name, bid, score = guess_character(boxes, dicts)
    result.character_name = name
    result.character_bid = bid
    if score < 90:
        result.low_confidence.append("character.name")
    result.score = parse_score(boxes)
    result.stats = parse_stats(boxes)
    return result
