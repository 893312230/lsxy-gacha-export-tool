from __future__ import annotations

import json

from lsxy_capture.model import GachaRecord, Region
from lsxy_capture.ui.state import CaptureState


def test_profile_and_counts_merge():
    state = CaptureState()
    state.apply_parsed("profile", {"profile": {"uid": "14598113254", "nickname": "非酋的眼泪"}}, "hud.png")
    state.apply_parsed("bag", {"counts": {"souls": 37, "chibos": 4}})
    assert state.capture.player.uid == "14598113254"
    assert state.capture.player.nickname == "非酋的眼泪"
    assert state.capture.counts.souls == 37
    assert state.capture.counts.chibos == 4
    assert state.capture.provenance.screens["profile"] == ["hud.png"]


def test_character_upsert_and_score():
    state = CaptureState()
    state.apply_parsed(
        "equipment",
        {"characters": [{"bid": "", "name": "", "weapon": 0, "armor": 0, "equipScore": None}]},
    )
    assert len(state.capture.characters) == 1
    state.upsert_character(bid="108001", name="忒拉拉")
    assert len(state.capture.characters) == 1
    character = state.capture.characters[0]
    assert character.bid == "108001"
    assert character.name == "忒拉拉"
    assert character.equip_score == 0


def test_records_page_dedupe():
    state = CaptureState()
    records = [
        {"gachaTime": "2026-11-26T12:53+08:00", "poolId": "xianding", "itemType": 9, "itemId": "s1", "itemName": "焰境之灵", "rarity": 3},
        {"gachaTime": "2026-11-26T12:53+08:00", "poolId": "xianding", "itemType": 9, "itemId": "s2", "itemName": "残局", "rarity": 3},
    ]
    state.apply_parsed("gacha", {"records": records})
    state.apply_parsed("gacha", {"records": records})
    assert len(state.capture.records) == 2
    state.apply_parsed(
        "gacha",
        {"records": [{"gachaTime": "2026-11-26T12:54+08:00", "poolId": "xianding", "itemType": 1, "itemId": "c1", "itemName": "枫糖", "rarity": 4}]},
    )
    assert len(state.capture.records) == 3


def test_payload_and_draft_roundtrip(tmp_path):
    state = CaptureState()
    state.apply_parsed("profile", {"profile": {"uid": "14598113254", "nickname": "非酋的眼泪"}})
    state.apply_parsed("bag", {"counts": {"souls": 37}})
    state.apply_parsed(
        "exploration",
        {"exploration": {"mode": "both", "percent": 0.3, "level": 0, "regions": [{"mapId": "name:雾叶密林", "name": "雾叶密林", "percent": 0.0}]}},
    )
    state.set_exploration(percent=0.3, level=0, regions=[Region(map_id="name:雾叶密林", name="雾叶密林", percent=0.0)])
    result = state.payload()
    assert result["errors"] == []
    assert result["payload"]["uid"] == "14598113254"
    assert result["payload"]["nickname"] == "非酋的眼泪"
    assert result["payload"]["ownedSoulCount"] == 37
    assert len(result["payload"]["explorations"]) == 1

    draft = tmp_path / "draft.json"
    state.save_draft(draft)
    restored = CaptureState()
    restored.load_draft(draft)
    assert restored.capture.player.uid == "14598113254"
    assert restored.payload()["payload"]["ownedSoulCount"] == 37
    json.loads(draft.read_text(encoding="utf-8"))


def test_remove_and_clear():
    state = CaptureState()
    state.add_record(GachaRecord(gacha_time="2026-11-26T12:53+08:00", pool_id="xianding", item_type=9, item_id="s1", rarity=3, item_name="焰境之灵"))
    assert len(state.capture.records) == 1
    state.remove_record(0)
    assert state.capture.records == []
    state.set_profile(uid="1", nickname="x")
    state.clear()
    assert state.capture.player.uid == ""
    assert state.images == []


def test_export_options_and_override_roundtrip(tmp_path):
    state = CaptureState()
    state.set_profile(uid="14598113254", nickname="非酋的眼泪")
    state.set_count("souls", 37)
    state.set_export_option("gacha", False)
    state.set_export_option("counts", False)
    payload = state.payload()["payload"]
    assert "ownedSoulCount" not in payload
    assert "gachaRecords" not in payload

    state.set_payload_override({"uid": "14598113254", "nickname": "手动昵称", "avatarBid": "199001"})
    payload = state.payload()["payload"]
    assert payload["nickname"] == "手动昵称"

    draft = tmp_path / "draft.json"
    state.save_draft(draft)
    restored = CaptureState()
    restored.load_draft(draft)
    assert restored.export_options["gacha"] is False
    assert restored.payload_override["nickname"] == "手动昵称"

    restored.clear_payload_override()
    assert restored.payload()["payload"]["nickname"] == "非酋的眼泪"


def test_section_snapshot_and_restore_for_recollect():
    state = CaptureState()
    state.apply_parsed("profile", {"profile": {"uid": "123", "nickname": "旅人"}}, "p.png")
    state.apply_parsed("character", {"characters": [{"bid": "108001", "name": "忒拉拉", "level": 12}]}, "c.png")
    state.apply_parsed("souls", {"souls": [{"id": "soul-1", "name": "灵子", "level": 2}]}, "s.png")
    state.apply_parsed("exploration", {"exploration": {"percent": 12.3, "regions": [{"mapId": "m", "name": "区域", "percent": 12.3}]}}, "e.png")
    snap = state.section_snapshot("characters")
    state.clear_section("characters")
    assert state.capture.characters == []
    assert state.capture.counts.characters is None
    state.restore_section("characters", snap)
    assert state.capture.characters[0].bid == "108001"
    assert state.capture.characters[0].level == 12

    snap = state.section_snapshot("exploration")
    state.clear_section("exploration")
    assert state.capture.exploration.percent is None
    state.restore_section("exploration", snap)
    assert state.capture.exploration.percent == 12.3
    assert state.capture.exploration.regions[0].name == "区域"

    snap = state.section_snapshot("profile")
    state.clear_section("profile")
    assert state.capture.player.uid == ""
    state.restore_section("profile", snap)
    assert state.capture.player.uid == "123"
