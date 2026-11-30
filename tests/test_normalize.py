from __future__ import annotations

from lsxy_capture.model import (
    Capture,
    Character,
    Chibo,
    Counts,
    Exploration,
    GachaRecord,
    Player,
    Region,
    Soul,
)
from lsxy_capture.normalize import enhancement_score, summary, to_payload


def make_capture() -> Capture:
    return Capture(
        player=Player(
            uid="14598113254",
            nickname="非酋的眼泪",
            created_at="2026-11-26",
            play_days=2,
        ),
        counts=Counts(characters=2, chibos=1, souls=1),
        characters=[
            Character(bid="108001", name="忒拉拉", level=12, rank=1, equip_score=83, weapon=5, armor=6),
            Character(bid="199008", name="枫糖", level=1, rank=0, equip_score=120),
        ],
        chibos=[Chibo(config_id="500110", name="宝蓝雏龙", level=1)],
        souls=[Soul(id="soul-101014-083", name="一梦千约", level=5, advance=2)],
        exploration=Exploration(
            mode="both",
            percent=12.3,
            level=3,
            regions=[Region(map_id="name:新芽山谷", name="新芽山谷", percent=45.6, level=2)],
        ),
        records=[
            GachaRecord(
                gacha_time="2026-11-26T12:53+08:00",
                gacha_time_raw=1795668780,
                pool_id="xianding",
                item_type=9,
                item_id="soul-101014-083",
                item_name="一梦千约",
                rarity=3,
            )
        ],
    )


def test_capture_roundtrip():
    capture = make_capture()
    assert capture.validate() == []
    restored = Capture.from_dict(capture.to_dict())
    assert restored.player.uid == capture.player.uid
    assert restored.characters[0].equip_score == 83
    assert restored.records[0].gacha_time_raw == 1795668780
    assert restored.exploration.regions[0].percent == 45.6


def test_payload_contract():
    payload = to_payload(make_capture())
    assert payload["uid"] == "14598113254"
    assert payload["source"] == "ui-ocr"
    assert "playerCreatedAt" not in payload
    assert payload["playerPlayDays"] == 2
    assert payload["explorationProgress"] == 12.3
    assert payload["explorations"][0]["mapId"] == "name:新芽山谷"
    assert payload["ownedCharacterBids"] == ["108001", "199008"]
    assert payload["buildsByCharacterBid"]["108001"] == {"level": 12, "ascend": 1, "equipScore": 83, "weapon": 5, "armor": 6}
    assert payload["ownedChiboIds"] == ["500110"]
    assert payload["ownedChiboCount"] == 1
    assert payload["ownedSoulIds"] == ["soul-101014-083"]
    assert payload["ownedSoulCount"] == 1

    record = payload["gachaRecords"][0]
    assert record["createTime"] == 1795668780 * 1000
    assert record["poolId"] == "xianding"
    assert record["poolName"] == "桃笺为契"
    assert record["itemName"] == "一梦千约"
    assert record["rarity"] == 3


def test_summary_lines():
    lines = summary(to_payload(make_capture()))
    text = "\n".join(lines)
    assert "UID: 14598113254" in text
    assert "创号日期" not in text
    assert "抽卡记录: 1 条" in text


def test_enhancement_score_fallback():
    capture = make_capture()
    capture.characters = [
        Character(bid="108002", name="璐璐卡", weapon=80, armor=90),
        Character(bid="102001", name="莉莉", weapon=0, armor=0),
        Character(bid="108003", name="米蒂"),
    ]
    payload = to_payload(capture)
    builds = payload["buildsByCharacterBid"]
    assert builds["108002"]["equipScore"] == 100
    assert builds["102001"]["equipScore"] == 0
    assert "108003" not in builds
    assert enhancement_score(None, None) is None
    assert enhancement_score(40, 45) == 50


def test_export_options_omit_domains():
    capture = make_capture()
    payload = to_payload(capture, {"gacha": False, "counts": False, "characters": False})
    assert "gachaRecords" not in payload
    assert "ownedCharacterBids" not in payload
    assert "buildsByCharacterBid" not in payload
    assert "ownedCharacterCount" not in payload
    assert payload["uid"] == "14598113254"


def test_build_payload_adds_envelope():
    from lsxy_capture.service import build_payload

    result = build_payload(make_capture())
    assert result["payload"]["schemaVersion"] == "lsxy-player/v1"
    assert result["payload"]["kind"] == "playerProfile"


def test_gacha_batch_fields():
    capture = make_capture()
    capture.records = [
        GachaRecord(
            gacha_time="2026-11-26T12:53+08:00",
            gacha_time_raw=1795668780,
            pool_id="xianding",
            item_type=1,
            item_id=f"c{index}",
            item_name=f"角色{index}",
            rarity=4,
        )
        for index in range(12)
    ]
    records = to_payload(capture)["gachaRecords"]
    assert len(records) == 12
    assert {record["batchSize"] for record in records[:10]} == {10}
    assert [record["batchIndex"] for record in records[:10]] == list(range(10))
    assert records[10]["batchSize"] == 1
    assert records[0]["entryType"] == "pull"
    assert records[0]["dedupeKey"]
    assert records[0]["id"].startswith("lsxy-")
