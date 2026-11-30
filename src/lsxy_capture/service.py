"""桌面客户端与手机上传页共用的采集服务层。

只做「图片 -> OCR 框 -> 采集片段 -> 合并 / payload」的纯 Python 逻辑，
不依赖 FastAPI 或 Qt，方便在 GUI、Web 和测试里复用。
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .dictionaries import DictionarySet, default_dict_dir
from .model import Capture
from .normalize import roster_notices, summary, to_payload
from .ocr import Box, ocr_image
from .relay import RelayError, upload_player
from .screens import bag as bag_screen
from .screens import character as character_screen
from .screens import chibo as chibo_screen
from .screens import equipment as equipment_screen
from .screens import exploration as exploration_screen
from .screens import profile as profile_screen
from .screens import soul as soul_screen
from .screens.detect import detect_bag_kind, detect_screen
from .screens.gacha import parse_rows, rows_to_records

_dictionaries: DictionarySet | None = None


def dictionaries() -> DictionarySet:
    global _dictionaries
    if _dictionaries is None:
        _dictionaries = DictionarySet(default_dict_dir())
    return _dictionaries


def character_options() -> list[dict[str, str]]:
    data = []
    for entry in dictionaries().tables.get("characters", []):
        name = entry.get("name")
        bid = entry.get("bid") or entry.get("id")
        if name and bid:
            data.append({"name": str(name), "bid": str(bid)})
    data.sort(key=lambda item: item["name"])
    return data


def soul_options() -> list[dict[str, str]]:
    data = []
    for entry in dictionaries().tables.get("souls", []):
        name = entry.get("name")
        soul_id = entry.get("id")
        if name and soul_id:
            data.append({"name": str(name), "id": str(soul_id)})
    data.sort(key=lambda item: item["name"])
    return data


def chibo_options() -> list[dict[str, str]]:
    data = []
    for entry in dictionaries().tables.get("chibos", []):
        name = entry.get("name")
        chibo_id = entry.get("id")
        if name and chibo_id:
            data.append({"name": str(name), "id": str(chibo_id)})
    data.sort(key=lambda item: item["name"])
    return data


def parse_boxes(
    screen: str,
    boxes: list[Box],
    tab: str | None = None,
    bag_kind: str | None = None,
    character_name: str | None = None,
) -> dict[str, Any]:
    """一屏 OCR 结果 -> 局部采集结构（与前端 mergeResult 对应）。"""
    result: dict[str, Any] = {"screen": screen, "warnings": []}
    if not boxes:
        result["warnings"].append("未识别到文字")
        return result

    if screen == "profile":
        parsed = profile_screen.parse_profile(boxes)
        result["profile"] = {
            key: value
            for key, value in {
                "uid": parsed.uid,
                "nickname": parsed.nickname,
                "createdAt": parsed.created_at,
                "playDays": parsed.play_days,
            }.items()
            if value is not None
        }
        result["warnings"].extend(parsed.low_confidence)
    elif screen == "equipment":
        parsed = equipment_screen.parse_equipment_page(boxes, dictionaries())
        if not parsed.character_name and character_name:
            match = dictionaries().match("characters", character_name)
            parsed.character_name = match.name or character_name
            parsed.character_bid = match.id or parsed.character_bid
        result["characters"] = [
            {
                "bid": parsed.character_bid or "",
                "name": parsed.character_name or "",
                "equipScore": parsed.score,
                "weapon": parsed.weapon,
                "armor": parsed.armor,
                "stats": parsed.stats,
            }
        ]
        result["warnings"].extend(parsed.low_confidence)
    elif screen == "character":
        parsed = character_screen.parse_character_detail(boxes, dictionaries())
        if not parsed.name and character_name:
            match = dictionaries().match("characters", character_name)
            parsed.name = match.name or character_name
            parsed.bid = match.id or parsed.bid
        result["characters"] = [
            {
                "bid": parsed.bid or "",
                "name": parsed.name or "",
                "level": parsed.level,
                "skillLevels": parsed.skill_levels,
                "stats": parsed.stats,
            }
        ]
        result["warnings"].extend(parsed.low_confidence)
    elif screen == "souls":
        parsed = soul_screen.parse_soul_panel(boxes, dictionaries())
        if parsed.name or parsed.soul_id:
            result["souls"] = [
                {
                    "id": parsed.soul_id or "",
                    "name": parsed.name or "",
                    "level": parsed.level,
                }
            ]
        result["warnings"].extend(parsed.low_confidence)
    elif screen == "chibos":
        parsed = chibo_screen.parse_chibo_panel(boxes, dictionaries())
        if parsed.name or parsed.config_id:
            result["chibos"] = [
                {
                    "configId": parsed.config_id or "",
                    "name": parsed.name or "",
                    "level": parsed.level,
                }
            ]
        result["warnings"].extend(parsed.low_confidence)
    elif screen == "exploration":
        parsed = exploration_screen.parse_exploration(boxes)
        result["exploration"] = parsed.exploration.to_dict()
        result["warnings"].extend(parsed.low_confidence)
    elif screen == "bag":
        counts = bag_screen.parse_counts(boxes, kind=bag_kind)
        result["counts"] = {key: value for key, value in counts.items() if value is not None}
        if bag_kind == "souls":
            # 灵子背包右侧会展示当前选中灵子的名称与等级，顺手采集一条。
            parsed = soul_screen.parse_soul_panel(boxes, dictionaries())
            if parsed.soul_id or parsed.level is not None:
                result["souls"] = [
                    {
                        "id": parsed.soul_id or "",
                        "name": parsed.name or "",
                        "level": parsed.level,
                    }
                ]
                result["warnings"].extend(parsed.low_confidence)
    elif screen == "gacha":
        rows = parse_rows(boxes, tab_hint=tab)
        records, corrections = rows_to_records(rows, dictionaries())
        result["records"] = [record.to_dict() for record in records]
        result["corrections"] = [
            {"raw": raw, "fixed": fixed, "score": score} for raw, fixed, score in corrections
        ]
    return result


def merge_result(merged: dict[str, Any], result: dict[str, Any]) -> None:
    for key, value in result.items():
        if key == "warnings":
            merged["warnings"].extend(value)
        elif key in ("profile", "counts"):
            merged.setdefault(key, {}).update(value)
        elif key in ("characters", "souls", "chibos"):
            merged.setdefault(key, []).extend(value)
        elif key == "exploration":
            merged["exploration"] = value
        elif key in ("records", "corrections"):
            merged.setdefault(key, []).extend(value)
        else:
            merged[key] = value


def _read_image(source: str | Path | bytes | bytearray | Any) -> Any:
    from PIL import Image, ImageOps

    if isinstance(source, (bytes, bytearray)):
        image = Image.open(io.BytesIO(bytes(source)))
    elif isinstance(source, (str, Path)):
        image = Image.open(source)
    else:
        return source
    return ImageOps.exif_transpose(image).convert("RGB")


@dataclass
class ImageResult:
    """单张截图的识别结果，保留来源与界面分类供复核页展示。"""

    path: str = ""
    screen: str | None = None
    confidence: float = 0.0
    hint: str | None = None
    warnings: list[str] = field(default_factory=list)
    boxes: list[Box] = field(default_factory=list)
    result: dict[str, Any] = field(default_factory=dict)


def parse_image(
    source: str | Path | bytes | bytearray | Any,
    screen: str,
    *,
    tab: str | None = None,
    bag_kind: str | None = None,
    character_name: str | None = None,
    path: str = "",
) -> ImageResult:
    boxes = ocr_image(_read_image(source), screen=screen)
    result = parse_boxes(screen, boxes, tab, bag_kind, character_name)
    return ImageResult(
        path=path or (str(source) if isinstance(source, (str, Path)) else ""),
        screen=screen,
        confidence=1.0,
        warnings=list(result.get("warnings", [])),
        boxes=boxes,
        result=result,
    )


def parse_images(
    sources: Iterable[str | Path | bytes | bytearray | Any],
    screen: str,
    *,
    tab: str | None = None,
    bag_kind: str | None = None,
    character_name: str | None = None,
) -> dict[str, Any]:
    merged: dict[str, Any] = {"screen": screen, "warnings": []}
    for index, source in enumerate(sources):
        try:
            result = parse_boxes(
                screen,
                ocr_image(_read_image(source), screen=screen),
                tab,
                bag_kind,
                character_name,
            )
        except Exception as error:  # 单张失败不影响其余
            merged["warnings"].append(f"第 {index + 1} 张识别失败: {error}")
            continue
        merge_result(merged, result)
    return merged


def auto_parse_image(source: str | Path | bytes | bytearray | Any, character_name: str | None = None) -> ImageResult:
    from .ocr import ocr_image

    boxes = ocr_image(_read_image(source))
    screen, confidence, _ = detect_screen(boxes)
    if screen is None:
        from .screens.detect import UID_RE

        if any(UID_RE.search(box.get("text", "")) for box in boxes):
            hint = "profile"
            warning = "含 UID 但无法判断界面（如为名片/主界面，可在顶部手填 UID）"
        else:
            hint = None
            warning = "无法判断界面，已跳过"
        return ImageResult(
            screen=None,
            confidence=round(confidence, 2),
            hint=hint,
            warnings=[warning],
            result={},
        )
    kind = detect_bag_kind(boxes) if screen == "bag" else None
    # 界面已确定后按该界面的区域重新识别（角色详情/灵子/奇波需要放大右侧面板）。
    parsed = parse_image(source, screen, bag_kind=kind, character_name=character_name)
    parsed.confidence = round(confidence, 2)
    return parsed


def auto_parse_images(sources: Iterable[str | Path | bytes | bytearray | Any], character_name: str | None = None) -> dict[str, Any]:
    merged: dict[str, Any] = {"warnings": [], "screens": []}
    for index, source in enumerate(sources):
        try:
            item = auto_parse_image(source, character_name)
        except Exception as error:  # 单张失败不影响其余
            merged["warnings"].append(f"第 {index + 1} 张识别失败: {error}")
            merged["screens"].append({"index": index, "screen": None, "confidence": 0.0})
            continue
        merged["screens"].append(
            {
                "index": index,
                "screen": item.screen,
                "confidence": item.confidence,
                **({"hint": item.hint} if item.hint else {}),
            }
        )
        if item.screen is None:
            merged["warnings"].append(f"第 {index + 1} 张{item.warnings[0]}")
            continue
        merge_result(merged, item.result)
        if item.warnings:
            merged["screens"][-1]["warnings"] = item.warnings
    return merged


def build_payload(capture: Capture, options: dict[str, Any] | None = None) -> dict[str, Any]:
    errors = capture.validate()
    body = to_payload(capture, options)
    payload = {"schemaVersion": "lsxy-player/v1", "kind": "playerProfile", **body}
    return {
        "payload": payload,
        "errors": errors,
        "summary": summary(payload),
        "notices": roster_notices(capture),
    }


def upload_capture(base_url: str, payload: dict[str, Any], token: str = "") -> dict[str, Any]:
    if payload.get("schemaVersion") == "lsxy-player/v1" and payload.get("kind") == "playerProfile":
        body = payload
    else:
        body = {
            "schemaVersion": "lsxy-player/v1",
            "kind": "playerProfile",
            **payload,
        }
    return upload_player(base_url, body, token=token)


__all__ = [
    "ImageResult",
    "RelayError",
    "auto_parse_image",
    "auto_parse_images",
    "build_payload",
    "character_options",
    "chibo_options",
    "dictionaries",
    "merge_result",
    "parse_boxes",
    "parse_image",
    "parse_images",
    "soul_options",
    "upload_capture",
]
