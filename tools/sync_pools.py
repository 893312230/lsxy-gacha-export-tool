"""把游戏内/官网采集的卡池静态信息整理成 data/pools.json。

输入：`game_20261126_pools.json`（in-game 观测详情 + 官网公告采集，字段 name/type/startTime/endTime/
fiveStarRate/fourStarRate/guarantee/softPity/upRate/upGuaranteed/tenPullMinRarity/featured/ratesText/sourceUrl/poolAnnouncement）。
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

CATEGORY_BY_POOL = {
    "xianding": 1,
    "jidian": 2,
    "newbie": 8,
    "char-standard": 9,
    "soul-standard": 10,
}
POOL_BY_KEYWORD = {
    "弦定观测": "xianding",
    "羁点观测": "jidian",
    "新手观测": "newbie",
    "始源观测": "newbie",
    "角色常驻": "char-standard",
    "恒常观测": "char-standard",
    "灵子常驻": "soul-standard",
    "恒序观测": "soul-standard",
}


def pool_key(name: str) -> str | None:
    for keyword, key in POOL_BY_KEYWORD.items():
        if keyword in name:
            return key
    return None


def clean_name(name: str) -> str:
    quoted = re.search(r"「([^」]+)」", name)
    if quoted:
        return quoted.group(1)
    # "始源观测（新手观测）" -> "始源观测"；括号内容只是类别说明
    return re.sub(r"[（(][^）)]*[）)]", "", name).strip() or name


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 data/pools.json")
    parser.add_argument("--source", default=r"D:/ap_work/out/game_20261126_pools.json")
    parser.add_argument("--out", default="data/pools.json")
    args = parser.parse_args()

    data = json.loads(Path(args.source).read_text(encoding="utf-8"))
    pools: dict[str, dict] = {}
    for item in data.get("pools") or []:
        name = str(item.get("name") or "")
        key = pool_key(name)
        if not key:
            continue
        rates = {
            "fiveStar": item.get("fiveStarRate"),
            "fourStar": item.get("fourStarRate"),
            "guarantee": item.get("guarantee"),
            "softPity": item.get("softPity"),
            "upRate": item.get("upRate"),
            "upGuaranteed": item.get("upGuaranteed"),
            "tenPullMinRarity": item.get("tenPullMinRarity"),
            "text": item.get("ratesText"),
        }
        pools[key] = {
            "name": clean_name(name),
            "category": CATEGORY_BY_POOL.get(key),
            "startAt": item.get("startTime") or None,
            "endAt": item.get("endTime") or None,
            "rates": {k: v for k, v in rates.items() if v not in (None, "")},
            "featured": item.get("featured") or [],
            "sourceUrl": item.get("sourceUrl"),
            "announcementUrl": item.get("poolAnnouncement"),
        }
    payload = {
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "source": args.source,
        "pools": pools,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    for key, item in pools.items():
        print(f"{key:14s} {item['name']:8s} {item['startAt']} -> {item['endAt'] or '长期'}")
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
