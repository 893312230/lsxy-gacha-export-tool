"""游戏显示配置：把 Unity 的全屏/分辨率偏好改成固定窗口，便于按 1600×900 采集。

只写当前用户的 HKCU，不需要管理员；游戏运行中不写，避免退出时被游戏覆盖。
配置键按常见安装路径优先查找，找不到时再在 HKCU\\Software 下按 Azur/Promilia/Manjuu 名称扫描。
"""

from __future__ import annotations

import ctypes
import time
from dataclasses import dataclass
from typing import Iterable

try:  # 非 Windows 环境下仅用于导入测试/文档，不执行注册表操作。
    import winreg
except ImportError:  # pragma: no cover - Windows 是主运行环境
    winreg = None  # type: ignore[assignment]

WINDOWED_WIDTH = 1600
WINDOWED_HEIGHT = 900
WINDOWED_FULLSCREEN_MODE = 3  # Unity FullScreenMode.Windowed

WIDTH_PREFIX = "Screenmanager Resolution Width_"
HEIGHT_PREFIX = "Screenmanager Resolution Height_"
USE_NATIVE_PREFIX = "Screenmanager Resolution Use Native_"
FULLSCREEN_PREFIX = "Screenmanager Fullscreen mode_"
WINDOW_WIDTH_PREFIX = "Screenmanager Resolution Window Width_"
WINDOW_HEIGHT_PREFIX = "Screenmanager Resolution Window Height_"

KNOWN_KEYS = (
    r"Software\manjuu\AzurPromilia",
    r"Software\Manjuu\AzurPromilia",
    r"Software\AzurPromilia",
    r"Software\Manjuu_Game\AzurPromilia",
)
_KEY_TAGS = ("azur", "promilia", "manjuu")


@dataclass(frozen=True)
class DisplayConfig:
    key_path: str
    width: int | None
    height: int | None
    use_native: int | None
    fullscreen_mode: int | None
    window_width: int | None
    window_height: int | None


@dataclass(frozen=True)
class ApplyResult:
    applied: bool
    changed: bool
    game_running: bool
    key_path: str | None
    message: str
    window_resized: bool = False


def _value_name(names: Iterable[str], prefix: str) -> str | None:
    return next((name for name in names if name.startswith(prefix)), None)


def _value_names(key) -> list[str]:
    return [winreg.EnumValue(key, index)[0] for index in range(winreg.QueryInfoKey(key)[1])]


def _has_resolution_values(names: Iterable[str]) -> bool:
    names = list(names)
    return _value_name(names, WIDTH_PREFIX) is not None and _value_name(names, HEIGHT_PREFIX) is not None


def find_prefs_key() -> str | None:
    """返回 HKCU 下的游戏 Unity PlayerPrefs 子键路径。"""
    if winreg is None:
        return None
    for path in KNOWN_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ) as key:
                if _has_resolution_values(_value_names(key)):
                    return path
        except OSError:
            continue
    # 兜底：只扫描名称含 Azur/Promilia/Manjuu 的两层子键，避免遍历整个 Software。
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software", 0, winreg.KEY_READ) as software:
            for index in range(winreg.QueryInfoKey(software)[0]):
                vendor = winreg.EnumKey(software, index)
                if not any(tag in vendor.lower() for tag in _KEY_TAGS):
                    continue
                vendor_path = rf"Software\{vendor}"
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, vendor_path, 0, winreg.KEY_READ) as vendor_key:
                        if _has_resolution_values(_value_names(vendor_key)):
                            return vendor_path
                        for child_index in range(winreg.QueryInfoKey(vendor_key)[0]):
                            child = winreg.EnumKey(vendor_key, child_index)
                            path = rf"{vendor_path}\{child}"
                            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ) as child_key:
                                if _has_resolution_values(_value_names(child_key)):
                                    return path
                except OSError:
                    continue
    except OSError:
        pass
    return None


def read_display_config(key_path: str) -> DisplayConfig | None:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
            names = _value_names(key)
            values: dict[str, int] = {}
            for name in names:
                try:
                    value, _kind = winreg.QueryValueEx(key, name)
                except OSError:
                    continue
                if isinstance(value, int):
                    values[name] = value
    except OSError:
        return None

    def get(prefix: str) -> int | None:
        name = _value_name(values, prefix)
        return values[name] if name else None

    return DisplayConfig(
        key_path=key_path,
        width=get(WIDTH_PREFIX),
        height=get(HEIGHT_PREFIX),
        use_native=get(USE_NATIVE_PREFIX),
        fullscreen_mode=get(FULLSCREEN_PREFIX),
        window_width=get(WINDOW_WIDTH_PREFIX),
        window_height=get(WINDOW_HEIGHT_PREFIX),
    )


