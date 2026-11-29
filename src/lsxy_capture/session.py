"""采集会话：把多张界面截图的结果合并成一份 capture.json。

合并规则：
- profile / exploration / counts：新值覆盖旧值，None 不覆盖；
- character：按 bid（其次按名字）upsert，只覆盖非 None 字段；
- gacha：按"记录指纹"做多重集取大合并——同一页重复采集不会翻倍，
  同一分钟内合法重复的同名奖励会保留（计数取两次采集的较大值）。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .model import Capture, Character, GachaRecord
from .screens.equipment import EquipmentResult
from .screens.exploration import ExplorationResult
from .screens.profile import ProfileResult


def _fingerprint(record: GachaRecord) -> tuple:
    return (
        record.gacha_time_raw if record.gacha_time_raw is not None else record.gacha_time,
        record.pool_id,
        record.item_id or record.item_name or "",
        record.rarity,
    )


def _page_hash(records: list[GachaRecord]) -> str:
    keys = sorted(_fingerprint(record) for record in records)
    blob = json.dumps(keys, ensure_ascii=False, default=str)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


class CaptureSession:
    def __init__(self, capture: Capture | None = None) -> None:
        self.capture = capture or Capture()

    # ---- 持久化 ----
    @classmethod
    def load(cls, path: str | Path) -> "CaptureSession":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(Capture.from_dict(data))

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.capture.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8"
        )

    # ---- 合并 ----
    def _mark_screen(self, screen: str, image: str | None) -> None:
        self.capture.provenance.screens[screen] = {
            "image": image,
            "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }

    def set_profile(self, result: ProfileResult, image: str | None = None) -> None:
        player = self.capture.player
        if result.uid:
            player.uid = result.uid
        if result.nickname:
            player.nickname = result.nickname
        if result.created_at:
            player.created_at = result.created_at
        if result.play_days is not None:
            player.play_days = result.play_days
        self._extend_low_confidence(result.low_confidence)
        for field, value in (("player.uid", player.uid), ("player.createdAt", player.created_at), ("player.nickname", player.nickname)):
            if value:
                self._clear_low_confidence(field)
        self._mark_screen("profile", image)

    def upsert_character(self, result: EquipmentResult, image: str | None = None) -> None:
        if not result.character_bid and not result.character_name:
            self._extend_low_confidence(["character.identity"])
            self._mark_screen("equipment", image)
            return
        target: Character | None = None
        for character in self.capture.characters:
            if result.character_bid and character.bid == result.character_bid:
                target = character
                break
            if not result.character_bid and result.character_name and character.name == result.character_name:
                target = character
                break
        if target is None:
            target = Character(
                bid=result.character_bid or "",
                name=result.character_name or "",
            )
            self.capture.characters.append(target)
        if result.character_name:
            target.name = result.character_name
        if result.character_bid:
            target.bid = result.character_bid
        if result.score is not None:
            target.equip_score = result.score
        if result.weapon is not None:
            target.weapon = result.weapon
        if result.armor is not None:
            target.armor = result.armor
        if result.stats:
            target.stats.update(result.stats)
        self._extend_low_confidence(result.low_confidence)
        if target.equip_score is not None:
            self._clear_low_confidence("character.equipScore")
        if target.bid:
            self._clear_low_confidence("character.identity")
        self._mark_screen(f"equipment:{target.name or target.bid}", image)

    def set_exploration(self, result: ExplorationResult, image: str | None = None) -> None:
        exploration = result.exploration
        if exploration.percent is not None:
            self.capture.exploration.percent = exploration.percent
        if exploration.level is not None:
            self.capture.exploration.level = exploration.level
        if exploration.regions:
            self.capture.exploration.regions = exploration.regions
        self.capture.exploration.mode = exploration.mode
        self._extend_low_confidence(result.low_confidence)
        if self.capture.exploration.percent is not None:
            self._clear_low_confidence("exploration.percent")
        self._mark_screen("exploration", image)

    def set_counts(self, counts: dict[str, int | None], image: str | None = None) -> None:
        if counts.get("characters") is not None:
            self.capture.counts.characters = counts["characters"]
        if counts.get("chibos") is not None:
            self.capture.counts.chibos = counts["chibos"]
        if counts.get("souls") is not None:
            self.capture.counts.souls = counts["souls"]
        self._mark_screen("bag", image)

    def merge_gacha(self, records: Iterable[GachaRecord], image: str | None = None) -> int:
        """按"页"合并：同一页重复截图跳过，不同页整页追加。

        抽卡历史是分钟级时间 + 每页 5 行，同一分钟内出现同物品的合法重复
        很常见，因此不能按单条记录去重；这里用整页指纹判断是否重复截图。
        """
        incoming = list(records)
        self._mark_screen("gacha", image)
        if not incoming:
            return 0
        page_hash = _page_hash(incoming)
        pages = self.capture.provenance.screens.setdefault("gachaPages", [])
        if page_hash in pages:
            return 0
        pages.append(page_hash)
        self.capture.records.extend(incoming)
        self.capture.records.sort(
            key=lambda item: (item.gacha_time_raw or 0, item.pool_id, item.item_id)
        )
        return len(incoming)

    def _extend_low_confidence(self, fields: Iterable[str]) -> None:
        current = set(self.capture.provenance.low_confidence_fields)
        current.update(fields)
        self.capture.provenance.low_confidence_fields = sorted(current)

    def _clear_low_confidence(self, field: str) -> None:
        if field in self.capture.provenance.low_confidence_fields:
            self.capture.provenance.low_confidence_fields = [
                item for item in self.capture.provenance.low_confidence_fields if item != field
            ]

    # ---- 兜底 ----
    def fill_counts_from_lists(self) -> None:
        counts = self.capture.counts
        if counts.characters is None and self.capture.characters:
            counts.characters = len(self.capture.characters)
        if counts.chibos is None and self.capture.chibos:
            counts.chibos = len(self.capture.chibos)
        if counts.souls is None and self.capture.souls:
            counts.souls = len(self.capture.souls)

    def finalize(self) -> None:
        """收尾：补计数、按记录汇总卡池。"""
        from .pools import summarize_pools

        self.fill_counts_from_lists()
        if self.capture.records:
            self.capture.pools = summarize_pools(self.capture.records)
