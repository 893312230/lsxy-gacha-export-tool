"""灵子详情/背包右侧面板解析：灵子名、等级（等级/上限）。

背包「灵子」页一次只展示一个选中灵子的详情（名称、Lv.N/M、效果 Lv.N），
因此一张截图对应一条灵子记录；完整名录需要在「名录」页确认后才会导入，
避免只截到几个灵子就把小程序已有收集清空。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..dictionaries import DictionarySet
from ..ocr import Box, find_box

SOUL_LEVEL_RE = re.compile(r"Lv\.?\s*(\d{1,3})(?:\s*/\s*(\d{1,3}))?", re.I)
UI_TEXT_BLACKLIST = (
    "灵子",
    "灵子分解",
    "库存",
    "生命",
    "攻击",
    "防御",
    "详情",
    "等级",
    "以下效果",
    "生效",
)


@dataclass
class SoulDetail:
    name: str | None = None
    soul_id: str | None = None
    level: int | None = None
    max_level: int | None = None
    low_confidence: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.low_confidence is None:
            self.low_confidence = []


def _extent(boxes: list[Box]) -> tuple[float, float]:
    return (
        max((box["x"] + box["w"] for box in boxes), default=1.0),
        max((box["y"] + box["h"] for box in boxes), default=1.0),
    )


def parse_soul_panel(boxes: list[Box], dicts: DictionarySet) -> SoulDetail:
    result = SoulDetail()
    width, _height = _extent(boxes)
    level_box = None
    for box in boxes:
        if SOUL_LEVEL_RE.search(box["text"]) and box["x"] > width * 0.55:
            level_box = box
            break
    if level_box:
        match = SOUL_LEVEL_RE.search(level_box["text"])
        if match:
            result.level = int(match.group(1))
            if match.group(2):
                result.max_level = int(match.group(2))

    anchor_y = level_box["y"] if level_box else 0.0
    candidates = [
        box
        for box in boxes
        if box["x"] > width * 0.55
        and box["y"] > anchor_y
        and 2 <= len(box["text"].strip()) <= 16
        and not any(word in box["text"] for word in UI_TEXT_BLACKLIST)
        and not box["text"].strip().replace(".", "").replace("%", "").isdigit()
        and (box.get("score") or 0) > 0.6
    ]
    candidates.sort(key=lambda item: item["y"])
    for box in candidates:
        text = box["text"].strip().strip("「」")
        match = dicts.match("souls", text)
        if match.entry and match.score >= 85:
            result.name = match.name
            result.soul_id = match.id
            break
    if not result.name and candidates:
        result.name = candidates[0]["text"].strip().strip("「」")
    if not result.soul_id:
        result.low_confidence.append("soul.name")
    if result.level is None:
        result.low_confidence.append("soul.level")
    return result
