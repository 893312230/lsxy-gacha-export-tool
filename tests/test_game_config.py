from __future__ import annotations

from lsxy_capture import game_config
from lsxy_capture.game_config import (
    FULLSCREEN_PREFIX,
    HEIGHT_PREFIX,
    USE_NATIVE_PREFIX,
    WIDTH_PREFIX,
    WINDOW_HEIGHT_PREFIX,
    WINDOW_WIDTH_PREFIX,
    apply_windowed_capture,
    plan_windowed_changes,
)
from lsxy_capture.ui.settings import Settings


def prefs(width=2560, height=1440, mode=1, native=1, window=(1600, 900)):
    return {
        f"{WIDTH_PREFIX}hash": width,
        f"{HEIGHT_PREFIX}hash": height,
        f"{USE_NATIVE_PREFIX}hash": native,
        f"{FULLSCREEN_PREFIX}hash": mode,
        f"{WINDOW_WIDTH_PREFIX}hash": window[0],
        f"{WINDOW_HEIGHT_PREFIX}hash": window[1],
    }


def test_windowed_capture_is_enabled_by_default():
    assert Settings().windowed_capture is True


def test_plan_windowed_changes_fixes_fullscreen_and_resolution():
    values = prefs(window=(1920, 1080))
    changes = plan_windowed_changes(values)
    assert sorted(changes.values()) == [0, 3, 900, 900, 1600, 1600]
    assert changes[f"{WIDTH_PREFIX}hash"] == 1600
    assert changes[f"{HEIGHT_PREFIX}hash"] == 900
    assert changes[f"{FULLSCREEN_PREFIX}hash"] == 3
    assert changes[f"{USE_NATIVE_PREFIX}hash"] == 0


def test_plan_windowed_changes_is_empty_when_already_windowed():
    assert plan_windowed_changes(prefs(width=1600, height=900, mode=3, native=0)) == {}


def test_running_game_is_not_modified(monkeypatch):
    monkeypatch.setattr(game_config, "resize_game_window", lambda *args, **kwargs: (False, False))
    result = apply_windowed_capture(running=True)
    assert result.applied is False
    assert result.changed is False
    assert result.game_running is True
    assert "调整" in result.message


def test_running_window_can_be_resized(monkeypatch):
    monkeypatch.setattr(game_config, "resize_game_window", lambda *args, **kwargs: (True, True))
    result = apply_windowed_capture(running=True)
    assert result.applied is True
    assert result.changed is True
    assert result.window_resized is True
    assert "1600×900" in result.message
