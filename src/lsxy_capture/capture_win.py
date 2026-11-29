"""Windows 窗口枚举与截图（只读屏幕，不注入、不读进程内存）。

截图策略：
1. 优先 ``PrintWindow(PW_RENDERFULLCONTENT)`` —— 对 DWM/Unity 窗口更稳；
2. 结果全黑/失败时退化为屏幕 DC ``BitBlt``（窗口必须在前台可见）。

需要 DPI 感知，否则高缩放下窗口矩形与像素尺寸不一致。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

HANDLE = wintypes.HANDLE


def _setup_api() -> None:
    """显式声明参数类型，避免 64 位下 HWND/HDC 被截断成 32 位。"""
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
    user32.SetProcessDPIAware.restype = wintypes.BOOL
    user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.PrintWindow.argtypes = [wintypes.HWND, HANDLE, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = HANDLE
    user32.ReleaseDC.argtypes = [wintypes.HWND, HANDLE]
    user32.ReleaseDC.restype = ctypes.c_int
    gdi32.CreateCompatibleDC.argtypes = [HANDLE]
    gdi32.CreateCompatibleDC.restype = HANDLE
    gdi32.CreateCompatibleBitmap.argtypes = [HANDLE, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = HANDLE
    gdi32.SelectObject.argtypes = [HANDLE, HANDLE]
    gdi32.SelectObject.restype = HANDLE
    gdi32.DeleteObject.argtypes = [HANDLE]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.DeleteDC.argtypes = [HANDLE]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.BitBlt.argtypes = [HANDLE, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, HANDLE, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.GetDIBits.argtypes = [HANDLE, HANDLE, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
    gdi32.GetDIBits.restype = ctypes.c_int


_setup_api()

PW_RENDERFULLCONTENT = 0x00000002
SRCCOPY = 0x00CC0020
BI_RGB = 0
DIB_RGB_COLORS = 0

GAME_TITLE_HINTS = ("蓝色星原", "Azure Promilia", "AzurPromilia", "星原")
# 工具自身窗口也含「星原」，必须排除，否则自动采集会盯住自己。
TOOL_TITLE_HINTS = ("导出小工具", "自动采集")


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    pid: int
    rect: tuple[int, int, int, int]
    visible: bool

    @property
    def width(self) -> int:
        return max(0, self.rect[2] - self.rect[0])

    @property
    def height(self) -> int:
        return max(0, self.rect[3] - self.rect[1])

    def to_dict(self) -> dict:
        return {
            "hwnd": self.hwnd,
            "title": self.title,
            "class": self.class_name,
            "pid": self.pid,
            "rect": list(self.rect),
            "size": [self.width, self.height],
            "visible": self.visible,
        }


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def enable_dpi_awareness() -> None:
    try:
        # PER_MONITOR_AWARE_V2
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def list_windows(only_visible: bool = True, min_size: int = 320) -> list[WindowInfo]:
    enable_dpi_awareness()
    windows: list[WindowInfo] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if only_visible and not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        if not title.value.strip():
            return True
        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_name, 256)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        if width < min_size or height < min_size:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        windows.append(
            WindowInfo(
                hwnd=hwnd,
                title=title.value,
                class_name=class_name.value,
                pid=pid.value,
                rect=(rect.left, rect.top, rect.right, rect.bottom),
                visible=bool(user32.IsWindowVisible(hwnd)),
            )
        )
        return True

    user32.EnumWindows(callback, 0)
    return windows


def find_game_window(title_hint: str | None = None) -> WindowInfo | None:
    hints = (title_hint,) if title_hint else GAME_TITLE_HINTS
    own_pid = os.getpid()
    windows = list_windows()
    candidates = [
        window
        for window in windows
        if window.pid != own_pid and not any(word in window.title for word in TOOL_TITLE_HINTS)
    ]
    # 游戏本体标题优先于启动器（启动器标题也含「蓝色星原」）。
    preferred = ("azurpromilia", "azure promilia")
    for hint in preferred:
        for window in candidates:
            if hint in window.title.lower():
                return window
    for window in candidates:
        if any(hint.lower() in window.title.lower() for hint in hints):
            return window
    return None


def _capture_printwindow(hwnd: int, width: int, height: int) -> np.ndarray | None:
    hdc_screen = user32.GetDC(0)
    hdc = gdi32.CreateCompatibleDC(hdc_screen)
    bitmap = gdi32.CreateCompatibleBitmap(hdc_screen, width, height)
    gdi32.SelectObject(hdc, bitmap)

    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height  # top-down
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = BI_RGB

    buffer = (ctypes.c_ubyte * (width * height * 4))()
    ok = user32.PrintWindow(hwnd, hdc, PW_RENDERFULLCONTENT)
    if not ok:
        gdi32.GetDIBits(hdc, bitmap, 0, height, buffer, ctypes.cast(ctypes.byref(info), ctypes.c_void_p), DIB_RGB_COLORS)
    else:
        gdi32.GetDIBits(hdc, bitmap, 0, height, buffer, ctypes.cast(ctypes.byref(info), ctypes.c_void_p), DIB_RGB_COLORS)

    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(hdc)
    user32.ReleaseDC(0, hdc_screen)

    array = np.frombuffer(buffer, dtype=np.uint8).reshape((height, width, 4))
    if array[:, :, :3].mean() < 3:
        return None
    return np.ascontiguousarray(array[:, :, :3])


def _capture_screen_rect(rect: tuple[int, int, int, int]) -> np.ndarray:
    left, top, right, bottom = rect
    width, height = right - left, bottom - top
    hdc_screen = user32.GetDC(0)
    hdc = gdi32.CreateCompatibleDC(hdc_screen)
    bitmap = gdi32.CreateCompatibleBitmap(hdc_screen, width, height)
    gdi32.SelectObject(hdc, bitmap)
    gdi32.BitBlt(hdc, 0, 0, width, height, hdc_screen, left, top, SRCCOPY)

    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = BI_RGB

    buffer = (ctypes.c_ubyte * (width * height * 4))()
    gdi32.GetDIBits(hdc, bitmap, 0, height, buffer, ctypes.cast(ctypes.byref(info), ctypes.c_void_p), DIB_RGB_COLORS)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(hdc)
    user32.ReleaseDC(0, hdc_screen)

    array = np.frombuffer(buffer, dtype=np.uint8).reshape((height, width, 4))
    return np.ascontiguousarray(array[:, :, :3])


def capture_window(window: WindowInfo | int) -> np.ndarray:
    """返回 BGR ndarray（与 OpenCV 一致）。"""
    enable_dpi_awareness()
    if isinstance(window, WindowInfo):
        hwnd, rect = window.hwnd, window.rect
        width, height = window.width, window.height
    else:
        hwnd = int(window)
        rect_obj = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect_obj))
        rect = (rect_obj.left, rect_obj.top, rect_obj.right, rect_obj.bottom)
        width, height = rect[2] - rect[0], rect[3] - rect[1]
    if width <= 0 or height <= 0:
        raise ValueError("窗口尺寸无效")

    image = _capture_printwindow(hwnd, width, height)
    if image is None:
        image = _capture_screen_rect(rect)
    return image


def save_png(image: np.ndarray, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(image[:, :, ::-1]).save(path)
    return path


def focus_window(window: WindowInfo | int) -> None:
    hwnd = window.hwnd if isinstance(window, WindowInfo) else int(window)
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    try:
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def click_at(window: WindowInfo | int, x: float, y: float) -> None:
    """在窗口图像坐标 (x, y) 上点击（物理像素，需 DPI 感知）。"""
    enable_dpi_awareness()
    if isinstance(window, WindowInfo):
        hwnd, left, top = window.hwnd, window.rect[0], window.rect[1]
    else:
        hwnd = int(window)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        left, top = rect.left, rect.top
    focus_window(hwnd)
    user32.SetCursorPos(int(left + x), int(top + y))
    time.sleep(0.08)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTDOWN
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTUP
