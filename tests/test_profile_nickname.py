from __future__ import annotations

from lsxy_capture.screens.detect import detect_screen
from lsxy_capture.screens.profile import parse_hud_nickname, parse_profile


def box(text: str, x: float, y: float, w: float = 80, h: float = 30) -> dict:
    return {"x": x, "y": y, "w": w, "h": h, "text": text, "score": 0.95}


def hud_boxes(nickname: str = "非酋的眼泪") -> list[dict]:
    """按 1616×939 主界面 HUD 的真实布局构造 OCR 框。"""
    return [
        box("AzurPromilia", 22, 8, 130, 22),
        box(nickname, 145, 68, 150, 32),
        box("Lv.3", 420, 72, 60, 26),
        box("任务", 1240, 60, 50, 26),
        box("编队", 1320, 60, 50, 26),
        box("活动", 1400, 60, 50, 26),
        box("游记", 1480, 60, 50, 26),
        box("观测", 1560, 60, 50, 26),
        box("奇波", 1240, 120, 50, 26),
        box("角色", 1320, 120, 50, 26),
        box("连结力22", 150, 170, 110, 26),
        box("帮助", 760, 860, 50, 26),
        box("背包", 820, 860, 50, 26),
        box("星源之庭", 880, 860, 90, 26),
        box("成就", 980, 860, 50, 26),
        box("UID:14598113254", 165, 905, 200, 22),
    ]


def test_hud_nickname_from_level_anchor():
    assert parse_hud_nickname(hud_boxes()) == "非酋的眼泪"


def test_hud_nickname_from_merged_box():
    boxes = [box("非酋的眼泪 • Lv.3", 145, 68, 260, 32), box("UID:14598113254", 165, 905)]
    assert parse_hud_nickname(boxes) == "非酋的眼泪"


def test_hud_nickname_ignores_menu_words():
    boxes = [
        box("AzurPromilia", 22, 8, 130, 22),
        box("任务", 200, 400, 50, 26),
        box("Lv.3", 420, 72, 60, 26),
        box("UID:14598113254", 165, 905),
    ]
    assert parse_hud_nickname(boxes) is None


def test_profile_uses_hud_nickname():
    profile = parse_profile(hud_boxes())
    assert profile.uid == "14598113254"
    assert profile.nickname == "非酋的眼泪"
    assert "player.nickname" not in profile.low_confidence


def test_detect_hud_as_profile():
    screen, confidence, _ = detect_screen(hud_boxes())
    assert screen == "profile"
    assert confidence > 0.5


def test_equipment_not_misdetected_as_profile():
    boxes = [
        box("一键装备", 1500, 880, 120, 30),
        box("生命", 1180, 470),
        box("454", 1600, 470),
        box("攻击", 1180, 520),
        box("115", 1600, 520),
        box("装备", 1000, 200, 60, 26),
        box("资料", 1200, 200, 60, 26),
    ]
    screen, _, _ = detect_screen(boxes)
    assert screen == "equipment"
