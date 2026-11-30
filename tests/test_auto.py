from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from lsxy_capture.auto import (
    CHANGE_THRESHOLD,
    CHIBO_GRID,
    CHARACTER_AVATARS,
    DEFAULT_LAYOUT,
    SOUL_GRID,
    frame_signature,
    scaled_points,
    signature_diff,
)

ROOT = Path(__file__).resolve().parents[1]


def _image(color: tuple[int, int, int], size: tuple[int, int] = (320, 180)) -> np.ndarray:
    return np.asarray(Image.new("RGB", size, color))[:, :, ::-1].copy()


def test_frame_signature_identical():
    image = _image((10, 20, 30))
    assert signature_diff(frame_signature(image), frame_signature(image)) == 0


def test_frame_signature_detects_change():
    left = _image((10, 20, 30))
    right = _image((200, 210, 220))
    assert signature_diff(frame_signature(left), frame_signature(right)) > CHANGE_THRESHOLD


def test_scaled_points_keeps_inside_points():
    points = scaled_points(CHARACTER_AVATARS, 1616, 939)
    assert len(points) == len(CHARACTER_AVATARS)
    assert all(0 < x < 1616 and 0 < y < 939 for x, y in points)
    # 窗口缩小后按比例缩放
    small = scaled_points(CHARACTER_AVATARS, 808, 470)
    assert abs(small[0][0] - points[0][0] / 2) < 2
    assert abs(small[0][1] - points[0][1] / 2) < 2


def test_grid_sizes():
    assert len(SOUL_GRID) == 45
    assert len(CHIBO_GRID) == 24
    assert len({(round(x, 4), round(y, 4)) for x, y in SOUL_GRID}) == 45


def test_character_avatars_cover_eight_visible_slots():
    assert len(CHARACTER_AVATARS) == 8
    assert all(0 < y < 1 for _x, y in CHARACTER_AVATARS)
    # 奇波第 5 行会落到最底部排序菜单，安全区必须挡住。
    assert DEFAULT_LAYOUT.in_safe_zone("chibos", (0.5, 0.5))
    assert not DEFAULT_LAYOUT.in_safe_zone("chibos", (0.5, 0.9))


def test_runner_safe_click_skips_danger_zone(tmp_path):
    from lsxy_capture.auto_runner import SequenceRunner
    from lsxy_capture.capture_win import WindowInfo

    window = WindowInfo(1, "AzurPromilia", "UnityWndClass", 1, (0, 0, 1600, 900), True, (0, 0, 1600, 900))
    runner = SequenceRunner(window, tmp_path)
    assert runner._safe_click("chibos", (0.5, 0.9)) is False
    assert any("越界" in item for item in runner.warnings)


def test_run_all_orchestrates_sections_and_counts(tmp_path, monkeypatch):
    from lsxy_capture.auto_runner import RunItem, SequenceRunner
    from lsxy_capture.capture_win import WindowInfo

    window = WindowInfo(1, "AzurPromilia", "UnityWndClass", 1, (0, 0, 1600, 900), True, (0, 0, 1600, 900))
    runner = SequenceRunner(window, tmp_path)
    calls: list[str] = []
    captured: list[tuple[str, dict]] = []
    monkeypatch.setattr(runner, "_ensure_in_game", lambda: True)
    monkeypatch.setattr(runner, "_ensure_main", lambda *args, **kwargs: True)
    monkeypatch.setattr(runner, "_capture_profile", lambda: calls.append("profile"))
    monkeypatch.setattr(runner, "_open_characters", lambda: calls.append("characters"))
    monkeypatch.setattr(runner, "_open_souls", lambda: calls.append("souls"))
    monkeypatch.setattr(runner, "_open_chibos", lambda: calls.append("chibos"))
    monkeypatch.setattr(runner, "_open_gacha", lambda: calls.append("gacha"))
    monkeypatch.setattr(runner, "_capture_map", lambda: calls.append("map"))
    monkeypatch.setattr(runner, "_finish", lambda mode, **extra: {"mode": mode, "count": len(runner.items), **extra})
    monkeypatch.setattr(runner, "on_capture", lambda path, screen, result, boxes, warnings: captured.append((screen, result)))
    runner.items.extend(
        [
            RunItem("character", "108001", "忒拉拉", "", level=12),
            RunItem("character", "108001", "忒拉拉", "", level=12),
            RunItem("chibo", "500023", "苗鸡", "", level=7),
            RunItem("soul", "soul-1", "暗中观察", "", level=1),
        ]
    )
    result = runner.run_all()
    assert calls == ["profile", "characters", "souls", "chibos", "gacha", "map"]
    assert result["mode"] == "all"
    assert ("counts", {"counts": {"characters": 1, "chibos": 1}}) in captured


