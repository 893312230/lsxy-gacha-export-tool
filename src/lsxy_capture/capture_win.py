"""Windows 窗口枚举、客户区截图与输入注入（只读屏幕，不注入游戏进程）。

截图策略：
1. 优先 ``PrintWindow(PW_RENDERFULLCONTENT)`` —— 对 DWM/Unity 窗口更稳；
2. 结果全黑/失败时退化为屏幕 DC ``BitBlt``（窗口必须在前台可见）。

点击/滚轮/按键统一走 Win32 输入事件（``SendInput`` 优先，``mouse_event`` 兜底）。
官方启动器与游戏通常以管理员运行，普通权限进程会被 UIPI 静默拦截；工具需要
以管理员身份运行（``is_admin()`` / ``relaunch_as_admin()``）。

坐标约定：
- ``capture_window`` 返回整个窗口（含标题栏/边框），与 M0 语料 1616×939 对齐；
- ``click_client`` / ``scroll_client`` 使用**客户区相对坐标**（0~1），避免标题栏
  高度/DPI 缩放造成的系统性偏移；
- ``click_text`` 先用 OCR 找到文本锚点，再按客户区坐标点击，适合 tab/按钮。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
shell32 = ctypes.windll.shell32
kernel32 = ctypes.windll.kernel32

HANDLE = wintypes.HANDLE


def _setup_api() -> None:
    """显式声明参数类型，避免 64 位下 HWND/HDC 被截断成 32 位。"""
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
    user32.SetProcessDPIAware.restype = wintypes.BOOL
    user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.EnumChildWindows.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.LPARAM]
    user32.EnumChildWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetClientRect.restype = wintypes.BOOL
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.ClientToScreen.restype = wintypes.BOOL
    user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.ScreenToClient.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
    user32.GetAncestor.restype = wintypes.HWND
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.SetCursorPos.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    user32.mouse_event.restype = None
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    user32.MapVirtualKeyW.restype = wintypes.UINT
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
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
    gdi32.BitBlt.argtypes = [
        HANDLE,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        HANDLE,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.DWORD,
    ]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.GetDIBits.argtypes = [
        HANDLE,
        HANDLE,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int


_setup_api()

PW_CLIENTONLY = 0x00000001
PW_RENDERFULLCONTENT = 0x00000002
SRCCOPY = 0x00CC0020
BI_RGB = 0
DIB_RGB_COLORS = 0

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000
WHEEL_DELTA = 120

SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9
GA_ROOT = 2

GAME_TITLE_HINTS = ("蓝色星原", "Azure Promilia", "AzurPromilia", "星原")
# 工具自身窗口也含「星原」，必须排除，否则自动采集会盯住自己。
TOOL_TITLE_HINTS = ("导出小工具", "自动采集", "XingyuanGachaExport")
GAME_CLASS_HINTS = ("unitywndclass",)
# 外层的自动化宿主窗口；只有找不到 Unity 子窗口时才回退到它。
WRAPPER_TITLE_HINTS = ("自动测试",)


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.WORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    """x64 下必须是 40 字节；32 字节的旧结构会被 SendInput 静默丢弃。"""

    _anonymous_ = ("i",)
    _fields_ = [("type", wintypes.DWORD), ("i", _INPUT_UNION)]


INPUT_KEYBOARD = 1
INPUT_MOUSE = 0
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    pid: int
    rect: tuple[int, int, int, int]
    visible: bool
    client_rect: tuple[int, int, int, int] = (0, 0, 0, 0)

    @property
    def width(self) -> int:
        return max(0, self.rect[2] - self.rect[0])

    @property
    def height(self) -> int:
        return max(0, self.rect[3] - self.rect[1])

    @property
    def client_width(self) -> int:
        return max(0, self.client_rect[2] - self.client_rect[0])

    @property
    def client_height(self) -> int:
        return max(0, self.client_rect[3] - self.client_rect[1])

    @property
    def is_unity(self) -> bool:
        return self.class_name.lower() in GAME_CLASS_HINTS

    def to_dict(self) -> dict:
        return {
            "hwnd": self.hwnd,
            "title": self.title,
            "class": self.class_name,
            "pid": self.pid,
            "rect": list(self.rect),
            "size": [self.width, self.height],
            "client_rect": list(self.client_rect),
            "client_size": [self.client_width, self.client_height],
            "visible": self.visible,
            "unity": self.is_unity,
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


def is_admin() -> bool:
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(extra_args: list[str] | None = None) -> bool:
    """以管理员重新启动当前程序；返回是否成功发起。"""
    if is_admin():
        return False
    if getattr(sys, "frozen", False):
        exe = sys.executable
        args = list(extra_args or [])
    else:
        exe = sys.executable
        script = Path(sys.argv[0]).resolve()
        args = [str(script), *list(extra_args or [])]
    params = " ".join(f'"{item}"' if " " in item else item for item in args)
    try:
        result = shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
        return int(result) > 32
    except Exception:
        return False


def _client_rect(hwnd: int) -> tuple[tuple[int, int, int, int], tuple[int, int]]:
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return (0, 0, 0, 0), (0, 0)
    width, height = rect.right - rect.left, rect.bottom - rect.top
    point = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(point))
    return (point.x, point.y, point.x + width, point.y + height), (width, height)


def _window_info(hwnd: int) -> WindowInfo | None:
    length = user32.GetWindowTextLengthW(hwnd)
    title = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, title, length + 1)
    class_name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, class_name, 256)
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    client, _ = _client_rect(hwnd)
    return WindowInfo(
        hwnd=int(hwnd),
        title=title.value,
        class_name=class_name.value,
        pid=int(pid.value),
        rect=(rect.left, rect.top, rect.right, rect.bottom),
        visible=bool(user32.IsWindowVisible(hwnd)),
        client_rect=client,
    )


def list_windows(only_visible: bool = True, min_size: int = 320) -> list[WindowInfo]:
    enable_dpi_awareness()
    windows: list[WindowInfo] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if only_visible and not user32.IsWindowVisible(hwnd):
            return True
        info = _window_info(hwnd)
        if info is None or not info.title.strip():
            return True
        if info.width < min_size or info.height < min_size:
            return True
        windows.append(info)
        return True

    user32.EnumWindows(callback, 0)
    return windows


def list_child_windows(hwnd: int, min_size: int = 200) -> list[WindowInfo]:
    children: list[WindowInfo] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(child, _lparam):
        info = _window_info(child)
        if info is None:
            return True
        if info.width < min_size or info.height < min_size:
            return True
        children.append(info)
        return True

    user32.EnumChildWindows(hwnd, callback, 0)
    return children


def _is_tool_window(window: WindowInfo) -> bool:
    if window.pid == os.getpid():
        return True
    title = window.title
    return any(word in title for word in TOOL_TITLE_HINTS)


def _game_candidates(hint: str | None = None) -> list[WindowInfo]:
    windows = list_windows(only_visible=True)
    candidates = [window for window in windows if not _is_tool_window(window)]
    if hint:
        hinted = [window for window in candidates if hint.lower() in window.title.lower()]
        if hinted:
            return hinted
        # 明确指定了窗口片段却找不到时，不要回退到“任意窗口”，否则
        # /api/capture{"window":"__no_such__"} 会误抓到游戏窗口。
        return []
    return candidates


def find_game_render_window(title_hint: str | None = None) -> WindowInfo | None:
    """找游戏真正渲染的窗口。

    实机上常见外层「蓝色星原自动测试」宿主 + 内层 ``AzurPromilia`` Unity 子窗口；
    优先返回 Unity 子窗口/Unity 顶层窗口，避免把宿主标题栏算进点击坐标。
    """
    candidates = _game_candidates(title_hint)

    # 1) 顶层本身就是 Unity。
    for window in candidates:
        if window.is_unity and window.width >= 640 and window.height >= 480:
            return window

    # 2) 从游戏/宿主窗口里找 Unity 子窗口。
    for window in candidates:
        lowered = window.title.lower()
        looks_game = any(hint.lower() in lowered for hint in GAME_TITLE_HINTS) or window.is_unity
        if not looks_game:
            continue
        for child in list_child_windows(window.hwnd):
            if child.is_unity or "azurpromilia" in child.title.lower():
                if child.width >= 640 and child.height >= 480:
                    return child

    # 3) 只接受 Unity 渲染窗口；启动器/浏览器即使标题含「蓝色星原」也不能作为自动点击目标。
    for window in candidates:
        if window.is_unity and window.width >= 640 and window.height >= 480:
            return window
    return None


def find_game_window(title_hint: str | None = None) -> WindowInfo | None:
    """兼容旧入口：优先渲染窗口，其次按标题匹配。"""
    render = find_game_render_window(title_hint)
    if render is not None:
        return render

    hints = (title_hint,) if title_hint else GAME_TITLE_HINTS
    candidates = _game_candidates(title_hint)
    preferred = ("azurpromilia", "azure promilia")
    for hint in preferred:
        for window in candidates:
            if hint in window.title.lower():
                return window
    for window in candidates:
        if any(hint.lower() in window.title.lower() for hint in hints):
            return window
    return None


def _capture_printwindow(hwnd: int, width: int, height: int, *, client_only: bool = False) -> np.ndarray | None:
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
    flags = PW_CLIENTONLY | PW_RENDERFULLCONTENT if client_only else PW_RENDERFULLCONTENT
    ok = user32.PrintWindow(hwnd, hdc, flags)
    gdi32.GetDIBits(hdc, bitmap, 0, height, buffer, ctypes.cast(ctypes.byref(info), ctypes.c_void_p), DIB_RGB_COLORS)

    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(hdc)
    user32.ReleaseDC(0, hdc_screen)

    array = np.frombuffer(buffer, dtype=np.uint8).reshape((height, width, 4))
    if not ok or array[:, :, :3].mean() < 3:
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


def _resolve_window(window: WindowInfo | int) -> tuple[int, tuple[int, int, int, int], tuple[int, int, int, int]]:
    if isinstance(window, WindowInfo):
        return window.hwnd, window.rect, window.client_rect
    hwnd = int(window)
    info = _window_info(hwnd)
    if info is None:
        raise ValueError("窗口不存在")
    return hwnd, info.rect, info.client_rect


def capture_window(window: WindowInfo | int) -> np.ndarray:
    """返回整个窗口的 BGR ndarray（含标题栏/边框，与 M0 语料一致）。"""
    enable_dpi_awareness()
    hwnd, rect, _client = _resolve_window(window)
    width, height = rect[2] - rect[0], rect[3] - rect[1]
    if width <= 0 or height <= 0:
        raise ValueError("窗口尺寸无效")

    image = _capture_printwindow(hwnd, width, height)
    if image is None:
        image = _capture_screen_rect(rect)
    return image


def capture_client(window: WindowInfo | int, *, focus: bool = True) -> np.ndarray:
    """返回客户区 BGR 图（不含标题栏/边框）。"""
    enable_dpi_awareness()
    hwnd, _rect, client = _resolve_window(window)
    width, height = client[2] - client[0], client[3] - client[1]
    if width <= 0 or height <= 0:
        raise ValueError("客户区尺寸无效")

    image = _capture_printwindow(hwnd, width, height, client_only=True)
    if image is None:
        if focus:
            force_foreground(hwnd)
            time.sleep(0.12)
        image = _capture_screen_rect(client)
    return image


def save_png(image: np.ndarray, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(image[:, :, ::-1]).save(path)
    return path


def force_foreground(window: WindowInfo | int) -> bool:
    """尽量把窗口带到前台；处理最小化/隐藏与前台锁。"""
    hwnd = window.hwnd if isinstance(window, WindowInfo) else int(window)
    root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    if user32.IsIconic(root):
        user32.ShowWindow(root, SW_RESTORE)
    elif not user32.IsWindowVisible(root):
        user32.ShowWindow(root, SW_SHOW)
    try:
        user32.BringWindowToTop(root)
        user32.SetForegroundWindow(root)
    except Exception:
        pass
    if user32.GetForegroundWindow() == root:
        return True

    foreground = user32.GetForegroundWindow()
    current_tid = kernel32.GetCurrentThreadId()
    target_tid = user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
    attached = False
    try:
        if target_tid and target_tid != current_tid:
            attached = bool(user32.AttachThreadInput(current_tid, target_tid, True))
        user32.SetForegroundWindow(root)
        user32.BringWindowToTop(root)
    except Exception:
        pass
    finally:
        if attached:
            user32.AttachThreadInput(current_tid, target_tid, False)
    time.sleep(0.08)
    return user32.GetForegroundWindow() == root


def focus_window(window: WindowInfo | int) -> None:
    force_foreground(window)


def _screen_to_absolute(x: int, y: int) -> tuple[int, int]:
    vx = user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
    vy = user32.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
    vw = max(1, user32.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
    vh = max(1, user32.GetSystemMetrics(79))  # SM_CYVIRTUALSCREEN
    nx = int(round((x - vx) * 65535 / vw))
    ny = int(round((y - vy) * 65535 / vh))
    return max(0, min(65535, nx)), max(0, min(65535, ny))


def _send_mouse(screen_x: int, screen_y: int, *, button: str = "left") -> bool:
    """SendInput 绝对坐标点击；失败时回退 SetCursorPos + mouse_event。"""
    nx, ny = _screen_to_absolute(screen_x, screen_y)
    flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
    down = MOUSEEVENTF_LEFTDOWN if button == "left" else 0x0008
    up = MOUSEEVENTF_LEFTUP if button == "left" else 0x0010

    move = INPUT(type=INPUT_MOUSE)
    move.mi = MOUSEINPUT(nx, ny, 0, flags, 0, None)
    press = INPUT(type=INPUT_MOUSE)
    press.mi = MOUSEINPUT(nx, ny, 0, down, 0, None)
    release = INPUT(type=INPUT_MOUSE)
    release.mi = MOUSEINPUT(nx, ny, 0, up, 0, None)
    sent = user32.SendInput(3, (INPUT * 3)(move, press, release), ctypes.sizeof(INPUT))
    if sent == 3:
        return True

    user32.SetCursorPos(screen_x, screen_y)
    time.sleep(0.05)
    user32.mouse_event(down, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(up, 0, 0, 0, 0)
    return True


def click_at(window: WindowInfo | int, x: float, y: float) -> None:
    """在窗口图像坐标 (x, y) 上点击（物理像素，需 DPI 感知）。"""
    enable_dpi_awareness()
    hwnd, rect, _client = _resolve_window(window)
    force_foreground(hwnd)
    _send_mouse(int(rect[0] + x), int(rect[1] + y))


def click_client(window: WindowInfo | int, x_ratio: float, y_ratio: float) -> bool:
    """按客户区相对坐标点击；越界返回 False。"""
    enable_dpi_awareness()
    hwnd, _rect, client = _resolve_window(window)
    width, height = client[2] - client[0], client[3] - client[1]
    if width <= 0 or height <= 0:
        return False
    if not (0.0 <= x_ratio <= 1.0 and 0.0 <= y_ratio <= 1.0):
        return False
    x = int(client[0] + x_ratio * width)
    y = int(client[1] + y_ratio * height)
    force_foreground(hwnd)
    _send_mouse(x, y)
    return True


def click_text(
    window: WindowInfo | int,
    text: str,
    *,
    exact: bool = False,
    min_score: float = 0.0,
    timeout: float = 0.0,
    poll: float = 0.4,
) -> bool:
    """用 OCR 找到文本锚点并点击；找不到返回 False。"""
    from .ocr import ocr_image

    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        image = capture_window(window)
        boxes = ocr_image(image)
        candidates = []
        for box in boxes:
            content = str(box.get("text") or "").strip()
            if not content or (box.get("score") or 0.0) < min_score:
                continue
            matched = content == text if exact else text in content
            if matched:
                candidates.append(box)
        if candidates:
            box = max(candidates, key=lambda item: (item.get("score") or 0.0))
            center_x = box["x"] + box["w"] / 2
            center_y = box["y"] + box["h"] / 2
            hwnd, rect, client = _resolve_window(window)
            offset_x = client[0] - rect[0]
            offset_y = client[1] - rect[1]
            width, height = client[2] - client[0], client[3] - client[1]
            if width <= 0 or height <= 0:
                return False
            return click_client(window, (center_x - offset_x) / width, (center_y - offset_y) / height)
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll)


def scroll_client(window: WindowInfo | int, x_ratio: float, y_ratio: float, notches: int = 3, *, up: bool = False) -> bool:
    """在客户区相对坐标处滚轮；notches 为格数（正数）。"""
    enable_dpi_awareness()
    hwnd, _rect, client = _resolve_window(window)
    width, height = client[2] - client[0], client[3] - client[1]
    if width <= 0 or height <= 0:
        return False
    x = int(client[0] + x_ratio * width)
    y = int(client[1] + y_ratio * height)
    force_foreground(hwnd)
    user32.SetCursorPos(x, y)
    delta = WHEEL_DELTA * max(1, int(notches)) * (1 if up else -1)
    user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, delta & 0xFFFFFFFF, 0)
    return True


def press_key(window: WindowInfo | int, vk: int, hold_ms: int = 50) -> bool:
    """发送一次按键（完整 40 字节 INPUT）。"""
    hwnd = window.hwnd if isinstance(window, WindowInfo) else int(window)
    force_foreground(hwnd)
    scan = user32.MapVirtualKeyW(int(vk), 0)
    down = INPUT(type=INPUT_KEYBOARD)
    down.ki = KEYBDINPUT(0, scan, KEYEVENTF_SCANCODE, 0, None)
    up = INPUT(type=INPUT_KEYBOARD)
    up.ki = KEYBDINPUT(0, scan, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP, 0, None)
    sent = user32.SendInput(2, (INPUT * 2)(down, up), ctypes.sizeof(INPUT))
    if sent == 2:
        time.sleep(max(0.02, hold_ms / 1000.0))
        return True
    return False


def press_keys(window: WindowInfo | int, vks: Iterable[int], interval: float = 0.25) -> None:
    for vk in vks:
        press_key(window, vk)
        time.sleep(interval)


def window_tree() -> list[dict]:
    """调试用：顶层窗口 + 子窗口。"""
    tree = []
    for window in list_windows(only_visible=False, min_size=120):
        if _is_tool_window(window):
            continue
        entry = window.to_dict()
        entry["children"] = [child.to_dict() for child in list_child_windows(window.hwnd, min_size=120)]
        tree.append(entry)
    return tree


__all__ = [
    "INPUT",
    "GAME_CLASS_HINTS",
    "GAME_TITLE_HINTS",
    "TOOL_TITLE_HINTS",
    "WindowInfo",
    "capture_client",
    "capture_window",
    "click_at",
    "click_client",
    "click_text",
    "enable_dpi_awareness",
    "find_game_render_window",
    "find_game_window",
    "focus_window",
    "force_foreground",
    "is_admin",
    "list_child_windows",
    "list_windows",
    "press_key",
    "press_keys",
    "relaunch_as_admin",
    "save_png",
    "scroll_client",
    "window_tree",
]
