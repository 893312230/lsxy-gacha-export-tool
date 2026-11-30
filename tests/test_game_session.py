from __future__ import annotations

from lsxy_capture.capture_win import WindowInfo
from lsxy_capture.game_session import (
    IN_GAME,
    LOADING,
    LOGIN,
    MENU,
    POPUP,
    SUBPAGE,
    WARNING,
    detect_phase,
    enter_game,
    is_locked,
)


def box(text: str, x: float = 100, y: float = 100, w: float = 80, h: float = 30) -> dict:
    return {"x": x, "y": y, "w": w, "h": h, "text": text, "score": 0.95}


def test_detects_login_warning_popup():
    assert detect_phase([box("开始旅程")]) == LOGIN
    assert detect_phase([box("警告：游戏前详阅读")]) == WARNING
    assert detect_phase([box("来自星海"), box("今日份的礼赠")]) == POPUP


def test_detects_menu_with_decorated_backpack_text():
    assert detect_phase([box("·背包·"), box("商城")]) == MENU


def test_detects_in_game_and_subpages():
    assert detect_phase([box("UID:14598113254"), box("Tab"), box("Esc")]) == IN_GAME
    assert detect_phase([box("临阶度"), box("BATTLE SKILL")]) == SUBPAGE
    assert detect_phase([box("奇波小屋")]) == SUBPAGE
    assert detect_phase([box("冒险地图")]) == SUBPAGE


def test_detects_locked_and_loading():
    assert is_locked([box("角色功能尚未解锁")])
    assert is_locked([box("达到 10 级解锁")])
    assert not is_locked([box("角色详情")])
    assert detect_phase([box("正在加载…")]) == LOADING


def test_enter_game_closes_home_dialog_before_returning(monkeypatch):
    """主界面确认弹窗同时带 HUD 文本时，仍要先取消弹窗。"""
    window = WindowInfo(1, "蓝色星原", "UnityWndClass", 42, (0, 0, 1000, 1000), True, (0, 0, 1000, 1000))
    frames = [
        [box("是否要进入家园"), box("取消", 400, 500, 200, 100), box("UID:123"), box("Tab"), box("Esc")],
        [box("UID:123"), box("Tab"), box("Esc")],
    ]
    clicks: list[tuple[float, float]] = []
    monkeypatch.setattr("lsxy_capture.game_session.capture_window", lambda _w: object())
    monkeypatch.setattr("lsxy_capture.game_session.ocr_image", lambda _img: frames.pop(0))
    monkeypatch.setattr(
        "lsxy_capture.game_session.click_client",
        lambda _w, x, y: clicks.append((x, y)) or True,
    )

    assert enter_game(window, timeout=3) is True
    assert len(clicks) == 1
    assert 0.45 <= clicks[0][0] <= 0.55
    assert 0.50 <= clicks[0][1] <= 0.60
