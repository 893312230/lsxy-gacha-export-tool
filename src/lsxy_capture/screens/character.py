"""角色详情页解析：角色名、等级、战斗技能等级、六维面板。

详情页与装备页共用右侧面板；「临阶度 / BATTLE SKILL / LEVEL」是详情页专属锚点。
技能图标下方只有 ``Lv.N`` 或 ``Max``，按从左到右的顺序映射到技能 index 1~5
（与小程序 ``characterSkills.js`` 的 index 一致）；``Max`` 记为 10，由小程序按
各技能表长再裁剪（被动只有 1 级，会被裁到 1）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..dictionaries import DictionarySet
from ..ocr import Box, find_box
from .equipment import parse_stats

SKILL_RE = re.compile(r"^(?:Lv\s*[:：.,·]?\s*(\d{1,2})|MAX\.?)$", re.I)
LEVEL_TOKEN_RE = re.compile(r"^(?:LV\.?\s*)?(\d{1,3})$", re.I)
NUMERIC_RE = re.compile(r"^[\d\s./%+\-]+$")
NUMBER_RE = re.compile(r"\d{1,3}")

UI_TEXT_BLACKLIST = (
    "临阶度",
    "定弦",
    "详情",
    "星赐",
    "装备",
    "资料",
    "BATTLE",
    "SKILL",
    "LEVEL",
    "EXP",
    "DETAILS",
    "MORE",
    "生命",
    "攻击",
    "防御",
    "破韧值",
    "暴击率",
    "超限强度",
    "增幅",
    "猛攻",
    "赋予",
    "破坏",
    "爆发",
)
DETAIL_ANCHORS = ("临阶度", "BATTLE SKILL")


@dataclass
class CharacterDetail:
    name: str | None = None
    bid: str | None = None
    level: int | None = None
    skill_levels: dict[str, int] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)
    low_confidence: list[str] = field(default_factory=list)


def is_character_detail(boxes: list[Box]) -> bool:
    return any(find_box(boxes, anchor) for anchor in DETAIL_ANCHORS)


def _extent(boxes: list[Box]) -> tuple[float, float]:
    return (
        max((box["x"] + box["w"] for box in boxes), default=1.0),
        max((box["y"] + box["h"] for box in boxes), default=1.0),
    )


def _is_ui_text(text: str) -> bool:
    upper = text.upper()
    return any(word.upper() in upper for word in UI_TEXT_BLACKLIST)


def parse_name(boxes: list[Box], dicts: DictionarySet) -> tuple[str | None, str | None]:
    """右侧标题区最上方的有效文本；词典匹配成功才给 BID。"""
    width, height = _extent(boxes)
    anchor = find_box(boxes, "临阶度")
    candidates = [
        box
        for box in boxes
        if box["x"] > width * 0.55
        and 2 <= len(box["text"].strip()) <= 16
        and not _is_ui_text(box["text"])
        and not NUMERIC_RE.match(box["text"].strip())
        and not SKILL_RE.match(box["text"].strip())
        and (box.get("score") or 0) > 0.6
        and (
            (box["y"] < anchor["y"] - 2 and anchor["y"] - box["y"] < height * 0.42)
            if anchor
            else box["y"] < height * 0.38
        )
    ]
    # 离「临阶度」越近越可能是标题（职业文字已在黑名单里）。
    candidates.sort(key=lambda item: item["y"], reverse=bool(anchor))
    for box in candidates:
        text = box["text"].strip().strip("「」")
        match = dicts.match("characters", text)
        if match.entry and match.score >= 85:
            return match.name, match.id
    if candidates:
        return candidates[0]["text"].strip().strip("「」"), None
    return None, None


def parse_level(boxes: list[Box]) -> int | None:
    """``EXP`` 左侧同一行的数字就是角色等级。"""
    anchor = find_box(boxes, "EXP", exact=True) or find_box(boxes, "LEVEL", exact=True)
    if not anchor:
        return None
    center = anchor["y"] + anchor["h"] / 2
    numbers: list[tuple[float, int]] = []
    for box in boxes:
        if box is anchor:
            continue
        text = box["text"].strip()
        match = LEVEL_TOKEN_RE.match(text)
        if not match:
            continue
        if abs((box["y"] + box["h"] / 2) - center) > max(14.0, anchor["h"] * 1.2):
            continue
        if box["x"] >= anchor["x"]:
            continue
        numbers.append((box["x"], int(match.group(1))))
    if not numbers:
        return None
    numbers.sort()
    value = numbers[-1][1]
    return value if 0 <= value <= 200 else None


def parse_skill_levels(boxes: list[Box]) -> dict[str, int]:
    width, height = _extent(boxes)
    hits: list[tuple[float, int]] = []
    for box in boxes:
        match = SKILL_RE.match(box["text"].strip())
        if not match:
            continue
        # 技能条在页面下半部；排除顶部等级/其它 Lv 文本。
        if box["y"] < height * 0.55:
            continue
        value = int(match.group(1)) if match.group(1) else 10
        hits.append((box["x"], value))
    hits.sort()
    return {str(index + 1): value for index, (_x, value) in enumerate(hits[:5])}


def parse_character_detail(boxes: list[Box], dicts: DictionarySet) -> CharacterDetail:
    result = CharacterDetail()
    result.name, result.bid = parse_name(boxes, dicts)
    result.level = parse_level(boxes)
    result.skill_levels = parse_skill_levels(boxes)
    result.stats = parse_stats(boxes)
    if not result.bid:
        result.low_confidence.append("character.name")
    if result.level is None:
        result.low_confidence.append("character.level")
    if not result.skill_levels:
        result.low_confidence.append("character.skillLevels")
    return result
