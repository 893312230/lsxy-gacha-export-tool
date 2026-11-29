"""抽卡历史页解析：OCR 文本框 -> 记录行 -> GachaRecord。

行解析逻辑沿用 ``D:\\蓝色星原\\lsxy_gacha_tool\\lsxy_gacha\\shot_import.py``
（已在 43 条真实记录上验证），这里做了两件事：
- 以 ``list[Box]`` 为输入，便于离线回归；
- 输出统一的 ``GachaRecord`` 并做名称/ID 词典纠错。

历史页布局（1920x1080）：左侧是 5 个分类 tab，右侧是表格（类型/名称/卡池/时间）。
表格行必须有时间戳，标题、说明、侧栏都会被过滤掉。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from ..dictionaries import DictionarySet
from ..model import GachaRecord
from ..ocr import Box, cluster_rows

# 分类 tab -> 星原工坊的 poolId / 卡池默认名
POOL_MAP: dict[str, tuple[str, str]] = {
    "弦定观测": ("xianding", "桃笺为契"),
    "羁点观测": ("jidian", "绯影入怀"),
    "新手观测": ("newbie", "始源观测"),
    "角色常驻": ("char-standard", "恒常观测"),
    "灵子常驻": ("soul-standard", "恒序观测"),
}
POOL_NAME_TO_TAB = {name: tab for tab, (_id, name) in POOL_MAP.items()}
TYPE_LABELS = {"角色", "灵子", "武器", "道具", "材料"}
ITEM_TYPE_BY_LABEL = {"角色": 1, "灵子": 9}
RARITY_RE = re.compile(r"[（(]\s*([345])\s*星\s*[)）]|([345])\s*星")
TIME_RE = re.compile(
    r"(\d{4})\s*[-/年]\s*(\d{1,2})\s*[-/月]\s*(\d{1,2})\s*日?\s*(\d{1,2})\s*[:：]\s*(\d{2})"
)

# OCR 偶发形近字（如「桃笺为契」->「挑鏡为契」）；与安卓端保持同一套容错策略。
POOL_ALIASES: dict[str, tuple[str, ...]] = {
    name: (name, tab) for name, tab in POOL_NAME_TO_TAB.items()
}
POOL_CANONICAL = tuple(POOL_NAME_TO_TAB)


def match_pool(text: str) -> str | None:
    """文本 -> 规范卡池名；支持包含与最多 2 字不同的窗口匹配。"""
    value = re.sub(r"\s+", "", text or "")
    if not value:
        return None
    for name, aliases in POOL_ALIASES.items():
        for alias in aliases:
            if alias in value:
                return name
    if len(value) < 3:
        return None
    scored: list[tuple[int, str]] = []
    for name, aliases in POOL_ALIASES.items():
        best = 99
        for alias in aliases:
            if len(alias) < 3 or len(value) < len(alias):
                continue
            for start in range(0, len(value) - len(alias) + 1):
                miss = sum(1 for i, char in enumerate(alias) if value[start + i] != char)
                best = min(best, miss)
        if best < 99:
            scored.append((best, name))
    if not scored:
        return None
    scored.sort()
    best_miss, best_name = scored[0]
    if best_miss > 2:
        return None
    if len(best_name) - best_miss < len(best_name) / 2:
        return None
    if best_miss >= 2 and len(scored) > 1 and scored[1][0] - best_miss < 2:
        return None
    return best_name


DEFAULT_ZONE = timezone(timedelta(hours=8))


@dataclass
class Row:
    tab: str
    type_label: str
    item_name: str
    rarity: int | None
    pool_name: str
    time: str
    row_y: float

    def key(self) -> tuple[Any, ...]:
        return (self.tab, self.time, self.item_name, self.rarity, self.pool_name)


def _table_left(boxes: list[Box]) -> float | None:
    for box in boxes:
        if "类型" in box["text"]:
            return box["x"]
    return None


def parse_row(dets: list[Box], tab_hint: str | None = None) -> Row | None:
    joined = " ".join(d["text"] for d in dets)
    match = TIME_RE.search(joined)
    if not match:
        return None
    year, month, day, hour, minute = (int(group) for group in match.groups())
    time_text = f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}"

    rarity = None
    for det in dets:
        rarity_match = RARITY_RE.search(det["text"])
        if rarity_match:
            rarity = int(rarity_match.group(1) or rarity_match.group(2))
            break

    pool_name = ""
    type_label = ""
    name_parts: list[str] = []
    for det in dets:
        text = det["text"].strip()
        if not text or TIME_RE.search(text):
            continue
        matched_pool = match_pool(text)
        if matched_pool:
            pool_name = matched_pool
            continue
        if text in TYPE_LABELS:
            type_label = text
            continue
        cleaned = RARITY_RE.sub("", text).strip()
        if cleaned:
            name_parts.append(cleaned)

    name = "".join(name_parts).replace(" ", "").strip()
    if not name:
        return None
    if not pool_name:
        for det in dets:
            candidate = match_pool(det["text"])
            if candidate:
                pool_name = candidate
                break

    tab = POOL_NAME_TO_TAB.get(pool_name) or tab_hint or ""
    return Row(
        tab=tab,
        type_label=type_label,
        item_name=name,
        rarity=rarity,
        pool_name=pool_name,
        time=time_text,
        row_y=round(dets[0]["y"], 1),
    )


def parse_rows(boxes: list[Box], tab_hint: str | None = None) -> list[Row]:
    left = _table_left(boxes)
    detections = [box for box in boxes if box["x"] >= left - 8] if left is not None else boxes
    rows: list[Row] = []
    for dets in cluster_rows(detections):
        row = parse_row(dets, tab_hint)
        if row:
            rows.append(row)
    # 去掉 OCR 在同一行的重复检测；同一行内的合法重复奖励（同分钟同物品）保留
    seen: set[tuple[Any, ...]] = set()
    unique: list[Row] = []
    for row in rows:
        key = (row.row_y // 8, *row.key())
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique


def rows_from_pages(
    pages: Iterable[list[Box]],
    tab_hint: str | None = None,
    dedupe_pages: bool = True,
) -> list[Row]:
    """多页 OCR 结果 -> 去重后的行（新到旧排序）。"""
    rows: list[Row] = []
    seen_pages: set[tuple[Any, ...]] = set()
    for page in pages:
        parsed = parse_rows(page, tab_hint)
        if dedupe_pages:
            signature = tuple(sorted(row.key() for row in parsed))
            if signature and signature in seen_pages:
                continue
            seen_pages.add(signature)
        rows.extend(parsed)
    rows.sort(key=lambda row: row.time, reverse=True)
    return rows


def _rarity_from_entry(kind: str, entry: dict[str, Any] | None) -> int | None:
    if not entry:
        return None
    rarity = entry.get("rarity")
    if isinstance(rarity, int):
        return rarity
    if isinstance(rarity, str):
        return {"SSR": 5, "SR": 4, "R": 3}.get(rarity.upper())
    return None


def rows_to_records(
    rows: Iterable[Row],
    dicts: DictionarySet,
    zone: timezone = DEFAULT_ZONE,
) -> tuple[list[GachaRecord], list[tuple[str, str, float]]]:
    """行 -> 统一记录；返回 (records, corrections)。"""
    corrections: list[tuple[str, str, float]] = []
    records: list[GachaRecord] = []
    for row in rows:
        if row.type_label == "角色":
            kind = "characters"
        elif row.type_label == "灵子":
            kind = "souls"
        else:
            kind = "characters" if dicts.match("characters", row.item_name).entry else "souls"
        match = dicts.match(kind, row.item_name)
        if match.corrected:
            corrections.append((row.item_name, match.name, match.score))
        canonical = match.name or row.item_name
        item_id = match.id
        rarity = row.rarity or _rarity_from_entry(kind, match.entry) or 3
        pool_id, default_pool_name = POOL_MAP.get(row.tab, ("", ""))
        try:
            local = datetime.strptime(row.time, "%Y-%m-%d %H:%M").replace(tzinfo=zone)
            raw = int(local.timestamp())
            iso = local.isoformat(timespec="minutes")
        except ValueError:
            raw = None
            iso = row.time
        records.append(
            GachaRecord(
                gacha_time=iso,
                gacha_time_raw=raw,
                pool_id=pool_id,
                item_type=ITEM_TYPE_BY_LABEL.get(row.type_label, 0),
                item_id=item_id,
                item_name=canonical,
                rarity=int(rarity),
            )
        )
    return records, corrections
