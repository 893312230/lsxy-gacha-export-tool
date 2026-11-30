from __future__ import annotations

from lsxy_capture.screens.bag import parse_counts, parse_owned_count
from lsxy_capture.screens.character import parse_skill_levels
from lsxy_capture.screens.equipment import parse_equipment_page, parse_score, parse_stats
from lsxy_capture.screens.exploration import parse_exploration
from lsxy_capture.screens.profile import parse_date, parse_profile


def box(text: str, x: float, y: float, w: float = 80, h: float = 30) -> dict:
    return {"x": x, "y": y, "w": w, "h": h, "text": text, "score": 0.95}


def test_uid_and_created_date():
    boxes = [
        box("UID:14598113254", 165, 1050, 200, 22),
        box("创号日期", 600, 400),
        box("2026-11-26", 760, 400),
        box("昵称", 600, 450),
        box("非酋的眼泪", 760, 450),
    ]
    profile = parse_profile(boxes)
    assert profile.uid == "14598113254"
    assert profile.created_at == "2026-11-26"
    assert profile.nickname == "非酋的眼泪"
    assert profile.low_confidence == []


def test_created_date_inline_value():
    boxes = [box("UID:14598113254", 165, 1050), box("创号日期：2026/11/26", 600, 400)]
    profile = parse_profile(boxes)
    assert profile.created_at == "2026-11-26"


def test_parse_date_variants():
    assert parse_date("2026年11月26日") == "2026-11-26"
    assert parse_date("2026.11.26 10:00") == "2026-11-26"
    assert parse_date("不是日期") is None


def test_equipment_score_and_name(dicts):
    boxes = [
        box("忒拉拉", 1600, 250, 150, 50),
        box("装备评分：83", 1300, 700, 200, 36),
        box("生命", 1180, 470),
        box("454", 1600, 470),
        box("攻击", 1180, 520),
        box("115", 1600, 520),
        box("暴击率", 1180, 640),
        box("5.0%", 1600, 640),
    ]
    result = parse_equipment_page(boxes, dicts)
    assert result.character_name == "忒拉拉"
    assert result.character_bid == "108001"
    assert result.score == 83
    assert result.stats["hp"] == 454
    assert result.stats["atk"] == 115
    assert result.stats["critRate"] == 5.0


def test_equipment_score_broken_boxes(dicts):
    boxes = [box("枫糖", 1600, 250), box("装备评分", 1300, 700), box("120", 1520, 700)]
    assert parse_score(boxes) == 120
    result = parse_equipment_page(boxes, dicts)
    assert result.character_bid == "199008"


def test_stats_optional():
    assert parse_stats([box("装备评分：83", 1300, 700)]) == {}


def test_exploration_global_and_regions():
    boxes = [
        box("探索度", 300, 300),
        box("12.3%", 460, 300),
        box("探索等级", 300, 360),
        box("Lv.3", 460, 360),
        box("新芽山谷", 300, 500),
        box("45.6%", 460, 500),
        box("断风磐", 300, 560),
        box("12.0%", 460, 560),
    ]
    result = parse_exploration(boxes).exploration
    assert result.percent == 12.3
    assert result.level == 3
    assert result.mode == "both"
    assert {region.name: region.percent for region in result.regions} == {
        "新芽山谷": 45.6,
        "断风磐": 12.0,
    }


def test_exploration_global_only():
    boxes = [box("探索度", 300, 300), box("7.5%", 460, 300)]
    result = parse_exploration(boxes).exploration
    assert result.percent == 7.5
    assert result.mode == "global"
    assert result.regions == []


def test_bag_counts():
    boxes = [
        box("奇波", 200, 300),
        box("12/154", 320, 300),
        box("灵子", 200, 360),
        box("拥有 3", 320, 360),
        box("角色", 200, 420),
        box("7 名", 320, 420),
    ]
    counts = parse_counts(boxes)
    assert counts == {"characters": 7, "chibos": 12, "souls": 3}
    assert parse_owned_count(boxes, "chibos") == 12