def plan_windowed_changes(values: dict[str, int], width: int = WINDOWED_WIDTH, height: int = WINDOWED_HEIGHT) -> dict[str, int]:
    """返回需要写入的值名；已符合目标时返回空字典。"""
    targets = {
        WIDTH_PREFIX: width,
        HEIGHT_PREFIX: height,
        USE_NATIVE_PREFIX: 0,
        FULLSCREEN_PREFIX: WINDOWED_FULLSCREEN_MODE,
        WINDOW_WIDTH_PREFIX: width,
        WINDOW_HEIGHT_PREFIX: height,
    }
    changes: dict[str, int] = {}
    for prefix, target in targets.items():
        name = _value_name(values, prefix)
        if name is not None and values[name] != target:
            changes[name] = target
    return changes


def game_running() -> bool:
    try:
        from .capture_win import find_game_render_window

        return find_game_render_window() is not None
    except Exception:
        return False


def _is_admin() -> bool:
    try:
        from .capture_win import is_admin

        return is_admin()
    except Exception:
        return True


def resize_game_window(
    width: int = WINDOWED_WIDTH,
    height: int = WINDOWED_HEIGHT,
    *,
    window=None,
) -> tuple[bool, bool]:
    """把当前窗口客户区调整为固定尺寸；返回 (成功, 是否实际改动)。

    只对窗口化游戏有效；全屏时 SetWindowPos 会被游戏立即改回，返回 (False, False)。
    """
    try:
        from .capture_win import enable_dpi_awareness, find_game_render_window

        enable_dpi_awareness()
        current = window or find_game_render_window()
        if current is None:
            return False, False
        if current.client_width == width and current.client_height == height:
            return True, False
        border_w = max(0, current.width - current.client_width)
        border_h = max(0, current.height - current.client_height)
        user32 = ctypes.windll.user32
        user32.SetWindowPos(
            int(current.hwnd),
            0,
            80,
            80,
            int(width + border_w),
            int(height + border_h),
            0x0004 | 0x0040,  # SWP_NOZORDER | SWP_SHOWWINDOW
        )
        time.sleep(0.45)
        updated = find_game_render_window()
        if updated is None:
            return False, False
        return (updated.client_width == width and updated.client_height == height), True
    except Exception:
        return False, False


def apply_windowed_capture(
    *,
    width: int = WINDOWED_WIDTH,
    height: int = WINDOWED_HEIGHT,
    running: bool | None = None,
) -> ApplyResult:
    """勾选窗口化采集时调用；只改配置，不启动/重启游戏。"""
    if running is None:
        running = game_running()
    if running:
        resized, changed = resize_game_window(width, height)
        if resized:
            message = (
                f"已把游戏窗口调整为 {width}×{height}。"
                if changed
                else f"游戏窗口已是 {width}×{height}。"
            )
            return ApplyResult(True, changed, True, None, message, changed)
        return ApplyResult(
            applied=False,
            changed=False,
            game_running=True,
            key_path=None,
            message=(
                "需要以管理员身份运行才能调整游戏窗口；请点「以管理员重启」后重试。"
                if not _is_admin()
                else "检测到游戏正在运行，但当前无法调整窗口；请先在游戏内切换为「窗口」模式。"
            ),
            window_resized=False,
        )
    key_path = find_prefs_key()
    if not key_path:
        return ApplyResult(
            applied=False,
            changed=False,
            game_running=False,
            key_path=None,
            message="未找到游戏分辨率配置；请先启动一次游戏，再回来勾选。",
        )
    current = read_display_config(key_path)
    if current is None:
        return ApplyResult(False, False, False, key_path, "读取游戏分辨率配置失败，请检查注册表权限。")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            values = {}
            for name in _value_names(key):
                try:
                    value, _kind = winreg.QueryValueEx(key, name)
                except OSError:
                    continue
                if isinstance(value, int):
                    values[name] = value
    except OSError as error:
        return ApplyResult(False, False, False, key_path, f"打开游戏配置失败：{error}")
    changes = plan_windowed_changes(values, width, height)
    if not changes:
        return ApplyResult(
            applied=True,
            changed=False,
            game_running=False,
            key_path=key_path,
            message=f"游戏已是 {width}×{height} 窗口模式，无需修改。",
        )
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            for name, value in changes.items():
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(value))
    except OSError as error:
        return ApplyResult(False, False, False, key_path, f"写入游戏配置失败：{error}")
    return ApplyResult(
        applied=True,
        changed=True,
        game_running=False,
        key_path=key_path,
        message=f"已写入 {width}×{height} 窗口配置；游戏启动后若仍不是该尺寸，刷新窗口会自动调整。",
    )
