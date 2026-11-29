from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from lsxy_capture.auto import (
    CHANGE_THRESHOLD,
    CHIBO_GRID,
    CHARACTER_AVATARS,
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
    assert len(CHIBO_GRID) == 30
    assert len({(round(x, 4), round(y, 4)) for x, y in SOUL_GRID}) == 45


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


def test_character_sequence_emits_details_and_equipment(tmp_path, monkeypatch):
    from unittest.mock import patch

    import numpy as np

    from lsxy_capture.service import ImageResult
    from lsxy_capture.ui.auto_dialog import AutoSequenceTask

    class FakeWindow:
        width = 1616
        height = 939

    names = ["星临者", "忒拉拉", "璐璐卡"]
    state = {"detail": 0}

    def fake_parse(path, character_name=None):
        if character_name is not None:
            return ImageResult(
                path=str(path),
                screen="equipment",
                confidence=1.0,
                result={"characters": [{"bid": "", "name": character_name, "weapon": 0, "armor": 0}]},
            )
        index = min(state["detail"], len(names) - 1)
        state["detail"] += 1
        return ImageResult(
            path=str(path),
            screen="character",
            confidence=1.0,
            result={
                "characters": [
                    {
                        "bid": "199001" if index == 0 else f"10800{index}",
                        "name": names[index],
                        "level": 12,
                        "skillLevels": {"1": 1},
                    }
                ]
            },
        )

    task = AutoSequenceTask(FakeWindow(), tmp_path, "characters")
    captured = []
    task.signals.captured.connect(lambda *args: captured.append(args))
    with patch("lsxy_capture.ui.auto_dialog.capture_window", return_value=np.zeros((10, 10, 3), dtype=np.uint8)), \
         patch("lsxy_capture.ui.auto_dialog.save_png", return_value=tmp_path / "x.png"), \
         patch("lsxy_capture.ui.auto_dialog.auto_parse_image", side_effect=fake_parse), \
         patch("lsxy_capture.ui.auto_dialog.click_at", return_value=None):
        task._characters()
    screens = [item[1] for item in captured]
    assert screens
    assert screens[0] == "character"
    assert "equipment" in screens
    equipment = next(item for item in captured if item[1] == "equipment")
    assert equipment[2]["characters"][0]["bid"]
