"""capture.json -> 星原工坊导入 payload。

保持与 ``src/utils/playerProfileImport.js`` 的契约兼容：
- 已有字段：uid / nickname / avatarBid / explorationProgress /
  ownedCharacterBids / ownedChiboIds / ownedSoulIds / buildsByCharacterBid /
  gachaRecords；
- 本轮新增：playerPlayDays / 计数兜底 / builds[].equipScore /
  builds[].level / builds[].skillLevels / soulBuildsById / explorations[]。
未知字段会被现有 ``normalizePlayerProfilePayload`` 忽略，因此向后兼容。

小程序的导入语义是「提供了某个数据域就整段替换」。因此拥有列表和养成数据
只有在该名录确认完整时才写入 payload；只截到部分角色时宁可不导入，也不能
把小程序里已有的拥有标记/养成记录清空。
"""

from __future__ import annotations

import hashlib
import time
from datetime import datetime
from typing import Any

from .model import Capture, GachaRecord
from .pools import enrich_pools, pool_payload, summarize_pools

POOL_NAMES = {
    "xianding": "桃笺为契",
    "jidian": "绯影入怀",
    "newbie": "始源观测",
    "char-standard": "恒常观测",
    "soul-standard": "恒序观测",
}
DEFAULT_AVATAR_BID = "199001"

DEFAULT_EXPORT_OPTIONS: dict[str, bool] = {
    "profile": True,
    "counts": True,
    "exploration": True,
    "characters": True,
    "chibos": True,
    "souls": True,
    "gacha": True,
}


# 自制装备评分 v1：只依赖已采集的武器/防具强化等级，0~100。
# 武器 +80 / 防具 +90 为当前版本上限（与小程序 equipmentFields 一致）。
WEAPON_MAX_LEVEL = 80
ARMOR_MAX_LEVEL = 90


def enhancement_score(weapon: int | None, armor: int | None) -> int | None:
    """武器/防具强化等级 -> 0~100 的自制装备评分。

    这是“养成度”评分，不是官方装备评分：+80 武器与 +90 防具各占 50 分。
    两者都未知时返回 None；只采集到一项时另一项按 0 计。
    """
    if weapon is None and armor is None:
        return None
    weapon_ratio = min(max(int(weapon or 0), 0), WEAPON_MAX_LEVEL) / WEAPON_MAX_LEVEL
    armor_ratio = min(max(int(armor or 0), 0), ARMOR_MAX_LEVEL) / ARMOR_MAX_LEVEL
    return int(round((weapon_ratio + armor_ratio) * 50))


def collection_status(capture: Capture) -> dict[str, dict[str, Any]]:
    """各拥有名录的完整度。

    小程序端提供拥有列表/养成数据时会整段替换，因此这里必须判断「是否收齐」：
    - 角色/奇波：背包数量可读时必须 ``已采集 >= 数量``；数量不可读时靠用户勾选；
    - 灵子：背包「库存」按份数统计（含重复），无法与去重后的种类数直接比较，
      因此以用户勾选为准；
    - 未匹配到 BID/ID 的行一律视为不完整，避免上传后丢角色/灵子。
    """
    status: dict[str, dict[str, Any]] = {}
    specs = (
        ("characters", capture.characters, "bid", capture.counts.characters),
        ("chibos", capture.chibos, "config_id", capture.counts.chibos),
        ("souls", capture.souls, "id", capture.counts.souls),
    )
    for key, items, attr, count in specs:
        known = [item for item in items if getattr(item, attr, "")]
        expected = int(count) if count is not None else None
        explicit = bool(capture.collections_complete.get(key))
        if key == "souls":
            complete = explicit or (expected is not None and expected > 0 and len(known) >= expected)
        else:
            complete = expected is not None and expected > 0 and len(known) >= expected
            if expected is None and explicit:
                complete = True
        if len(known) < len(items):
            complete = False
        status[key] = {
            "known": len(known),
            "rows": len(items),
            "expected": expected,
            "complete": complete,
            "explicit": explicit,
        }
    return status


