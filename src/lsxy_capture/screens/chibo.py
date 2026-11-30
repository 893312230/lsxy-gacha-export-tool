"""奇波小屋解析：选中的奇波名称、等级（N/M）。

奇波小屋一屏只展示一只选中奇波；名称在右侧面板顶部，等级为 ``7/30`` 形式。
完整名录需在「名录」页确认后才会导入。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..dictionaries import DictionarySet
from ..ocr import Box, find_box

LEVEL_RE = re.compile(r"^(\d{1,3})\s*/\s*(\d{1,3})$")
UI_TEXT_BLACKLIST = (
    "奇波小屋",
    "战斗信息",
    "基础信息",
    "放生",
    "整理",
    "喂食",
    "总评",
    "等级",
    "工种",
    "长按奇波",
    "输出",
)
HOUSE_ANCHORS = ("奇波小屋",)


@dataclass
class ChiboDetail:
    name: str | None = None
    config_id: str | None = None
    level: int | None = None
    max_level: int | None = None
    low_confidence: list[str] = field(default_factory=list)


def is_chibo_house(boxes: list[Box]) -> bool:
    return any(find_box(boxes, anchor) for anchor in HOUSE_ANCHORS)


def _extent(boxes: list[Box]) -> tuple[float, float]:
    return (
        max((box["x"] + box["w"] for box in boxes), default=1.0),
        max((box["y"] + box["h"] for box in boxes), default=1.0),
    )


def parse_chibo_panel(boxes: list[Box], dicts: DictionarySet) -> ChiboDetail:
    result = ChiboDetail()
    width, height = _extent(boxes)
    level_box = None
    for box in boxes:
        match = LEVEL_RE.match(box["text"].strip())
        if match and box["x"] > width * 0.5 and box["y"] < height * 0.4:
            level_box = box
            result.level = int(match.group(1))
            result.max_level = int(match.group(2))
            break

    candidates = [
        box
        for box in boxes
        if box["x"] > width * 0.5
        and box["y"] < height * 0.35
        and (level_box is None or box["y"] <= level_box["y"] + level_box["h"])
        and 2 <= len(box["text"].strip()) <= 16
        and not any(word in box["text"] for word in UI_TEXT_BLACKLIST)
        and not box["text"].strip().replace(".", "").replace("%", "").isdigit()
        and (box.get("score") or 0) > 0.6
        and box is not level_box
    ]
    candidates.sort(key=lambda item: item["y"])
    for box in candidates:
        text = box["text"].strip().strip("「」★+☆ ")
        match = dicts.match("chibos", text)
        if match.entry and match.score >= 85:
            result.name = match.name
            result.config_id = match.id
            break
    if not result.name and candidates:
        result.name = candidates[0]["text"].strip().strip("「」★+☆ ")
    if not result.config_id:
        result.low_confidence.append("chibo.name")
    return result
