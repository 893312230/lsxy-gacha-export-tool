from __future__ import annotations

from lsxy_capture.ocr import load_boxes
from lsxy_capture.screens.gacha import POOL_MAP, match_pool, parse_rows, rows_to_records


def test_match_pool_tolerates_ocr_variants():
    assert match_pool("桃笺为契") == "桃笺为契"
    assert match_pool("弦定观测") == "桃笺为契"
    assert match_pool("挑鏡为契") == "桃笺为契"
    assert match_pool("桃箋为契") == "桃笺为契"
    assert match_pool("焰境之灵") is None
    assert match_pool("恒常观测") == "恒常观测"
    assert match_pool("恒序观测") == "恒序观测"



def test_parse_history_page_rows(fixture_dir):
    boxes = load_boxes(fixture_dir / "history_xd_p2.json")
    rows = parse_rows(boxes)
    assert [row.item_name for row in rows] == ["焰境之灵", "残局", "禁呢", "苍鹰图腾", "枫糖"]
    first = rows[0]
    assert first.type_label == "灵子"
    assert first.rarity == 3
    assert first.pool_name == "桃笺为契"
    assert first.tab == "弦定观测"
    assert first.time == "2026-11-26 12:53"
    last = rows[-1]
    assert last.type_label == "角色"
    assert last.rarity == 4


def test_sidebar_tabs_do_not_leak(fixture_dir):
    boxes = load_boxes(fixture_dir / "history_xd_p2.json")
    rows = parse_rows(boxes)
    for row in rows:
        assert row.item_name not in POOL_MAP
        assert "观测" not in row.item_name


def test_rows_to_records_maps_names_and_pools(fixture_dir, dicts):
    boxes = load_boxes(fixture_dir / "history_xd_p2.json")
    rows = parse_rows(boxes)
    records, corrections = rows_to_records(rows, dicts)

    assert len(records) == 5
    assert records[0].pool_id == "xianding"
    assert records[0].item_type == 9
    assert records[0].item_id  # 灵子 id 来自词典
    # 2026-11-26 12:53 +08:00
    assert records[0].gacha_time_raw == 1795668780
    assert records[0].gacha_time == "2026-11-26T12:53+08:00"

    character = records[-1]
    assert character.item_type == 1
    assert character.item_name == "枫糖"
    assert character.item_id == "199008"
    assert character.rarity == 4

    fixes = {(raw, fixed) for raw, fixed, _score in corrections}
    assert ("禁呢", "禁呪") in fixes