def _ms(record: GachaRecord) -> int:
    if record.gacha_time_raw:
        return int(record.gacha_time_raw) * 1000
    try:
        return int(datetime.fromisoformat(record.gacha_time).timestamp() * 1000)
    except ValueError:
        return 0


def _record_payload(
    record: GachaRecord,
    index: int,
    *,
    batch_id: str = "",
    batch_index: int = 0,
    batch_size: int = 1,
) -> dict[str, Any]:
    create_time = _ms(record)
    pool_id = record.pool_id or "unknown"
    item_key = record.item_id or record.item_name or "unknown"
    batch = batch_id or f"ocr-{pool_id}-{create_time // 1000}-0"
    dedupe = f"{pool_id}|{batch}|{batch_index}|{item_key}|{create_time}"
    digest = hashlib.sha1(dedupe.encode("utf-8")).hexdigest()[:16]
    return {
        "id": f"lsxy-{digest}",
        "dedupeKey": digest,
        "createTime": create_time,
        "poolId": pool_id,
        "poolName": POOL_NAMES.get(record.pool_id, record.pool_id or "未知卡池"),
        "itemName": record.item_name or "未知",
        "itemId": record.item_id or "",
        "rarity": record.rarity,
        "isUp": bool(record.is_up),
        "count": 1,
        "entryType": "pull",
        "batchId": batch,
        "batchIndex": batch_index,
        "batchSize": batch_size,
    }


