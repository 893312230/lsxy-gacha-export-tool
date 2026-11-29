"""探索页解析：探索度 / 探索等级 / 分区域进度。

协议模型（深度模式参考）：``SCExplorationSync.map_info[]`` 按 ``map_id`` 下发
等级、经验、奖励；UI 侧文案有 ``探索度``、``探索等级``、``探索记录`` 与区域名。
M0 实机取证后确认 UI 是"全局一个百分比"还是"每区域一个百分比"，本解析器两种都兼容。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..model import Exploration, Region
from ..ocr import Box, cluster_rows, find_box, right_of

PERCENT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
LEVEL_RE = re.compile(r"(?:Lv\.?|等级)\s*(\d{1,3})", re.I)
LABEL_WORDS = ("探索", "区域", "地图", "完成", "奖励", "记录")


@dataclass
class ExplorationResult:
    exploration: Exploration = field(default_factory=Exploration)
    low_confidence: list[str] = field(default_factory=list)


def _percent(text: str) -> float | None:
    match = PERCENT_RE.search(text or "")
    if not match:
        return None
    value = float(match.group(1))
    return value if 0 <= value <= 100 else None


def _number(text: str) -> int | None:
    match = re.search(r"\d{1,5}", text or "")
    return int(match.group(0)) if match else None


def parse_exploration(boxes: list[Box]) -> ExplorationResult:
    result = ExplorationResult()

    anchor = find_box(boxes, "探索度")
    percent = _percent(anchor["text"]) if anchor else None
    if percent is None and anchor:
        value = right_of(boxes, anchor)
        percent = _percent(value["text"]) if value else None
    if percent is None:
        # 兜底：页面上唯一的百分比
        candidates = [_percent(box["text"]) for box in boxes]
        candidates = [value for value in candidates if value is not None]
        if len(candidates) == 1:
            percent = candidates[0]
    result.exploration.percent = percent
    if percent is None:
        result.low_confidence.append("exploration.percent")

    level_anchor = find_box(boxes, "探索等级")
    if level_anchor:
        level = _number(level_anchor["text"])
        if level is None:
            value = right_of(boxes, level_anchor)
            level = _number(value["text"]) if value else None
        result.exploration.level = level
    if result.exploration.level is None:
        result.low_confidence.append("exploration.level")

    # 冒险地图的探索度面板：每个子区域一行「区域名 + 探索度N%」
    region_hits = [
        box for box in boxes
        if re.search(r"探索度\s*\d{1,3}\s*%", box["text"])
    ]
    if region_hits:
        label_words = ("探索", "挑战", "未发现", "奇波", "星律", "乌咪", "解谜", "拍照", "强敌", "建造", "星脉", "奖励")
        regions_panel: list[Region] = []
        for hit in region_hits:
            value = _percent(hit["text"])
            if value is None:
                continue
            center_x = hit["x"] + hit["w"] / 2
            candidates = [
                box for box in boxes
                if box is not hit
                and 2 <= len(box["text"].strip()) <= 10
                and not any(word in box["text"] for word in label_words)
                and not re.search(r"\d", box["text"])
                and 5 <= hit["y"] - box["y"] <= 80
                and abs((box["x"] + box["w"] / 2) - center_x) <= 160
            ]
            name = min(candidates, key=lambda box: hit["y"] - box["y"])["text"].strip() if candidates else ""
            if not name:
                continue
            regions_panel.append(Region(map_id=f"name:{name}", name=name, percent=value, level=None))
        if regions_panel:
            dedup: dict[str, Region] = {}
            for region in regions_panel:
                dedup.setdefault(region.map_id, region)
            result.exploration.regions = list(dedup.values())
            result.exploration.mode = "both"
            values = [region.percent for region in result.exploration.regions if region.percent is not None]
            if values:
                # 面板没有单独全局值：用区域平均值作为全局聚合（UI 标注为估算）
                result.exploration.percent = round(sum(values) / len(values), 1)
            # 区域等级（面板底部 LV.N）
            level_box = next((box for box in boxes if re.fullmatch(r"\s*LV\.?\s*[0-9Oo]+\s*", box["text"], re.I)), None)
            if level_box and result.exploration.level is None:
                result.exploration.level = int(level_box["text"].upper().replace("LV", "").replace(".", "").replace("O", "0").strip())
            if result.exploration.percent is not None:
                result.low_confidence = [item for item in result.low_confidence if item != "exploration.percent"]
            if result.exploration.level is not None:
                result.low_confidence = [item for item in result.low_confidence if item != "exploration.level"]
            return result

    regions: list[Region] = []
    for row in cluster_rows(boxes):
        texts = [box["text"].strip() for box in row]
        joined = " ".join(texts)
        value = _percent(joined)
        if value is None:
            continue
        name = ""
        for text in texts:
            if PERCENT_RE.search(text) or any(word in text for word in LABEL_WORDS):
                continue
            if 2 <= len(text) <= 10 and not re.fullmatch(r"[\d\s./-]+", text):
                name = text
                break
        if not name:
            continue
        regions.append(
            Region(
                map_id=f"name:{name}",
                name=name,
                percent=value,
                level=None,
            )
        )
    if regions:
        # 去重（同一区域可能出现标题+行）
        dedup: dict[str, Region] = {}
        for region in regions:
            dedup.setdefault(region.map_id, region)
        result.exploration.regions = list(dedup.values())
        result.exploration.mode = "both"
        if result.exploration.percent is None:
            values = [r.percent for r in result.exploration.regions if r.percent is not None]
            if values:
                result.exploration.percent = round(sum(values) / len(values), 1)
    else:
        result.exploration.mode = "global" if result.exploration.percent is not None else "both"
    return result
