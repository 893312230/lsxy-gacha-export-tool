"""抽卡记录 -> 卡池汇总（玩家侧"每个卡池的所有信息"）。

能从记录推出的：
- 每池抽数、五星数、上次五星时间、当前保底计数（距上次五星的抽数）；
- 静态信息（概率/UP/档期）来自官方公告或云端配置，不在采集器内硬编码。

保底语义：五星出现后计数归零；无五星历史时计数等于该池记录数。
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from .model import GachaPool, GachaRecord

CATEGORY_BY_POOL = {
    "xianding": 1,
    "jidian": 2,
    "newbie": 8,
    "char-standard": 9,
    "soul-standard": 10,
}
POOL_NAMES = {
    "xianding": "桃笺为契",
    "jidian": "绯影入怀",
    "newbie": "始源观测",
    "char-standard": "恒常观测",
    "soul-standard": "恒序观测",
}


def _static_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "data" / "pools.json"
    return Path(__file__).resolve().parents[2] / "data" / "pools.json"


@lru_cache(maxsize=1)
def load_static_pools() -> dict[str, dict]:
    path = _static_path()
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("pools") or {}


def enrich_pools(pools: list[GachaPool], static: dict[str, dict] | None = None) -> list[GachaPool]:
    """用卡池公告/观测详情里的静态信息补全概率、UP、档期。"""
    static = static if static is not None else load_static_pools()
    for pool in pools:
        meta = static.get(pool.pool_id)
        if not meta:
            continue
        pool.name = pool.name or meta.get("name")
        pool.start_at = pool.start_at or meta.get("startAt")
        pool.end_at = pool.end_at or meta.get("endAt")
        pool.rates = pool.rates or meta.get("rates")
        pool.featured = pool.featured or meta.get("featured")
    return pools


def summarize_pools(records: list[GachaRecord], static: dict[str, dict] | None = None) -> list[GachaPool]:
    grouped: dict[str, list[GachaRecord]] = defaultdict(list)
    for record in records:
        grouped[record.pool_id or "unknown"].append(record)

    pools: list[GachaPool] = []
    for pool_id, items in grouped.items():
        ordered = sorted(
            items,
            key=lambda item: (item.gacha_time_raw or 0, item.item_id, item.rarity),
        )
        five_stars = [item for item in ordered if item.rarity == 5]
        if five_stars:
            last_five_index = max(index for index, item in enumerate(ordered) if item.rarity == 5)
            pity = len(ordered) - last_five_index - 1
            last_five_time = five_stars[-1].gacha_time
        else:
            pity = len(ordered)
            last_five_time = None
        pools.append(
            GachaPool(
                pool_id=pool_id,
                name=POOL_NAMES.get(pool_id),
                category=CATEGORY_BY_POOL.get(pool_id),
                draw_count=len(ordered),
                pity_count=pity,
                five_star_count=len(five_stars),
                last_five_star_time=last_five_time,
            )
        )
    pools.sort(key=lambda pool: (pool.category or 999, pool.pool_id))
    return enrich_pools(pools, static)


def pool_payload(pool: GachaPool) -> dict:
    return {
        "poolId": pool.pool_id,
        "name": pool.name,
        "category": pool.category,
        "startAt": pool.start_at,
        "endAt": pool.end_at,
        "rates": pool.rates,
        "featured": pool.featured,
        "drawCount": pool.draw_count,
        "pityCount": pool.pity_count,
        "fiveStarCount": pool.five_star_count,
        "lastFiveStarTime": pool.last_five_star_time,
    }
