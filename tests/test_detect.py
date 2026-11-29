from __future__ import annotations

from lsxy_capture.screens.detect import detect_bag_kind, detect_screen


def box(text: str, x: float = 0, y: float = 0) -> dict:
    return {"x": x, "y": y, "w": 80, "h": 30, "text": text, "score": 0.95}


def test_detect_profile():
    screen, confidence, _ = detect_screen(
        [box("UID:14598113254"), box("昵称"), box("星临者"), box("创号日期"), box("2026-11-26")]
    )
    assert screen == "profile"
    assert confidence > 0.5


def test_detect_equipment_empty_slots():
    screen, _, _ = detect_screen(
        [
            box("一键装备"),
            box("生命"),
            box("398"),
            box("攻击"),
            box("76"),
            box("暴击率"),
            box("5.0%"),
            box("+0"),
            box("+0"),
        ]
    )
    assert screen == "equipment"


def test_detect_exploration():
    screen, _, _ = detect_screen(
        [
            box("探索度"),
            box("雾叶密林"),
            box("0%"),
            box("倚风林地"),
            box("0%"),
            box("狼嚎平原"),
            box("1%"),
            box("LV.0"),
        ]
    )
    assert screen == "exploration"


def test_detect_bag_and_kind():
    boxes = [box("灵子"), box("库存37/5000"), box("背包")]
    screen, _, _ = detect_screen(boxes)
    assert screen == "bag"
    assert detect_bag_kind(boxes) == "souls"


def test_detect_gacha_history():
    screen, _, _ = detect_screen(
        [
            box("卡池名称"),
            box("抽卡时间"),
            box("历史记录"),
            box("2026-11-26 12:53"),
            box("2026-11-26 12:54"),
            box("焰境之灵"),
            box("桃笺为契"),
        ]
    )
    assert screen == "gacha"


def test_detect_unknown_is_none():
    screen, confidence, _ = detect_screen([box("确定"), box("取消")])
    assert screen is None
    assert confidence == 0.0