def test_skill_levels_accept_ocr_punctuation_at_small_resolution():
    # 1280/1366 下 OCR 可能把「Lv.1」读成「Lv:1」「Lv,1」「Lv：1」，都应算有效技能等级。
    boxes = [
        box("Lv.1", 900, 1000),
        box("Lv:1", 960, 1000),
        box("Lv,1", 1020, 1000),
        box("Lv：1", 1080, 1000),
        box("Max", 1140, 1000),
    ]
    assert parse_skill_levels(boxes) == {"1": 1, "2": 1, "3": 1, "4": 1, "5": 10}


def test_skill_levels_keep_two_digit_values_and_ignore_top_level():
    boxes = [
        box("12", 500, 100),
        box("Lv.10", 900, 1000),
        box("Lv.1", 960, 1000),
    ]
    assert parse_skill_levels(boxes) == {"1": 10, "2": 1}


def test_exploration_panel_regions():
    boxes = [
        box("雾叶密林", 431, 93),
        box("探索度0%", 440, 131),
        box("狼嚎平原", 591, 499),
        box("探索度1%", 601, 535),
        box("倚风林地", 897, 406),
        box("探索度0%", 901, 440),
        box("LV.O", 932, 856),
        box("新芽山谷", 915, 882),
    ]
    result = parse_exploration(boxes)
    assert {region.name: region.percent for region in result.exploration.regions} == {
        "雾叶密林": 0.0,
        "狼嚎平原": 1.0,
        "倚风林地": 0.0,
    }
    assert result.exploration.percent == 0.3
    assert result.exploration.level == 0
    assert "exploration.level" not in result.low_confidence


def test_bag_stock_only_for_selected_kind():
    boxes = [
        box("灵子", 146, 504),
        box("库存37/5000", 238, 778, w=140),
        box("LV.1/30", 1151, 189, w=70),
    ]
    assert parse_counts(boxes, kind="souls") == {"characters": None, "chibos": None, "souls": 37}
    assert parse_counts(boxes) == {"characters": None, "chibos": None, "souls": None}


def test_equipment_enhancement_levels(dicts):
    boxes = [
        box("忒拉拉", 1600, 250),
        box("+0", 1155, 597, w=20, h=12),
        box("+0", 1233, 623, w=17, h=13),
        box("一键装备", 1382, 711),
    ]
    result = parse_equipment_page(boxes, dicts)
    assert result.weapon == 0
    assert result.armor == 0


def test_equipment_empty_slots_are_not_collected(dicts):
    # 实机：其余角色装备页 5 个空槽，没有任何 +N；空槽不应写成 +0。
    boxes = [box("璐璐卡", 1600, 250), box("一键装备", 1382, 711)]
    result = parse_equipment_page(boxes, dicts)
    assert result.weapon is None
    assert result.armor is None


def test_equipment_partial_slot_keeps_empty_armor_none(dicts):
    boxes = [box("忒拉拉", 1600, 250), box("+3", 1155, 597), box("一键装备", 1382, 711)]
    result = parse_equipment_page(boxes, dicts)
    assert result.weapon == 3
    assert result.armor is None


def test_equipment_without_page_anchor_stays_unknown(dicts):
    # 角色详情页（无「一键装备」）不能把未采集误判为 +0。
    boxes = [box("忒拉拉", 1600, 250), box("生命", 1180, 470), box("454", 1600, 470)]
    result = parse_equipment_page(boxes, dicts)
    assert result.weapon is None
    assert result.armor is None


def test_equipment_ignores_single_char_stray_text(dicts):
    boxes = [
        box("源", 1544, 711),
        box("一键装备", 1378, 708),
        box("+0", 1205, 569),
    ]
    result = parse_equipment_page(boxes, dicts)
    assert result.character_bid is None
    assert result.character_name is None
