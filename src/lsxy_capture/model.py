"""capture.json 数据模型（与 schema/capture.schema.json 对齐）。

只做轻量校验：采集结果是给人复核的中间产物，宁可保留可疑值并打低置信，
也不要在解析阶段直接丢弃。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from . import SCHEMA_ID, __version__

PLATFORMS = ("win", "android", "ios")
SOURCES = ("ui-ocr", "manual", "protocol", "mixed")


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass
class GameInfo:
    platform: str = "win"
    app_version: str | None = None
    resource_version: str | None = None
    resolution: str | None = None
    captured_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "appVersion": self.app_version,
            "resourceVersion": self.resource_version,
            "resolution": self.resolution,
            "capturedAt": self.captured_at,
        }


@dataclass
class Player:
    uid: str = ""
    zone_id: int | None = None
    player_id: int | None = None
    nickname: str | None = None
    level: int | None = None
    created_at: str | None = None
    created_at_raw: int | None = None
    play_days: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "zoneId": self.zone_id,
            "playerId": self.player_id,
            "nickname": self.nickname,
            "level": self.level,
            "createdAt": self.created_at,
            "createdAtRaw": self.created_at_raw,
            "playDays": self.play_days,
        }


@dataclass
class Character:
    bid: str
    name: str
    level: int | None = None
    star: int | None = None
    rank: int | None = None
    bond: int | None = None
    spirit: bool | None = None
    equip_score: int | None = None
    weapon: int | None = None
    armor: int | None = None
    skill_levels: dict[str, int] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)
    ornaments: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "bid": self.bid,
            "name": self.name,
            "level": self.level,
            "star": self.star,
            "rank": self.rank,
            "bond": self.bond,
            "spirit": self.spirit,
            "equipScore": self.equip_score,
            "weapon": self.weapon,
            "armor": self.armor,
        }
        if self.skill_levels:
            data["skillLevels"] = dict(self.skill_levels)
        if self.stats:
            data["stats"] = self.stats
        if self.ornaments:
            data["ornaments"] = self.ornaments
        return data


@dataclass
class Chibo:
    config_id: str
    name: str | None = None
    level: int | None = None
    rank: int | None = None
    grade: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "configId": self.config_id,
            "name": self.name,
            "level": self.level,
            "rank": self.rank,
            "grade": self.grade,
        }


@dataclass
class Soul:
    id: str
    name: str | None = None
    level: int | None = None
    advance: int | None = None
    rank: int | None = None
    count: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "level": self.level,
            "advance": self.advance,
            "rank": self.rank,
            "count": self.count,
        }


@dataclass
class Region:
    map_id: str
    name: str | None = None
    percent: float | None = None
    level: int | None = None
    missions_done: int | None = None
    missions_total: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "mapId": self.map_id,
            "name": self.name,
            "percent": self.percent,
            "level": self.level,
            "missionsDone": self.missions_done,
            "missionsTotal": self.missions_total,
        }


@dataclass
class Exploration:
    mode: str = "both"  # global / per-region / both
    percent: float | None = None
    level: int | None = None
    regions: list[Region] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "percent": self.percent,
            "level": self.level,
            "regions": [r.to_dict() for r in self.regions],
        }


@dataclass
class GachaPool:
    pool_id: str
    name: str | None = None
    category: int | None = None
    start_at: str | None = None
    end_at: str | None = None
    rates: dict[str, Any] | None = None
    featured: list[Any] | None = None
    draw_count: int | None = None
    pity_count: int | None = None
    five_star_count: int | None = None
    last_five_star_time: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "poolId": self.pool_id,
            "name": self.name,
            "category": self.category,
            "startAt": self.start_at,
            "endAt": self.end_at,
            "rates": self.rates,
            "featured": self.featured,
            "drawCount": self.draw_count,
            "pityCount": self.pity_count,
            "fiveStarCount": self.five_star_count,
            "lastFiveStarTime": self.last_five_star_time,
        }


@dataclass
class GachaRecord:
    gacha_time: str
    pool_id: str
    item_type: int
    item_id: str
    rarity: int
    record_id: str | None = None
    gacha_time_raw: int | None = None
    item_name: str | None = None
    is_up: bool | None = None
    reward_index: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "recordId": self.record_id,
            "gachaTime": self.gacha_time,
            "gachaTimeRaw": self.gacha_time_raw,
            "poolId": self.pool_id,
            "itemType": self.item_type,
            "itemId": self.item_id,
            "itemName": self.item_name,
            "rarity": self.rarity,
            "isUp": self.is_up,
            "rewardIndex": self.reward_index,
        }


@dataclass
class Counts:
    characters: int | None = None
    chibos: int | None = None
    souls: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Provenance:
    source: str = "ui-ocr"
    reviewed: bool = False
    screens: dict[str, Any] = field(default_factory=dict)
    low_confidence_fields: list[str] = field(default_factory=list)
    tool_version: str = __version__
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "reviewed": self.reviewed,
            "screens": self.screens,
            "lowConfidenceFields": self.low_confidence_fields,
            "toolVersion": self.tool_version,
            "notes": self.notes,
        }


@dataclass
class Capture:
    schema: str = SCHEMA_ID
    game: GameInfo = field(default_factory=GameInfo)
    player: Player = field(default_factory=Player)
    counts: Counts = field(default_factory=Counts)
    characters: list[Character] = field(default_factory=list)
    chibos: list[Chibo] = field(default_factory=list)
    souls: list[Soul] = field(default_factory=list)
    exploration: Exploration = field(default_factory=Exploration)
    pools: list[GachaPool] = field(default_factory=list)
    records: list[GachaRecord] = field(default_factory=list)
    provenance: Provenance = field(default_factory=Provenance)
    # 名录是否完整。小程序导入会整段替换拥有列表/养成，只有完整名录才上传，
    # 否则只截到几名角色也会把小程序里已有的拥有标记清空。
    collections_complete: dict[str, bool] = field(
        default_factory=lambda: {"characters": False, "chibos": False, "souls": False}
    )

    # ---- 序列化 ----
    def to_dict(self) -> dict[str, Any]:
        gacha: dict[str, Any] = {
            "pools": [p.to_dict() for p in self.pools],
            "records": [r.to_dict() for r in self.records],
        }
        return {
            "schema": self.schema,
            "game": self.game.to_dict(),
            "player": self.player.to_dict(),
            "counts": self.counts.to_dict(),
            "characters": [c.to_dict() for c in self.characters],
            "chibos": [c.to_dict() for c in self.chibos],
            "souls": [s.to_dict() for s in self.souls],
            "exploration": self.exploration.to_dict(),
            "gacha": gacha,
            "provenance": self.provenance.to_dict(),
            "collectionsComplete": dict(self.collections_complete),
        }

    # ---- 校验 ----
    def validate(self) -> list[str]:
        """返回错误列表；空列表代表通过。"""
        errors: list[str] = []
        if self.schema != SCHEMA_ID:
            errors.append(f"schema 必须是 {SCHEMA_ID}")
        if self.game.platform not in PLATFORMS:
            errors.append(f"platform 必须是 {PLATFORMS}")
        if not self.player.uid:
            errors.append("缺少玩家 UID")
        elif not self.player.uid.isdigit() or len(self.player.uid) > 20:
            errors.append("UID 必须是 1~20 位数字")
        if self.provenance.source not in SOURCES:
            errors.append(f"source 必须是 {SOURCES}")
        pct = self.exploration.percent
        if pct is not None and not (0 <= pct <= 100):
            errors.append("探索度必须在 0~100")
        for region in self.exploration.regions:
            if region.percent is not None and not (0 <= region.percent <= 100):
                errors.append(f"区域 {region.map_id} 探索度越界")
        for record in self.records:
            if record.rarity not in (3, 4, 5):
                errors.append(f"卡片稀有度异常: {record.rarity}")
            if not record.pool_id:
                errors.append("抽卡记录缺少 poolId")
        return errors

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Capture":
        game = data.get("game") or {}
        player = data.get("player") or {}
        counts = data.get("counts") or {}
        exploration = data.get("exploration") or {}
        gacha = data.get("gacha") or {}
        provenance = data.get("provenance") or {}

        capture = cls(
            schema=data.get("schema") or SCHEMA_ID,
            game=GameInfo(
                platform=game.get("platform") or "win",
                app_version=game.get("appVersion"),
                resource_version=game.get("resourceVersion"),
                resolution=game.get("resolution"),
                captured_at=game.get("capturedAt") or _now_iso(),
            ),
            player=Player(
                uid=str(player.get("uid") or ""),
                zone_id=player.get("zoneId"),
                player_id=player.get("playerId"),
                nickname=player.get("nickname"),
                level=player.get("level"),
                created_at=player.get("createdAt"),
                created_at_raw=player.get("createdAtRaw"),
                play_days=player.get("playDays"),
            ),
            counts=Counts(
                characters=counts.get("characters"),
                chibos=counts.get("chibos"),
                souls=counts.get("souls"),
            ),
            characters=[
                Character(
                    bid=str(item.get("bid") or ""),
                    name=str(item.get("name") or ""),
                    level=item.get("level"),
                    star=item.get("star"),
                    rank=item.get("rank"),
                    bond=item.get("bond"),
                    spirit=item.get("spirit"),
                    equip_score=item.get("equipScore"),
                    weapon=item.get("weapon"),
                    armor=item.get("armor"),
                    skill_levels={
                        str(key): int(value)
                        for key, value in (item.get("skillLevels") or {}).items()
                        if value is not None
                    },
                    stats=item.get("stats") or {},
                    ornaments=item.get("ornaments") or [],
                )
                for item in data.get("characters") or []
            ],
            chibos=[
                Chibo(
                    config_id=str(item.get("configId") or ""),
                    name=item.get("name"),
                    level=item.get("level"),
                    rank=item.get("rank"),
                    grade=item.get("grade"),
                )
                for item in data.get("chibos") or []
            ],
            souls=[
                Soul(
                    id=str(item.get("id") or ""),
                    name=item.get("name"),
                    level=item.get("level"),
                    advance=item.get("advance"),
                    rank=item.get("rank"),
                    count=item.get("count"),
                )
                for item in data.get("souls") or []
            ],
            exploration=Exploration(
                mode=exploration.get("mode") or "both",
                percent=exploration.get("percent"),
                level=exploration.get("level"),
                regions=[
                    Region(
                        map_id=str(item.get("mapId") or ""),
                        name=item.get("name"),
                        percent=item.get("percent"),
                        level=item.get("level"),
                        missions_done=item.get("missionsDone"),
                        missions_total=item.get("missionsTotal"),
                    )
                    for item in exploration.get("regions") or []
                ],
            ),
            pools=[
                GachaPool(
                    pool_id=str(item.get("poolId") or ""),
                    name=item.get("name"),
                    category=item.get("category"),
                    start_at=item.get("startAt"),
                    end_at=item.get("endAt"),
                    rates=item.get("rates"),
                    featured=item.get("featured"),
                    draw_count=item.get("drawCount"),
                    pity_count=item.get("pityCount"),
                    five_star_count=item.get("fiveStarCount"),
                    last_five_star_time=item.get("lastFiveStarTime"),
                )
                for item in gacha.get("pools") or []
            ],
            records=[
                GachaRecord(
                    gacha_time=str(item.get("gachaTime") or ""),
                    pool_id=str(item.get("poolId") or ""),
                    item_type=int(item.get("itemType") or 0),
                    item_id=str(item.get("itemId") or ""),
                    rarity=int(item.get("rarity") or 0),
                    record_id=item.get("recordId"),
                    gacha_time_raw=item.get("gachaTimeRaw"),
                    item_name=item.get("itemName"),
                    is_up=item.get("isUp"),
                    reward_index=item.get("rewardIndex"),
                )
                for item in gacha.get("records") or []
            ],
            provenance=Provenance(
                source=provenance.get("source") or "ui-ocr",
                reviewed=bool(provenance.get("reviewed")),
                screens=provenance.get("screens") or {},
                low_confidence_fields=provenance.get("lowConfidenceFields") or [],
                tool_version=provenance.get("toolVersion") or __version__,
                notes=provenance.get("notes") or "",
            ),
            collections_complete={
                key: bool((data.get("collectionsComplete") or {}).get(key))
                for key in ("characters", "chibos", "souls")
            },
        )
        return capture
