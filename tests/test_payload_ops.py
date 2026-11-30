from __future__ import annotations

from lsxy_capture.ui.payload_ops import (
    add_character,
    add_chibo,
    clear_gacha,
    remove_character,
    remove_chibo,
    remove_gacha_record,
    remove_region,
    remove_soul,
    update_character,
    update_exploration,
    update_player,
)


def payload():
    return {
        "schemaVersion": "lsxy-player/v1",
        "kind": "playerProfile",
        "uid": "123",
        "nickname": "旅人",
        "ownedCharacterBids": ["108001", "199008"],
        "buildsByCharacterBid": {
            "108001": {"level": 12, "weapon": 5, "armor": 6},
            "199008": {"level": 1},
        },
        "ownedChiboIds": ["500023"],
        "ownedSoulIds": ["soul-1"],
        "soulBuildsById": {"soul-1": {"level": 2, "advance": 1}},
        "explorations": [
            {"mapId": "name:新芽山谷", "name": "新芽山谷", "percent": 45.6},
            {"mapId": "name:狼嚎平原", "name": "狼嚎平原", "percent": 1},
        ],
        "gachaRecords": [{"id": "a", "itemName": "甲"}, {"id": "b", "itemName": "乙"}],
        "gachaPools": [{"poolId": "p"}],
    }


def test_remove_character_cleans_bid_and_build():
    result = remove_character(payload(), "108001")
    assert result["ownedCharacterBids"] == ["199008"]
    assert "108001" not in result["buildsByCharacterBid"]
    assert result["schemaVersion"] == "lsxy-player/v1"


def test_update_and_add_character_keep_schema():
    result = update_character(payload(), "108001", level=30, weapon=10)
    assert result["buildsByCharacterBid"]["108001"]["level"] == 30
    assert result["buildsByCharacterBid"]["108001"]["weapon"] == 10
    added = add_character(result, "108002", {"level": 1})
    assert "108002" in added["ownedCharacterBids"]
    assert added["buildsByCharacterBid"]["108002"] == {"level": 1}


def test_remove_chibo_and_soul():
    result = remove_chibo(payload(), "500023")
    assert result["ownedChiboIds"] == []
    result = remove_soul(result, "soul-1")
    assert result["ownedSoulIds"] == []
    assert result["soulBuildsById"] == {}


def test_add_chibo():
    result = add_chibo(payload(), "500024")
    assert result["ownedChiboIds"] == ["500023", "500024"]


def test_player_exploration_and_regions():
    result = update_player(payload(), nickname="新名字", ownedCharacterCount=2)
    assert result["nickname"] == "新名字"
    assert result["ownedCharacterCount"] == 2
    result = update_exploration(result, 12.3)
    assert result["explorationProgress"] == 12.3
    result = remove_region(result, "name:狼嚎平原")
    assert [item["mapId"] for item in result["explorations"]] == ["name:新芽山谷"]


def test_gacha_remove_by_id_and_clear():
    result = remove_gacha_record(payload(), "a", 0)
    assert [item["id"] for item in result["gachaRecords"]] == ["b"]
    result = clear_gacha(result)
    assert result["gachaRecords"] == []
    assert result["gachaPools"] == []
