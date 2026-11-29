"""截图界面自动识别：给一组 OCR 文本框，判断属于哪个采集页面。

用于 Web「智能识别」：用户一次丢进多张截图，服务端先分流再调用对应解析器，
省掉逐张选择界面类型。只依赖文本锚点，不依赖分辨率。
"""

from __future__ import annotations

import re

from ..ocr import Box

UID_RE = re.compile(r"UID\s*[:：]?\s*\d{5,20}", re.IGNORECASE)
STOCK_RE = re.compile(r"库存\s*\d+\s*/\s*\d+")
DATE_RE = re.compile(r"\d{4}\s*[-/年.]\s*\d{1,2}\s*[-/月.]\s*\d{1,2}")
PLUS_RE = re.compile(r"^\s*\+\s*\d{1,3}\s*$")
PERCENT_RE = re.compile(r"\d{1,3}(?:\.\d+)?\s*%")

# 文本锚点 -> 权重；同一屏命中多个锚点累加。
ANCHORS: dict[str, tuple[tuple[str, int], ...]] = {
    "profile": (
        ("创号日期", 5),
        ("昵称", 3),
        ("好友", 2),
        ("名片", 2),
        # 主界面 HUD 没有名片/昵称文案，用一组 HUD 专属词兜底。
        ("连结力", 3),
        ("星源之庭", 3),
        ("编队", 2),
        ("成就", 1),
    ),
    "equipment": (
        ("一键装备", 8),
        ("生命", 2),
        ("攻击", 2),
        ("防御", 2),
        ("破韧值", 2),
        ("暴击率", 2),
        ("超限强度", 2),
        ("星赐", 1),
        ("定弦", 1),
        ("资料", 1),
    ),
    "character": (
        ("临阶度", 10),
        ("BATTLE SKILL", 8),
        ("DETAILS", 3),
        ("LEVEL", 3),
        ("详情", 1),
    ),
    "chibos": (
        ("奇波小屋", 12),
        ("放生", 3),
        ("喂食", 3),
        ("战斗信息", 3),
        ("整理", 2),
    ),
    "exploration": (("探索度", 8), ("探索等级", 5), ("探索", 2), ("区域", 1)),
    "bag": (("库存", 8), ("背包", 3), ("灵子", 2), ("奇波", 2)),
    "gacha": (
        ("卡池名称", 6),
        ("抽卡时间", 6),
        ("历史记录", 4),
        ("卡池", 3),
        ("类型", 2),
        ("名称", 2),
    ),
}


def detect_screen(boxes: list[Box]) -> tuple[str | None, float, dict[str, float]]:
    """返回 (界面, 置信度 0~1, 各界面得分)。无法确定时界面为 None。"""
    if not boxes:
        return None, 0.0, {}

    texts = [box["text"].strip() for box in boxes]
    joined = "\n".join(texts)
    scores = {name: 0.0 for name in ANCHORS}

    if UID_RE.search(joined):
        # UID 在几乎每屏左下角都有，不能单独作为名片页的强证据。
        scores["profile"] += 3
    for name, anchors in ANCHORS.items():
        for anchor, weight in anchors:
            if anchor in joined:
                scores[name] += weight

    plus_hits = sum(1 for text in texts if PLUS_RE.match(text))
    scores["equipment"] += min(plus_hits, 3) * 2

    if "LV." in joined or "Lv." in joined:
        scores["exploration"] += 2
    if sum(1 for text in texts if PERCENT_RE.search(text)) >= 2:
        scores["exploration"] += 2
    if sum(1 for text in texts if DATE_RE.search(text)) >= 2:
        scores["gacha"] += 3

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    best, best_score = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    confidence = min(1.0, best_score / 14.0)
    if best_score < 6 or best_score - second < 3:
        return None, confidence, scores
    return best, confidence, scores


def detect_bag_kind(boxes: list[Box]) -> str | None:
    """背包页当前页签：灵子 / 奇波 / 角色。"""
    joined = "\n".join(box["text"] for box in boxes)
    scores = {
        "souls": joined.count("灵子"),
        "chibos": joined.count("奇波"),
        "characters": joined.count("角色"),
    }
    best = max(scores, key=lambda key: scores[key])
    return best if scores[best] > 0 else None
