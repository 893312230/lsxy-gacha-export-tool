"""导出结果维护：对最终 payload 做纯数据操作，便于 GUI 与单测共用。"""

from __future__ import annotations

import copy
from typing import Any


def copy_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(payload)


def _list(payload: dict[str, Any], key: str) -> list:
    value = payload.get(key)
    if not isinstance(value, list):
        value = []
        payload[key] = value
    return value


def _dict(payload: dict[str, Any], key: str) -> dict:
    value = payload.get(key)
    if not isinstance(value, dict):
        value = {}
        payload[key] = value
    return value


def remove_character(payload: dict[str, Any], bid: str) -> dict[str, Any]:
    result = copy_payload(payload)
    result["ownedCharacterBids"] = [item for item in _list(result, "ownedCharacterBids") if str(item) != str(bid)]
    _dict(result, "buildsByCharacterBid").pop(str(bid), None)
    return result


def update_character(payload: dict[str, Any], bid: str, **fields: Any) -> dict[str, Any]:
    result = copy_payload(payload)
    bids = {str(item) for item in _list(result, "ownedCharacterBids")}
    if str(bid) not in bids:
        result["ownedCharacterBids"].append(str(bid))
    build = _dict(result, "buildsByCharacterBid").setdefault(str(bid), {})
    for key in ("level", "ascend", "bond", "spirit", "weapon", "armor", "equipScore"):
        if key in fields and fields[key] is not None:
            build[key] = fields[key]
    return result


def add_character(payload: dict[str, Any], bid: str, build: dict[str, Any] | None = None) -> dict[str, Any]:
    result = copy_payload(payload)
    if str(bid) not in {str(item) for item in _list(result, "ownedCharacterBids")}:
        result["ownedCharacterBids"].append(str(bid))
    if build:
        _dict(result, "buildsByCharacterBid")[str(bid)] = dict(build)
    return result


def remove_chibo(payload: dict[str, Any], config_id: str) -> dict[str, Any]:
    result = copy_payload(payload)
    result["ownedChiboIds"] = [item for item in _list(result, "ownedChiboIds") if str(item) != str(config_id)]
    return result


def add_chibo(payload: dict[str, Any], config_id: str) -> dict[str, Any]:
    result = copy_payload(payload)
    if str(config_id) not in {str(item) for item in _list(result, "ownedChiboIds")}:
        result["ownedChiboIds"].append(str(config_id))
    return result


def remove_soul(payload: dict[str, Any], soul_id: str) -> dict[str, Any]:
    result = copy_payload(payload)
    result["ownedSoulIds"] = [item for item in _list(result, "ownedSoulIds") if str(item) != str(soul_id)]
    _dict(result, "soulBuildsById").pop(str(soul_id), None)
    return result


def add_soul(payload: dict[str, Any], soul_id: str, build: dict[str, Any] | None = None) -> dict[str, Any]:
    result = copy_payload(payload)
    if str(soul_id) not in {str(item) for item in _list(result, "ownedSoulIds")}:
        result["ownedSoulIds"].append(str(soul_id))
    if build:
        _dict(result, "soulBuildsById")[str(soul_id)] = dict(build)
    return result


def remove_region(payload: dict[str, Any], map_id: str) -> dict[str, Any]:
    result = copy_payload(payload)
    regions = _list(result, "explorations")
    result["explorations"] = [item for item in regions if str(item.get("mapId")) != str(map_id)]
    return result


def add_region(payload: dict[str, Any], name: str, percent: float) -> dict[str, Any]:
    result = copy_payload(payload)
    name = (name or "").strip()
    if not name:
        return result
    regions = _list(result, "explorations")
    regions.append({"mapId": f"name:{name}", "name": name, "percent": percent, "level": None})
    return result


def update_player(payload: dict[str, Any], **fields: Any) -> dict[str, Any]:
    result = copy_payload(payload)
    for key in ("uid", "nickname", "playerPlayDays", "ownedCharacterCount", "ownedChiboCount", "ownedSoulCount"):
        if key in fields and fields[key] is not None:
            result[key] = fields[key]
    return result


def update_exploration(payload: dict[str, Any], percent: float | None) -> dict[str, Any]:
    result = copy_payload(payload)
    if percent is None:
        result.pop("explorationProgress", None)
    else:
        result["explorationProgress"] = percent
    return result


def remove_gacha_record(payload: dict[str, Any], record_id: str | None, index: int) -> dict[str, Any]:
    result = copy_payload(payload)
    records = _list(result, "gachaRecords")
    if record_id:
        result["gachaRecords"] = [item for item in records if str(item.get("id")) != str(record_id)]
    elif 0 <= index < len(records):
        result["gachaRecords"] = [item for i, item in enumerate(records) if i != index]
    return result


def clear_gacha(payload: dict[str, Any]) -> dict[str, Any]:
    result = copy_payload(payload)
    result["gachaRecords"] = []
    result["gachaPools"] = []
    return result


def clear_domain(payload: dict[str, Any], domain: str) -> dict[str, Any]:
    result = copy_payload(payload)
    if domain == "characters":
        result["ownedCharacterBids"] = []
        result["buildsByCharacterBid"] = {}
    elif domain == "chibos":
        result["ownedChiboIds"] = []
    elif domain == "souls":
        result["ownedSoulIds"] = []
        result["soulBuildsById"] = {}
    elif domain == "exploration":
        result.pop("explorationProgress", None)
        result["explorations"] = []
    elif domain == "gacha":
        return clear_gacha(result)
    return result
