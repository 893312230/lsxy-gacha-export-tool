from __future__ import annotations

import json

from lsxy_capture.model import Capture, GachaRecord
from lsxy_capture.screens.equipment import EquipmentResult
from lsxy_capture.screens.exploration import ExplorationResult
from lsxy_capture.screens.profile import ProfileResult
from lsxy_capture.session import CaptureSession


def make_record(minute: int = 53) -> GachaRecord:
    return GachaRecord(
        gacha_time=f"2026-11-26T12:{minute:02d}+08:00",
        gacha_time_raw=1795668780 + (minute - 53) * 60,
        pool_id="xianding",
        item_type=9,
        item_id="soul-0-074",
        item_name="焰境之灵",
        rarity=3,
    )


def test_merge_gacha_is_idempotent():
    session = CaptureSession(Capture())
    assert session.merge_gacha([make_record(), make_record()]) == 2
    assert session.merge_gacha([make_record(), make_record()]) == 0
    assert len(session.capture.records) == 2


def test_merge_gacha_appends_new_page():
    session = CaptureSession(Capture())
    assert session.merge_gacha([make_record()]) == 1
    # 另一页出现 3 条同指纹记录：整页追加（同一分钟内合法重复奖励不丢）
    assert session.merge_gacha([make_record(), make_record(), make_record()]) == 3
    assert len(session.capture.records) == 4


def test_upsert_character_by_bid():
    session = CaptureSession(Capture())
    first = EquipmentResult(character_name="忒拉拉", character_bid="108001", score=83, stats={"hp": 454})
    session.upsert_character(first)
    second = EquipmentResult(character_name="忒拉拉", character_bid="108001", score=120)
    session.upsert_character(second)
    assert len(session.capture.characters) == 1
    character = session.capture.characters[0]
    assert character.equip_score == 120
    assert character.stats["hp"] == 454


def test_profile_does_not_clear_values():
    session = CaptureSession(Capture())
    session.set_profile(ProfileResult(uid="14598113254", created_at="2026-11-26", play_days=2))
    session.set_profile(ProfileResult(uid="14598113254"))
    assert session.capture.player.created_at == "2026-11-26"
    assert session.capture.player.play_days == 2


def test_exploration_and_counts():
    session = CaptureSession(Capture())
    result = ExplorationResult()
    result.exploration.percent = 12.3
    result.exploration.mode = "global"
    session.set_exploration(result)
    session.set_counts({"characters": 7, "chibos": 12, "souls": None})
    assert session.capture.exploration.percent == 12.3
    assert session.capture.counts.characters == 7
    assert session.capture.counts.souls is None


def test_save_and_load(tmp_path):
    path = tmp_path / "capture.json"
    session = CaptureSession(Capture())
    session.set_profile(ProfileResult(uid="14598113254"))
    session.merge_gacha([make_record()])
    session.save(path)
    restored = CaptureSession.load(path)
    assert restored.capture.player.uid == "14598113254"
    assert len(restored.capture.records) == 1
    assert json.loads(path.read_text(encoding="utf-8"))["schema"] == "lsxy-capture/1"


def test_low_confidence_clears_when_resolved():
    session = CaptureSession(Capture())
    session.set_profile(ProfileResult(uid=None, created_at=None, nickname=None,
                                      low_confidence=["player.uid", "player.createdAt", "player.nickname"]))
    assert "player.uid" in session.capture.provenance.low_confidence_fields
    session.set_profile(ProfileResult(uid="14598113254", created_at="2026-11-26", nickname="旅人"))
    assert "player.uid" not in session.capture.provenance.low_confidence_fields
    assert "player.createdAt" not in session.capture.provenance.low_confidence_fields

    session.upsert_character(EquipmentResult(character_name="忒拉拉", character_bid="108001", score=None,
                                             low_confidence=["character.equipScore"]))
    assert "character.equipScore" in session.capture.provenance.low_confidence_fields
    session.upsert_character(EquipmentResult(character_name="忒拉拉", character_bid="108001", score=83))
    assert "character.equipScore" not in session.capture.provenance.low_confidence_fields