def test_run_all_continues_after_section_failure(tmp_path, monkeypatch):
    from lsxy_capture.auto_runner import SequenceRunner
    from lsxy_capture.capture_win import WindowInfo

    window = WindowInfo(1, "AzurPromilia", "UnityWndClass", 1, (0, 0, 1600, 900), True, (0, 0, 1600, 900))
    runner = SequenceRunner(window, tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(runner, "_ensure_in_game", lambda: True)
    monkeypatch.setattr(runner, "_ensure_main", lambda *args, **kwargs: True)
    monkeypatch.setattr(runner, "_capture_profile", lambda: calls.append("profile"))
    monkeypatch.setattr(runner, "_open_characters", lambda: (_ for _ in ()).throw(RuntimeError("角色页失败")))
    monkeypatch.setattr(runner, "_open_souls", lambda: calls.append("souls"))
    monkeypatch.setattr(runner, "_open_chibos", lambda: calls.append("chibos"))
    monkeypatch.setattr(runner, "_open_gacha", lambda: calls.append("gacha"))
    monkeypatch.setattr(runner, "_capture_map", lambda: calls.append("map"))
    monkeypatch.setattr(runner, "_finish", lambda mode, **extra: {"mode": mode, **extra})
    result = runner.run_all()
    assert result["mode"] == "all"
    assert calls == ["profile", "souls", "chibos", "gacha", "map"]
    assert any("角色页失败" in item for item in runner.warnings)


def test_run_all_respects_selected_sections_and_locked(tmp_path, monkeypatch):
    from lsxy_capture.auto_runner import SequenceRunner
    from lsxy_capture.capture_win import WindowInfo
    from lsxy_capture.game_session import FeatureLocked

    window = WindowInfo(1, "AzurPromilia", "UnityWndClass", 1, (0, 0, 1600, 900), True, (0, 0, 1600, 900))
    runner = SequenceRunner(window, tmp_path)
    calls: list[str] = []
    statuses: list[tuple[str, str]] = []
    monkeypatch.setattr(runner, "_ensure_in_game", lambda: True)
    monkeypatch.setattr(runner, "_ensure_main", lambda *args, **kwargs: True)
    monkeypatch.setattr(runner, "_capture_profile", lambda: calls.append("profile"))
    monkeypatch.setattr(runner, "_open_characters", lambda: (_ for _ in ()).throw(FeatureLocked("characters")))
    monkeypatch.setattr(runner, "_open_souls", lambda: calls.append("souls"))
    monkeypatch.setattr(runner, "_finish", lambda mode, **extra: {"mode": mode, **extra})
    runner.on_section_status = lambda section, status: statuses.append((section, status))
    result = runner.run_all(sections=["profile", "characters", "souls"])
    assert calls == ["profile", "souls"]
    assert result["lockedSections"] == ["characters"]
    assert ("characters", "locked") in statuses
    assert ("souls", "ok") in statuses


def test_run_section_only_runs_one_domain(tmp_path, monkeypatch):
    from lsxy_capture.auto_runner import SequenceRunner
    from lsxy_capture.capture_win import WindowInfo

    window = WindowInfo(1, "AzurPromilia", "UnityWndClass", 1, (0, 0, 1600, 900), True, (0, 0, 1600, 900))
    runner = SequenceRunner(window, tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(runner, "_ensure_in_game", lambda: True)
    monkeypatch.setattr(runner, "_ensure_main", lambda *args, **kwargs: True)
    monkeypatch.setattr(runner, "_open_souls", lambda: calls.append("souls"))
    monkeypatch.setattr(runner, "_finish", lambda mode, **extra: {"mode": mode, **extra})
    result = runner.run_section("souls")
    assert calls == ["souls"]
    assert result["mode"] == "section-souls"


def test_profile_and_exploration_count_as_captured_items(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from lsxy_capture.auto_runner import SequenceRunner
    from lsxy_capture.capture_win import WindowInfo

    window = WindowInfo(1, "AzurPromilia", "UnityWndClass", 1, (0, 0, 1600, 900), True, (0, 0, 1600, 900))
    runner = SequenceRunner(window, tmp_path)
    monkeypatch.setattr(runner, "_ensure_menu", lambda *args, **kwargs: True)
    monkeypatch.setattr(runner, "_ensure_in_game", lambda: True)
    monkeypatch.setattr(runner, "_ensure_main", lambda *args, **kwargs: True)
    monkeypatch.setattr(runner, "_nav_texts", lambda tag: (set(), tmp_path / "shot.png"))
    monkeypatch.setattr(runner, "_wait_text", lambda *args, **kwargs: (True, tmp_path / "map.png"))
    monkeypatch.setattr(runner, "_assert_unlocked", lambda section: None)
    monkeypatch.setattr("lsxy_capture.auto_runner.press_key", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        runner,
        "_parse",
        lambda path, screen, **kwargs: SimpleNamespace(
            result={"player": {"uid": "1"}} if screen == "profile" else {"exploration": {"percent": 1}},
            warnings=[],
            boxes=[],
        ),
    )
    captured: list[str] = []
    monkeypatch.setattr(runner, "on_capture", lambda path, screen, result, boxes, warnings: captured.append(screen))

    runner._capture_profile()
    runner._capture_map()

    assert captured == ["profile", "exploration"]
    assert runner.count == 2


def test_auto_parse_uses_crop_for_character_detail():
    path = ROOT / "out" / "screens" / "m0_char_2_detail.png"
    if not path.is_file():
        return
    from lsxy_capture.service import auto_parse_image

    result = auto_parse_image(path)
    assert result.screen == "character"
    characters = result.result.get("characters") or []
    assert characters
    assert characters[0]["name"] == "忒拉拉"
    assert characters[0]["level"] == 12
    assert characters[0]["skillLevels"] == {"1": 1, "2": 1, "3": 1, "4": 1, "5": 10}
    assert result.boxes


def test_auto_sequence_task_constructs(tmp_path):
    from lsxy_capture.capture_win import WindowInfo
    from lsxy_capture.ui.auto_dialog import AutoSequenceTask

    window = WindowInfo(1, "AzurPromilia", "UnityWndClass", 1, (0, 0, 1616, 939), True, (8, 31, 1608, 931))
    task = AutoSequenceTask(window, tmp_path, "characters")
    assert task.mode == "characters"
    task.cancel()
    assert task._stop.is_set()
