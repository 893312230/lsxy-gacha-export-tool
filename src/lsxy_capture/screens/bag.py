"""背包/图鉴页解析：拥有数量（奇波 / 灵子 / 角色）。

UI 上计数形态未完全取证，这里兼容：
- ``123/456``（拥有/总数）
- ``拥有 123`` / ``已拥有 123``
- ``123 只`` / ``123 种`` / ``123 名``
优先取与关键词同框或紧邻的文本框；取不到返回 None，由复核页手填。
"""

from __future__ import annotations

import re

from ..ocr import Box, below, find_box, right_of

RATIO_RE = re.compile(r"(\d{1,5})\s*/\s*(\d{1,5})")
STOCK_RE = re.compile(r"库存\s*(\d{1,5})\s*/\s*(\d{1,5})")
OWNED_RE = re.compile(r"(?:已)?拥有\s*[:：]?\s*(\d{1,5})")
UNIT_RE = re.compile(r"(\d{1,5})\s*(?:只|个|种|名|位)")

COUNT_KEYWORDS = {
    "characters": ("角色", "星临者"),
    "chibos": ("奇波", "奇波图鉴"),
    "souls": ("灵子", "灵子图鉴"),
}


def _count_from_text(text: str) -> int | None:
    for pattern in (STOCK_RE, RATIO_RE, OWNED_RE, UNIT_RE):
        match = pattern.search(text or "")
        if match:
            return int(match.group(1))
    return None


def _stock_count(boxes: list[Box]) -> int | None:
    stocks = [int(m.group(1)) for box in boxes for m in [STOCK_RE.search(box["text"])] if m]
    return stocks[0] if len(set(stocks)) == 1 else None


def parse_owned_count(boxes: list[Box], kind: str, hint: bool = False) -> int | None:
    if hint:
        stock = _stock_count(boxes)
        if stock is not None:
            return stock
    for keyword in COUNT_KEYWORDS.get(kind, ()):
        anchor = find_box(boxes, keyword)
        if not anchor:
            continue
        count = _count_from_text(anchor["text"])
        if count is not None:
            return count
        for neighbor in (right_of(boxes, anchor), below(boxes, anchor)):
            if neighbor:
                count = _count_from_text(neighbor["text"])
                if count is not None:
                    return count
    # 未指定页签时不做全局 x/y 兜底，避免把「库存2/3000」误配给所有类型。
    return None


def parse_counts(boxes: list[Box], kind: str | None = None) -> dict[str, int | None]:
    """kind 指定当前背包页签（characters/chibos/souls）时，库存 x/y 只归属该页签。"""
    if kind:
        return {name: (parse_owned_count(boxes, name, hint=True) if name == kind else None) for name in COUNT_KEYWORDS}
    return {name: parse_owned_count(boxes, name) for name in COUNT_KEYWORDS}
