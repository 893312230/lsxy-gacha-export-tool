"""客户端采集状态：图片、合并、复核、草稿与导出。

纯 Python（不依赖 Qt），便于单测；GUI 只负责展示与调用。
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from ..model import Capture, Character, Chibo, Exploration, GachaRecord, Region, Soul
from ..normalize import DEFAULT_EXPORT_OPTIONS, enhancement_score, summary
from ..service import ImageResult, auto_parse_image, build_payload, parse_boxes
from ..ocr import ocr_image


@dataclass
class ImageItem:
    path: str
    screen: str | None
    confidence: float = 0.0
    hint: str | None = None
    warnings: list[str] = field(default_factory=list)
    boxes: list[dict[str, Any]] = field(default_factory=list)


def _number(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


SECTION_SCREENS = {
    "profile": ("profile",),
    "characters": ("character", "equipment"),
    "souls": ("souls", "bag"),
    "chibos": ("chibos",),
    "gacha": ("gacha",),
    "exploration": ("exploration",),
}


class CaptureState:
    def __init__(self) -> None:
        self.capture = Capture()
        self.capture.game.platform = "win"
        self.images: list[ImageItem] = []
        self.warnings: list[str] = []
        self.record_pages: list[tuple[Any, ...]] = []
        self.export_options: dict[str, bool] = dict(DEFAULT_EXPORT_OPTIONS)
        self.payload_override: dict[str, Any] | None = None

    # ---- 识别结果 ----
    def add_parsed(
        self,
        path: str,
        screen: str | None,
        result: dict[str, Any],
        *,
        boxes: list[dict[str, Any]] | None = None,
        confidence: float = 1.0,
        warnings: list[str] | None = None,
        hint: str | None = None,
    ) -> ImageItem:
        item = ImageItem(
            path=path,
            screen=screen,
            confidence=confidence,
            hint=hint,
            warnings=list(warnings if warnings is not None else result.get("warnings", [])),
            boxes=boxes or [],
        )
        self.images.append(item)
        self.warnings.extend(item.warnings)
        if screen:
            self._apply(result, screen)
            self._note_screen(screen, path)
        return item

    def add_image(
        self,
        path: str,
        screen: str,
        *,
        bag_kind: str | None = None,
        character_name: str | None = None,
        boxes: list[dict[str, Any]] | None = None,
    ) -> ImageItem:
        boxes = boxes if boxes is not None else ocr_image(path, screen=screen)
        result = parse_boxes(screen, boxes, bag_kind=bag_kind, character_name=character_name)
        return self.add_parsed(path, screen, result, boxes=boxes)

    def add_auto(self, path: str, *, boxes: list[dict[str, Any]] | None = None) -> ImageItem:
        if boxes is None:
            boxes = ocr_image(path)
        from ..screens.detect import detect_bag_kind, detect_screen

        screen, confidence, _ = detect_screen(boxes)
        if screen is None:
            from ..screens.detect import UID_RE

            hint = "profile" if any(UID_RE.search(box.get("text", "")) for box in boxes) else None
            warning = (
                "含 UID 但无法判断界面（如为名片/主界面，可在名片页手填 UID）"
                if hint
                else "无法判断界面，已跳过"
            )
            return self.add_parsed(
                path,
                None,
                {},
                boxes=boxes,
                confidence=round(confidence, 2),
                warnings=[warning],
                hint=hint,
            )
        kind = detect_bag_kind(boxes) if screen == "bag" else None
        result = parse_boxes(screen, boxes, bag_kind=kind)
        return self.add_parsed(
            path,
            screen,
            result,
            boxes=boxes,
            confidence=round(confidence, 2),
        )

    def _note_screen(self, screen: str, path: str) -> None:
        screens = self.capture.provenance.screens
        paths = screens.setdefault(screen, [])
        if path not in paths:
            paths.append(path)

    def _apply(self, result: dict[str, Any], screen: str) -> None:
        profile = result.get("profile")
        if profile:
            if profile.get("uid"):
                self.capture.player.uid = str(profile["uid"])
            if profile.get("nickname"):
                self.capture.player.nickname = str(profile["nickname"])
            if profile.get("createdAt"):
                self.capture.player.created_at = str(profile["createdAt"])
            if profile.get("playDays") is not None:
                self.capture.player.play_days = _number(profile["playDays"])

        counts = result.get("counts") or {}
        for key, value in counts.items():
            if value is not None and hasattr(self.capture.counts, key):
                setattr(self.capture.counts, key, _number(value))

        for data in result.get("characters") or []:
            bid = str(data.get("bid") or "")
            name = str(data.get("name") or "")
            if not bid and name and self.capture.player.nickname and name == self.capture.player.nickname:
                # 主角名就是主界面 HUD 昵称；详情页标题与昵称一致时按主角 BID 归档。
                bid = "199001"
            self.upsert_character(
                bid=bid,
                name=name,
                level=_number(data.get("level")),
                rank=_number(data.get("rank")),
                weapon=_number(data.get("weapon")),
                armor=_number(data.get("armor")),
                equip_score=_number(data.get("equipScore")),
                skill_levels=data.get("skillLevels") or {},
                stats=data.get("stats") or {},
            )

        for data in result.get("souls") or []:
            self.upsert_soul(
                soul_id=str(data.get("id") or ""),
                name=str(data.get("name") or ""),
                level=_number(data.get("level")),
                advance=_number(data.get("advance")),
            )

        for data in result.get("chibos") or []:
            self.upsert_chibo(
                config_id=str(data.get("configId") or ""),
                name=str(data.get("name") or ""),
                level=_number(data.get("level")),
            )

        exploration = result.get("exploration")
        if exploration:
            self.capture.exploration = Exploration(
                mode=str(exploration.get("mode") or "both"),
                percent=_float(exploration.get("percent")),
                level=_number(exploration.get("level")),
                regions=[
                    Region(
                        map_id=str(region.get("mapId") or ""),
                        name=region.get("name"),
                        percent=_float(region.get("percent")),
                        level=_number(region.get("level")),
                        missions_done=_number(region.get("missionsDone")),
                        missions_total=_number(region.get("missionsTotal")),
                    )
                    for region in exploration.get("regions") or []
                ],
            )

        records = result.get("records") or []
        if records:
            signature = tuple(
                sorted(
                    (
                        record.get("gachaTime"),
                        record.get("itemName"),
                        record.get("rarity"),
                        record.get("poolId"),
                    )
                    for record in records
                )
            )
            if signature in self.record_pages:
                return
            self.record_pages.append(signature)
            for record in records:
                self.capture.records.append(
                    GachaRecord(
                        gacha_time=str(record.get("gachaTime") or ""),
                        gacha_time_raw=record.get("gachaTimeRaw"),
                        pool_id=str(record.get("poolId") or "unknown"),
                        item_type=int(record.get("itemType") or 0),
                        item_id=str(record.get("itemId") or ""),
                        item_name=record.get("itemName"),
                        rarity=int(record.get("rarity") or 3),
                        record_id=record.get("recordId"),
                        is_up=record.get("isUp"),
                        reward_index=record.get("rewardIndex"),
                    )
                )

    # ---- 单项重采快照 ----
    def section_snapshot(self, section: str) -> dict[str, Any]:
        """保存一个数据域及其截图，供重采失败时恢复。"""
        capture = self.capture
        data: dict[str, Any] = {"images": [], "record_pages": []}
        screens = SECTION_SCREENS.get(section, ())
        data["images"] = [copy.deepcopy(item) for item in self.images if item.screen in screens]
        if section == "profile":
            data["player"] = copy.deepcopy(capture.player)
        elif section == "characters":
            data["characters"] = copy.deepcopy(capture.characters)
            data["count"] = capture.counts.characters
            data["complete"] = capture.collections_complete.get("characters", False)
        elif section == "chibos":
            data["chibos"] = copy.deepcopy(capture.chibos)
            data["count"] = capture.counts.chibos
            data["complete"] = capture.collections_complete.get("chibos", False)
        elif section == "souls":
            data["souls"] = copy.deepcopy(capture.souls)
            data["count"] = capture.counts.souls
            data["complete"] = capture.collections_complete.get("souls", False)
        elif section == "gacha":
            data["records"] = copy.deepcopy(capture.records)
            data["record_pages"] = list(self.record_pages)
        elif section == "exploration":
            data["exploration"] = copy.deepcopy(capture.exploration)
        return data

    def clear_section(self, section: str) -> None:
        """清空一个数据域；调用方应先 section_snapshot，失败时 restore。"""
        capture = self.capture
        if section == "profile":
            capture.player.uid = ""
            capture.player.nickname = None
            capture.player.created_at = None
            capture.player.play_days = None
        elif section == "characters":
            capture.characters.clear()
            capture.counts.characters = None
            capture.collections_complete["characters"] = False
        elif section == "chibos":
            capture.chibos.clear()
            capture.counts.chibos = None
            capture.collections_complete["chibos"] = False
        elif section == "souls":
            capture.souls.clear()
            capture.counts.souls = None
            capture.collections_complete["souls"] = False
        elif section == "gacha":
            capture.records.clear()
            self.record_pages.clear()
        elif section == "exploration":
            capture.exploration = Exploration()
        screens = SECTION_SCREENS.get(section, ())
        self.images = [item for item in self.images if item.screen not in screens]

    def restore_section(self, section: str, data: dict[str, Any]) -> None:
        capture = self.capture
        if section == "profile" and "player" in data:
            capture.player = data["player"]
        elif section == "characters" and "characters" in data:
            capture.characters = data["characters"]
            capture.counts.characters = data.get("count")
            capture.collections_complete["characters"] = bool(data.get("complete"))
        elif section == "chibos" and "chibos" in data:
            capture.chibos = data["chibos"]
            capture.counts.chibos = data.get("count")
            capture.collections_complete["chibos"] = bool(data.get("complete"))
        elif section == "souls" and "souls" in data:
            capture.souls = data["souls"]
            capture.counts.souls = data.get("count")
            capture.collections_complete["souls"] = bool(data.get("complete"))
        elif section == "gacha" and "records" in data:
            capture.records = data["records"]
            self.record_pages = list(data.get("record_pages") or [])
        elif section == "exploration" and "exploration" in data:
            capture.exploration = data["exploration"]
        screens = SECTION_SCREENS.get(section, ())
        self.images = [item for item in self.images if item.screen not in screens]
        self.images.extend(copy.deepcopy(data.get("images") or []))

    # ---- 人工复核 ----
    def apply_parsed(self, screen: str, result: dict[str, Any], path: str = "") -> None:
        """把一份解析结果并入状态（测试/导入 JSON 时用）。"""
        self._apply(result, screen)
        if path:
            self._note_screen(screen, path)

    def set_profile(
        self,
        *,
        uid: str | None = None,
        nickname: str | None = None,
        created_at: str | None = None,
        play_days: int | None = None,
    ) -> None:
        if uid is not None:
            self.capture.player.uid = uid.strip()
        if nickname is not None:
            self.capture.player.nickname = nickname.strip() or None
        if created_at is not None:
            self.capture.player.created_at = created_at.strip() or None
        if play_days is not None:
            self.capture.player.play_days = play_days

    def set_count(self, kind: str, value: int | None) -> None:
        if hasattr(self.capture.counts, kind):
            setattr(self.capture.counts, kind, value)

    def upsert_character(
        self,
        *,
        bid: str,
        name: str,
        level: int | None = None,
        rank: int | None = None,
        weapon: int | None = None,
        armor: int | None = None,
        equip_score: int | None = None,
        skill_levels: dict[str, Any] | None = None,
        stats: dict[str, Any] | None = None,
    ) -> Character:
        target: Character | None = None
        if bid:
            target = next((item for item in self.capture.characters if item.bid == bid), None)
        if target is None and name:
            # 同名行即使已有 BID 也合并，避免主角自定义名字在后续页重复入表。
            target = next((item for item in self.capture.characters if item.name == name), None)
        if target is None and bid:
            # 装备页先以「未指定角色」入表，用户复核时再指定：复用那一行。
            target = next(
                (item for item in self.capture.characters if not item.bid and not item.name),
                None,
            )
        if target is None:
            target = Character(bid=bid, name=name)
            self.capture.characters.append(target)
        if bid:
            target.bid = bid
        if name:
            target.name = name
        if level is not None:
            target.level = level
        if rank is not None:
            target.rank = rank
        if weapon is not None:
            target.weapon = weapon
        if armor is not None:
            target.armor = armor
        if skill_levels:
            target.skill_levels.update(
                {str(key): int(value) for key, value in skill_levels.items() if value is not None}
            )
        if stats:
            target.stats = {**target.stats, **stats}
        target.equip_score = equip_score if equip_score is not None else enhancement_score(target.weapon, target.armor)
        # 同一角色被多次识别（先空名后指定）时合并重复行。
        if target.bid:
            duplicates = [
                item
                for item in self.capture.characters
                if item is not target and item.bid == target.bid and not item.name
            ]
            for duplicate in duplicates:
                if duplicate.weapon is not None and target.weapon is None:
                    target.weapon = duplicate.weapon
                if duplicate.armor is not None and target.armor is None:
                    target.armor = duplicate.armor
                if duplicate.level is not None and target.level is None:
                    target.level = duplicate.level
                self.capture.characters.remove(duplicate)
        return target

    def set_character_bid(self, character: Character, bid: str, name: str) -> None:
        """复核页把「未匹配角色」指定为词典角色。"""
        character.bid = bid
        character.name = name
        # 与已存在的同 BID 行合并。
        existing = next(
            (item for item in self.capture.characters if item is not character and item.bid == bid),
            None,
        )
        if existing is None:
            return
        for field_name in ("level", "rank", "weapon", "armor", "equip_score"):
            if getattr(character, field_name) is not None and getattr(existing, field_name) is None:
                setattr(existing, field_name, getattr(character, field_name))
        existing.skill_levels.update(character.skill_levels)
        existing.stats = {**existing.stats, **character.stats}
        self.capture.characters.remove(character)

    def upsert_soul(
        self,
        *,
        soul_id: str,
        name: str,
        level: int | None = None,
        advance: int | None = None,
    ) -> Soul:
        target: Soul | None = None
        if soul_id:
            target = next((item for item in self.capture.souls if item.id == soul_id), None)
        if target is None and name:
            target = next((item for item in self.capture.souls if item.name == name and not item.id), None)
        if target is None:
            target = Soul(id=soul_id, name=name)
            self.capture.souls.append(target)
        if soul_id:
            target.id = soul_id
        if name:
            target.name = name
        if level is not None:
            target.level = level
        if advance is not None:
            target.advance = advance
        return target

    def upsert_chibo(
        self,
        *,
        config_id: str,
        name: str,
        level: int | None = None,
    ) -> Chibo:
        target: Chibo | None = None
        if config_id:
            target = next((item for item in self.capture.chibos if item.config_id == config_id), None)
        if target is None:
            target = Chibo(config_id=config_id, name=name)
            self.capture.chibos.append(target)
        if config_id:
            target.config_id = config_id
        if name:
            target.name = name
        if level is not None:
            target.level = level
        return target

    def remove_soul(self, soul: Soul) -> None:
        for index, item in enumerate(self.capture.souls):
            if item is soul:
                del self.capture.souls[index]
                return

    def remove_chibo(self, chibo: Chibo) -> None:
        for index, item in enumerate(self.capture.chibos):
            if item is chibo:
                del self.capture.chibos[index]
                return

    def set_collection_complete(self, kind: str, value: bool) -> None:
        if kind in self.capture.collections_complete:
            self.capture.collections_complete[kind] = bool(value)

    def remove_character(self, character: Character) -> None:
        for index, item in enumerate(self.capture.characters):
            if item is character:
                del self.capture.characters[index]
                return

    def remove_character_at(self, index: int) -> None:
        if 0 <= index < len(self.capture.characters):
            del self.capture.characters[index]

    def set_exploration(self, *, percent: float | None, level: int | None, regions: list[Region] | None = None) -> None:
        self.capture.exploration.percent = percent
        self.capture.exploration.level = level
        if regions is not None:
            self.capture.exploration.regions = regions

    def add_record(self, record: GachaRecord) -> None:
        self.capture.records.append(record)

    def remove_record(self, index: int) -> None:
        if 0 <= index < len(self.capture.records):
            del self.capture.records[index]

    def edit_record(self, record: GachaRecord, **fields: Any) -> None:
        for key, value in fields.items():
            if hasattr(record, key):
                setattr(record, key, value)

    def edit_character(self, character: Character, **fields: Any) -> None:
        new_bid = str(fields.pop("bid", character.bid) or "")
        new_name = str(fields.pop("name", character.name) or "")
        for key, value in fields.items():
            if hasattr(character, key):
                setattr(character, key, value)
        if "weapon" in fields or "armor" in fields or "equip_score" in fields:
            if character.equip_score is None:
                character.equip_score = enhancement_score(character.weapon, character.armor)
        if new_bid and new_bid != character.bid:
            self.set_character_bid(character, new_bid, new_name or character.name)
        else:
            if new_name:
                character.name = new_name

    def edit_soul(self, soul: Soul, **fields: Any) -> None:
        for key, value in fields.items():
            if hasattr(soul, key):
                setattr(soul, key, value)

    def edit_chibo(self, chibo: Chibo, **fields: Any) -> None:
        for key, value in fields.items():
            if hasattr(chibo, key):
                setattr(chibo, key, value)

    def set_export_option(self, key: str, value: bool) -> None:
        if key in self.export_options:
            self.export_options[key] = bool(value)

    def set_payload_override(self, payload: dict[str, Any] | None) -> None:
        self.payload_override = dict(payload) if payload else None

    def clear_payload_override(self) -> None:
        self.payload_override = None

    def clear_records(self) -> None:
        self.capture.records.clear()
        self.record_pages.clear()

    def clear(self) -> None:
        self.capture = Capture()
        self.capture.game.platform = "win"
        self.images.clear()
        self.warnings.clear()
        self.record_pages.clear()
        self.export_options = dict(DEFAULT_EXPORT_OPTIONS)
        self.payload_override = None

    # ---- 导出 ----
    def payload(self) -> dict[str, Any]:
        if not self.capture.player.nickname:
            self.capture.player.nickname = None
        self.capture.provenance.reviewed = False
        self.capture.provenance.low_confidence_fields = sorted(
            {warning for warning in self.warnings if "." in warning}
        )
        result = build_payload(self.capture, self.export_options)
        if self.payload_override is not None:
            result["payload"] = dict(self.payload_override)
            result["summary"] = summary(result["payload"])
        return result

    def summary(self) -> list[str]:
        return self.payload().get("summary") or []

    # ---- 草稿 ----
    def to_draft(self) -> dict[str, Any]:
        return {
            "capture": self.capture.to_dict(),
            "images": [
                {
                    "path": item.path,
                    "screen": item.screen,
                    "confidence": item.confidence,
                    "hint": item.hint,
                    "warnings": item.warnings,
                }
                for item in self.images
            ],
            "recordPages": [list(page) for page in self.record_pages],
            "exportOptions": dict(self.export_options),
            "payloadOverride": self.payload_override,
        }

    def save_draft(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_draft(), ensure_ascii=False, indent=2), encoding="utf-8")

    def load_draft(self, path: str | Path) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        capture = Capture.from_dict(data.get("capture") or {})
        self.capture = capture
        self.images = [
            ImageItem(
                path=item.get("path", ""),
                screen=item.get("screen"),
                confidence=float(item.get("confidence") or 0),
                hint=item.get("hint"),
                warnings=list(item.get("warnings") or []),
            )
            for item in data.get("images") or []
        ]
        self.record_pages = [tuple(page) for page in data.get("recordPages") or []]
        self.warnings = [warning for item in self.images for warning in item.warnings]
        options = data.get("exportOptions") or {}
        self.export_options = {**DEFAULT_EXPORT_OPTIONS, **{key: bool(value) for key, value in options.items() if key in DEFAULT_EXPORT_OPTIONS}}
        override = data.get("payloadOverride")
        self.payload_override = dict(override) if isinstance(override, dict) else None