def _records_payload(records: list[GachaRecord]) -> list[dict[str, Any]]:
    """按卡池+分钟分组，10 条一批；与 Flutter/旧 PC 导出的 batch 字段对齐。"""
    groups: dict[tuple[str, int], list[GachaRecord]] = {}
    for record in records:
        key = (record.pool_id or "unknown", _ms(record) // 60000)
        groups.setdefault(key, []).append(record)
    ordered = sorted(groups.items(), key=lambda item: max(_ms(record) for record in item[1]), reverse=True)
    output: list[dict[str, Any]] = []
    for (_pool, _minute), group in ordered:
        group = sorted(group, key=_ms)
        offset = 0
        batch_no = 0
        while offset < len(group):
            remaining = len(group) - offset
            size = 10 if remaining >= 10 else 1
            chunk = group[offset : offset + size]
            batch_id = f"ocr-{chunk[0].pool_id or 'unknown'}-{_ms(chunk[0]) // 1000}-{batch_no}"
            for index, record in enumerate(chunk):
                output.append(
                    _record_payload(
                        record,
                        offset + index,
                        batch_id=batch_id,
                        batch_index=index if size > 1 else 0,
                        batch_size=size,
                    )
                )
            offset += size
            batch_no += 1
    return output


def to_payload(capture: Capture, options: dict[str, Any] | None = None) -> dict[str, Any]:
    timestamp = int(time.time() * 1000)
    opts = {**DEFAULT_EXPORT_OPTIONS, **(options or {})}
    payload: dict[str, Any] = {
        "uid": capture.player.uid,
        "nickname": capture.player.nickname or "星临者",
        "avatarBid": DEFAULT_AVATAR_BID,
        "source": "ui-ocr",
        # 小程序直连读取 fetchedAt；中转/上传标准用 exportedAt，两者都带。
        "fetchedAt": timestamp,
        "exportedAt": timestamp,
    }

    if opts.get("profile", True):
        if capture.player.play_days is not None:
            payload["playerPlayDays"] = capture.player.play_days

    if opts.get("exploration", True):
        if capture.exploration.percent is not None:
            payload["explorationProgress"] = capture.exploration.percent
        if capture.exploration.regions:
            payload["explorations"] = [region.to_dict() for region in capture.exploration.regions]

    status = collection_status(capture)

    if opts.get("characters", True) and capture.characters and status["characters"]["complete"]:
        payload["ownedCharacterBids"] = [character.bid for character in capture.characters if character.bid]
        builds: dict[str, dict[str, Any]] = {}
        for character in capture.characters:
            if not character.bid:
                continue
            build: dict[str, Any] = {}
            if character.level is not None:
                build["level"] = character.level
            if character.rank is not None:
                build["ascend"] = character.rank
            if character.bond is not None:
                build["bond"] = character.bond
            if character.spirit is not None:
                build["spirit"] = character.spirit
            if character.weapon is not None:
                build["weapon"] = character.weapon
            if character.armor is not None:
                build["armor"] = character.armor
            if character.skill_levels:
                build["skillLevels"] = dict(character.skill_levels)
            if character.equip_score is not None:
                build["equipScore"] = character.equip_score
            elif character.weapon is not None or character.armor is not None:
                build["equipScore"] = enhancement_score(character.weapon, character.armor)
            if build:
                builds[character.bid] = build
        if builds:
            payload["buildsByCharacterBid"] = builds
    if opts.get("counts", True) and capture.counts.characters is not None:
        payload["ownedCharacterCount"] = capture.counts.characters

    if opts.get("chibos", True) and capture.chibos and status["chibos"]["complete"]:
        payload["ownedChiboIds"] = [chibo.config_id for chibo in capture.chibos if chibo.config_id]
    if opts.get("counts", True) and capture.counts.chibos is not None:
        payload["ownedChiboCount"] = capture.counts.chibos

    if opts.get("souls", True) and capture.souls and status["souls"]["complete"]:
        payload["ownedSoulIds"] = [soul.id for soul in capture.souls if soul.id]
        soul_builds: dict[str, dict[str, Any]] = {}
        for soul in capture.souls:
            if not soul.id:
                continue
            build: dict[str, Any] = {}
            if soul.level is not None:
                build["level"] = soul.level
            if soul.advance is not None:
                build["advance"] = soul.advance
            if build:
                soul_builds[soul.id] = build
        if soul_builds:
            payload["soulBuildsById"] = soul_builds
    if opts.get("counts", True) and capture.counts.souls is not None:
        payload["ownedSoulCount"] = capture.counts.souls

    if opts.get("gacha", True) and capture.records:
        payload["gachaRecords"] = _records_payload(capture.records)
        pools = enrich_pools(capture.pools or summarize_pools(capture.records))
        if pools:
            payload["gachaPools"] = [pool_payload(pool) for pool in pools]
    return payload


def summary(payload: dict[str, Any]) -> list[str]:
    rows = []
    rows.append(f"UID: {payload.get('uid') or '未识别'}")
    if payload.get("nickname"):
        rows.append(f"昵称: {payload['nickname']}")
    if "explorationProgress" in payload:
        rows.append(f"地图探索: {payload['explorationProgress']}%")
    if payload.get("explorations"):
        rows.append(f"探索区域: {len(payload['explorations'])} 个")
    characters = len(payload.get('ownedCharacterBids') or []) or (payload.get('ownedCharacterCount') or 0)
    chibos = len(payload.get('ownedChiboIds') or []) or (payload.get('ownedChiboCount') or 0)
    soul_count = payload.get('ownedSoulCount') or 0
    soul_kinds = len(payload.get('ownedSoulIds') or [])
    souls = soul_count or soul_kinds
    rows.append(f"拥有角色: {characters} 名")
    rows.append(f"拥有奇波: {chibos} 只")
    if soul_count and soul_kinds:
        rows.append(f"拥有灵子: {souls} 个（已收录 {soul_kinds} 种）")
    else:
        rows.append(f"拥有灵子: {souls} 个")
    rows.append(f"抽卡记录: {len(payload.get('gachaRecords') or [])} 条")
    return rows


def roster_notices(capture: Capture) -> list[str]:
    """名录不完整时的提示（导出页/状态栏展示）。"""
    status = collection_status(capture)
    notices: list[str] = []
    for key, label in (("characters", "角色"), ("chibos", "奇波"), ("souls", "灵子")):
        info = status[key]
        if not info["rows"] or info["complete"]:
            continue
        if info["expected"]:
            progress = f"{info['known']}/{info['expected']}"
        else:
            progress = str(info["known"])
        notices.append(
            f"{label}名录不完整（{progress}）：本次不会上传拥有列表/养成，"
            f"避免用部分数据覆盖已有数据；补齐后可在「名录」页标记完整。"
        )
    return notices
