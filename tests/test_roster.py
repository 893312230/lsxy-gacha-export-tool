from __future__ import annotations

from pathlib import Path

from lsxy_capture.dictionaries import DictionarySet, default_dict_dir
from lsxy_capture.model import Capture, Character, Chibo, Soul
from lsxy_capture.normalize import collection_status, to_payload
from lsxy_capture.ocr import ocr_image
from lsxy_capture.screens.character import parse_character_detail
from lsxy_capture.screens.chibo import parse_chibo_panel
from lsxy_capture.screens.soul import parse_soul_panel

ROOT = Path(__file__).resolve().parents[1]
SCREENS = ROOT / "out" / "screens"


def box(text: str, x: float, y: float, w: float = 80, h: float = 30, score: float = 0.95) -> dict:
    return {"x": x, "y": y, "w": w, "h": h, "text": text, "score": score}


def test_character_detail_boxes(dicts: DictionarySet):
    boxes = [
        box("忒拉拉", 1250, 227, 114, 53),
        box("猛攻", 1269, 281, 71, 21),
        box("12", 1230, 326, 24, 14),
        box("EXP", 1244, 326, 24, 14),
        box("临阶度", 1151, 369, 71, 25),
        box("定弦", 1382, 375, 37, 20),
        box("生命", 1168, 433, 37, 21),
        box("454", 1443, 432, 32, 20),
        box("Lv.1", 1296, 703, 28, 12),
        box("Lv.1", 1367, 703, 28, 12),
        box("Max", 1438, 703, 28, 12),
        box("UID:14598113254", 106, 908, 131, 22),
    ]
    result = parse_character_detail(boxes, dicts)
    assert result.name == "忒拉拉"
    assert result.bid == "108001"
    assert result.level == 12
    assert result.skill_levels == {"1": 1, "2": 1, "3": 10}
    assert result.stats == {"hp": 454}


def test_character_detail_rejects_numeric_title(dicts: DictionarySet):
    boxes = [
        box("01", 1208, 324, 24, 18),
        box("EXP", 1247, 328, 19, 10),
        box("临阶度", 1150, 370, 72, 26),
        box("米蒂", 1302, 300, 60, 30),
        box("UID:14598113254", 106, 908, 131, 22),
    ]
    result = parse_character_detail(boxes, dicts)
    assert result.name == "米蒂"
    assert result.bid == "108003"


def test_soul_and_chibo_boxes(dicts: DictionarySet):
    soul = parse_soul_panel(
        [
            box("Lv. 1/30", 1140, 240, 70, 20),
            box("暗中观察", 1280, 380, 100, 30),
            box("生命", 1180, 420, 40, 20),
            box("库存37/5000", 1200, 880, 120, 20),
            box("UID:14598113254", 106, 908, 131, 22),
        ],
        dicts,
    )
    assert soul.name == "暗中观察"
    assert soul.soul_id == "soul-107002-132"
    assert soul.level == 1

    chibo = parse_chibo_panel(
        [
            box("苗鸡", 1090, 155, 50, 25),
            box("7/30", 1170, 155, 40, 20),
            box("奇波小屋", 80, 55, 100, 30),
            box("战斗信息", 1120, 546, 80, 20),
            box("UID:14598113254", 106, 908, 131, 22),
        ],
        dicts,
    )
    assert chibo.name == "苗鸡"
    assert chibo.config_id == "500023"
    assert chibo.level == 7


def test_real_character_screenshot(dicts: DictionarySet):
    path = SCREENS / "m0_char_2_detail.png"
    if not path.is_file():
        return
    result = parse_character_detail(ocr_image(path, screen="character"), dicts)
    assert result.name == "忒拉拉"
    assert result.level == 12
    assert result.skill_levels == {"1": 1, "2": 1, "3": 1, "4": 1, "5": 10}


def test_real_soul_and_chibo_screenshots(dicts: DictionarySet):
    soul_path = SCREENS / "m0_bag_souls.png"
    chibo_path = SCREENS / "m0_pet_summary.png"
    if soul_path.is_file():
        soul = parse_soul_panel(ocr_image(soul_path, screen="souls"), dicts)
        assert soul.name == "暗中观察"
        assert soul.level == 1
    if chibo_path.is_file():
        chibo = parse_chibo_panel(ocr_image(chibo_path, screen="chibos"), dicts)
        assert chibo.name == "苗鸡"
        assert chibo.config_id == "500023"


def test_partial_roster_is_not_exported():
    capture = Capture()
    capture.player.uid = "14598113254"
    capture.counts.characters = 3
    capture.characters = [Character(bid="108001", name="忒拉拉", level=12), Character(bid="108002", name="璐璐卡")]
    payload = to_payload(capture)
    assert "ownedCharacterBids" not in payload
    assert "buildsByCharacterBid" not in payload
    status = collection_status(capture)
    assert status["characters"]["complete"] is False


def test_complete_roster_gate_and_soul_builds():
    capture = Capture()
    capture.player.uid = "14598113254"
    capture.counts.characters = 2
    capture.characters = [
        Character(bid="108001", name="忒拉拉", level=12, skill_levels={"1": 1, "5": 10}),
        Character(bid="108002", name="璐璐卡", level=1, weapon=0, armor=0),
    ]
    capture.souls = [Soul(id="soul-107002-132", name="暗中观察", level=1)]
    capture.collections_complete["souls"] = True
    capture.chibos = [Chibo(config_id="500023", name="苗鸡", level=7)]
    capture.counts.chibos = 1
    payload = to_payload(capture)
    assert set(payload["ownedCharacterBids"]) == {"108001", "108002"}
    assert payload["buildsByCharacterBid"]["108001"]["skillLevels"] == {"1": 1, "5": 10}
    assert payload["ownedSoulIds"] == ["soul-107002-132"]
    assert payload["soulBuildsById"]["soul-107002-132"] == {"level": 1}
    assert payload["ownedChiboIds"] == ["500023"]
