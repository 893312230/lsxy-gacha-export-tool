"""玩家名片/个人信息页解析。

字段来源（静态文本已确认存在，具体页面在 M0 实机取证）：
- UID：各界面左下角常驻 ``UID:10000000001``，名片页也会出现；
- 创号日期：``创号日期`` 文案；
- 昵称：名片页昵称（label 未确认，按 ``昵称`` 兜底）。

解析策略：先找文本锚点，再取"同一行右侧 / 正下方"的值，避免依赖绝对坐标。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..ocr import Box, find_box, find_uid, right_of

DATE_RE = re.compile(r"(\d{4})\s*[-/年.]\s*(\d{1,2})\s*[-/月.]\s*(\d{1,2})\s*日?")
DAYS_RE = re.compile(r"(\d{1,5})\s*天")
CREATED_LABELS = ("创号日期", "创建日期", "创号", "创建时间")
NICKNAME_LABELS = ("昵称", "玩家昵称")

# 主界面 HUD：头像右侧是无标签昵称，同一行有「Lv.3」。用它做锚点比纯区域判断稳。
LEVEL_RE = re.compile(r"(?:Lv|LV)\.?\s*\d{1,3}")
MERGED_NICK_RE = re.compile(
    r"^\s*(?P<nick>[^\s•·|]+)\s*[•·|]?\s*(?:Lv|LV)\.?\s*\d{1,3}\s*[?？]?\s*$"
)
# HUD 上一堆菜单/热键文字会被 OCR 识别成短文本，不能当昵称。
NICK_BLOCKLIST = {
    "任务", "编队", "活动", "游记", "观测", "奇波", "角色", "背包", "商城", "帮助",
    "成就", "设置", "邮件", "公告", "相机", "电源", "星源之庭", "连结力", "UID",
    "Esc", "Tab", "Shift", "Ctrl", "Alt", "F1", "F2", "F3", "F4", "F5", "P", "C",
}
PUNCT_ONLY_RE = re.compile(r"^[\d\s.,:：;；%+\-—/\\|•·※*()（）\[\]【】<>《》]+$")
CJK_RE = re.compile(r"[\u3400-\u9fff]")
HUD_ANCHORS = ("连结力", "星源之庭", "编队", "帮助", "成就", "F1")


def _clean_nickname(value: str) -> str | None:
    text = (value or "").strip().strip("•·|").strip()
    if not (2 <= len(text) <= 16):
        return None
    if text in NICK_BLOCKLIST or LEVEL_RE.search(text) or "UID" in text.upper():
        return None
    if PUNCT_ONLY_RE.match(text) or not CJK_RE.search(text):
        return None
    return text


def parse_hud_nickname(boxes: list[Box]) -> str | None:
    """从主界面 HUD 解析无标签昵称（头像右侧、Lv.N 左侧）。

    优先级：
    1. OCR 把「昵称 • Lv.3」合成一个框；
    2. 以 Lv.N 框为锚点，取同一行左侧最近的短文本；
    3. 左上角区域兜底（仅在同时存在 UID、像 HUD 的截图里调用）。
    """
    for box in boxes:
        match = MERGED_NICK_RE.match(box["text"])
        if match:
            name = _clean_nickname(match.group("nick"))
            if name:
                return name

    levels = [box for box in boxes if LEVEL_RE.search(box["text"])]
    for level in levels:
        level_center = level["y"] + level["h"] / 2
        candidates: list[Box] = []
        for box in boxes:
            if box is level or box["x"] + box["w"] > level["x"] + 6:
                continue
            center = box["y"] + box["h"] / 2
            limit = max(10.0, min(box["h"], level["h"]) * 1.2)
            if abs(center - level_center) > limit:
                continue
            name = _clean_nickname(box["text"])
            if name:
                candidates.append(box)
        if candidates:
            nearest = max(candidates, key=lambda item: item["x"] + item["w"])
            name = _clean_nickname(nearest["text"])
            if name:
                return name

    if not boxes:
        return None
    max_x = max(box["x"] + box["w"] for box in boxes) or 1.0
    max_y = max(box["y"] + box["h"] for box in boxes) or 1.0
    region = [
        box
        for box in boxes
        if box["x"] < max_x * 0.35
        and box["y"] < max_y * 0.18
        and _clean_nickname(box["text"])
    ]
    if not region:
        return None
    # 区域内最靠左上、且不是 UID/等级的那一条。
    region.sort(key=lambda item: (item["y"], item["x"]))
    return _clean_nickname(region[0]["text"])



@dataclass
class ProfileResult:
    uid: str | None = None
    nickname: str | None = None
    created_at: str | None = None
    created_at_raw: int | None = None
    play_days: int | None = None
    low_confidence: list[str] = field(default_factory=list)


def parse_date(text: str) -> str | None:
    match = DATE_RE.search(text or "")
    if not match:
        return None
    year, month, day = (int(group) for group in match.groups())
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def _value_for_label(boxes: list[Box], labels: tuple[str, ...]) -> Box | None:
    for label in labels:
        anchor = find_box(boxes, label)
        if not anchor:
            continue
        same_box = re.sub(r"^.*?" + re.escape(label) + r"\s*[:：]?\s*", "", anchor["text"]).strip()
        if same_box and same_box != anchor["text"]:
            return {**anchor, "text": same_box}
        right = right_of(boxes, anchor)
        if right:
            return right
    return None


def parse_profile(boxes: list[Box]) -> ProfileResult:
    result = ProfileResult(uid=find_uid(boxes))
    if not result.uid:
        result.low_confidence.append("player.uid")

    created_box = _value_for_label(boxes, CREATED_LABELS)
    if created_box:
        result.created_at = parse_date(created_box["text"])
        days = DAYS_RE.search(created_box["text"])
        if days:
            result.play_days = int(days.group(1))
        # 部分界面把「创号日期」和「已游戏天数」分成两行
        if not result.play_days:
            days_box = _value_for_label(boxes, ("游戏天数", "已游戏"))
            if days_box:
                days = DAYS_RE.search(days_box["text"])
                if days:
                    result.play_days = int(days.group(1))
    if not result.created_at:
        result.low_confidence.append("player.createdAt")

    nickname_box = _value_for_label(boxes, NICKNAME_LABELS)
    if nickname_box:
        value = nickname_box["text"].strip()
        if value:
            result.nickname = _clean_nickname(value) or value[:16]
    if not result.nickname and result.uid:
        # 主界面 HUD 有 UID，但昵称没有「昵称」标签；用 Lv.N 锚点兜底。
        joined = "\n".join(box["text"] for box in boxes)
        if any(anchor in joined for anchor in HUD_ANCHORS):
            result.nickname = parse_hud_nickname(boxes)
    if not result.nickname:
        result.low_confidence.append("player.nickname")
    return result
