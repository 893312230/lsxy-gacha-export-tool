from __future__ import annotations

from lsxy_capture.model import Capture, GachaRecord
from lsxy_capture.normalize import to_payload
from lsxy_capture.pools import summarize_pools

BASE = 1795668780


def record(index: int, pool: str, rarity: int, item: str = "soul-0-074") -> GachaRecord:
    return GachaRecord(
        gacha_time=f"2026-11-26T12:{index:02d}+08:00",
        gacha_time_raw=BASE + index * 60,
        pool_id=pool,
        item_type=9,
        item_id=item,
        item_name="焰境之灵",
        rarity=rarity,
    )


def test_summarize_pools_counts_and_pity():
    records = [
        record(0, "xianding", 3),
        record(1, "xianding", 3),
        record(2, "xianding", 5),
        record(3, "xianding", 3),
        record(4, "xianding", 3),
        record(5, "jidian", 3),
        record(6, "jidian", 3),
    ]
    pools = summarize_pools(records)
    assert [pool.pool_id for pool in pools] == ["xianding", "jidian"]

    xianding = pools[0]
    assert xianding.category == 1
    assert xianding.name == "桃笺为契"
    assert xianding.draw_count == 5
    assert xianding.five_star_count == 1
    assert xianding.pity_count == 2
    assert xianding.last_five_star_time == "2026-11-26T12:02+08:00"

    jidian = pools[1]
    assert jidian.category == 2
    assert jidian.draw_count == 2
    assert jidian.five_star_count == 0
    assert jidian.pity_count == 2
    assert jidian.last_five_star_time is None


def test_payload_includes_pool_stats_without_capture_pools():
    capture = Capture(records=[record(0, "xianding", 5), record(1, "xianding", 3)])
    payload = to_payload(capture)
    pool = payload["gachaPools"][0]
    assert pool["poolId"] == "xianding"
    assert pool["name"] == "桃笺为契"
    assert pool["category"] == 1
    assert pool["drawCount"] == 2
    assert pool["pityCount"] == 1
    assert pool["fiveStarCount"] == 1
    assert pool["lastFiveStarTime"] == "2026-11-26T12:00+08:00"
    # 静态信息来自 data/pools.json（概率/UP/档期）
    assert pool["startAt"] and pool["endAt"]
    assert pool["rates"]["fiveStar"] == 0.8
    assert any("涂山小玉" in item for item in pool["featured"])


def test_static_pools_cover_all_categories():
    from lsxy_capture.pools import load_static_pools

    static = load_static_pools()
    assert set(static) == {"xianding", "jidian", "newbie", "char-standard", "soul-standard"}
    assert static["xianding"]["rates"]["fiveStar"] == 0.8
    assert static["jidian"]["rates"]["guarantee"] == 80
    assert static["xianding"]["startAt"] and static["xianding"]["endAt"]
    assert any("涂山小玉" in item for item in static["xianding"]["featured"])
