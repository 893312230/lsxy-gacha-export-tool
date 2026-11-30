"""游戏会话状态：初始化截图、识别登录/主界面/子页、自动进入游戏。

只做窗口截图、OCR 与普通鼠标/键盘事件；不读内存、不注入、不碰协议。
初始化不负责启动游戏进程；只接受已运行的 Unity 游戏窗口。
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .capture_win import (
    WindowInfo,
    capture_window,
    click_client,
    find_game_render_window,
    is_admin,
    press_key,
    save_png,
)
from .ocr import ocr_image

NO_WINDOW = "no_window"
LOGIN = "login"
LOADING = "loading"
IN_GAME = "in_game"
MENU = "menu"
SUBPAGE = "subpage"
WARNING = "warning"
POPUP = "popup"
UNKNOWN = "unknown"

PHASE_LABELS = {
    NO_WINDOW: "未找到游戏",
    LOGIN: "登录页",
    LOADING: "加载中",
    IN_GAME: "游戏内",
    MENU: "菜单",
    SUBPAGE: "子页面",
    WARNING: "启动提示",
    POPUP: "游戏内弹窗",
    UNKNOWN: "未知界面",
}

LOGIN_TEXTS = ("开始旅程", "点击开始", "开始游戏")
WARNING_TEXTS = ("游戏前详阅读", "警告：游戏前", "健康游戏忠告")
POPUP_TEXTS = ("来自星海", "今日份的礼赠", "的礼赠")
SUBPAGE_ANCHORS = (
    "临阶度",
    "BATTLE SKILL",
    "灵子分解",
    "奇波小屋",
    "观测详情",
    "概率说明",
    "历史记录",
    "冒险地图",
)
LOCKED_RE = re.compile(
    r"未解锁|尚未解锁|未开启|暂未开放|未开放|开启条件|解锁条件|达到\s*\d+\s*级|完成.{0,12}(主线|任务).{0,8}解锁"
)
VK_ENTER = 0x0D


@dataclass
class SessionInfo:
    window: WindowInfo | None
    phase: str
    screenshot: str
    message: str
    admin: bool = False
    windowed: bool = False


class FeatureLocked(RuntimeError):
    """游戏功能尚未开放；调用方应跳过该采集项而不是清空/报错退出。"""

    def __init__(self, section: str, detail: str = "") -> None:
        self.section = section
        super().__init__(detail or f"{section} 功能尚未解锁")


def _texts(boxes: list[dict[str, Any]]) -> str:
    return "\n".join(str(box.get("text") or "") for box in boxes)


def _has_text(boxes: list[dict[str, Any]], words: tuple[str, ...]) -> bool:
    joined = _texts(boxes)
    return any(word in joined for word in words)


def is_locked(boxes: list[dict[str, Any]]) -> bool:
    return bool(LOCKED_RE.search(_texts(boxes)))


def detect_phase(boxes: list[dict[str, Any]]) -> str:
    """按 OCR 文本判断游戏当前界面。"""
    if not boxes:
        return UNKNOWN
    joined = _texts(boxes)
    texts = {str(box.get("text") or "").strip() for box in boxes}
    if _has_text(boxes, WARNING_TEXTS):
        return WARNING
    if any(word in joined for word in LOGIN_TEXTS):
        return LOGIN
    if _has_text(boxes, POPUP_TEXTS):
        return POPUP
    if "背包" in joined and "商城" in joined:
        return MENU
    if any(anchor in joined for anchor in SUBPAGE_ANCHORS):
        return SUBPAGE
    if "UID" in joined and ("Tab" in joined or "Esc" in joined):
        return IN_GAME
    if "加载" in joined or "提示" in joined:
        return LOADING
    return UNKNOWN


def _client_ratio(window: WindowInfo, box: dict[str, Any]) -> tuple[float, float] | None:
    width, height = window.client_width, window.client_height
    if width <= 0 or height <= 0:
        return None
    offset_x = window.client_rect[0] - window.rect[0]
    offset_y = window.client_rect[1] - window.rect[1]
    x = (float(box["x"]) + float(box["w"]) / 2 - offset_x) / width
    y = (float(box["y"]) + float(box["h"]) / 2 - offset_y) / height
    return (x, y) if 0 <= x <= 1 and 0 <= y <= 1 else None


def _find_text(
    boxes: list[dict[str, Any]],
    text: str,
    *,
    region: tuple[float, float, float, float] | None = None,
    window: WindowInfo | None = None,
) -> dict[str, Any] | None:
    candidates = []
    for box in boxes:
        if text not in str(box.get("text") or ""):
            continue
        if window is not None:
            point = _client_ratio(window, box)
            if point is None:
                continue
            if region is not None and not (region[0] <= point[0] <= region[2] and region[1] <= point[1] <= region[3]):
                continue
        candidates.append(box)
    return max(candidates, key=lambda item: item.get("score") or 0) if candidates else None


def _click_box(window: WindowInfo, box: dict[str, Any]) -> bool:
    point = _client_ratio(window, box)
    if point is None:
        return False
    return click_client(window, point[0], point[1])


def initialize_session(
    settings: Any = None,
    *,
    out_dir: str | Path | None = None,
    window: WindowInfo | None = None,
) -> SessionInfo:
    """捕捉当前游戏窗口并识别状态；不会启动游戏进程。"""
    window = window or find_game_render_window()
    if window is None:
        return SessionInfo(None, NO_WINDOW, "", "未找到 Unity 游戏窗口；请先启动并登录游戏。", is_admin())

    windowed = False
    if getattr(settings, "windowed_capture", False):
        try:
            from .game_config import apply_windowed_capture

            result = apply_windowed_capture()
            windowed = bool(result.applied)
            window = find_game_render_window() or window
        except Exception:
            windowed = False

    target = Path(out_dir or (Path.cwd() / "out" / "init"))
    target.mkdir(parents=True, exist_ok=True)
    image = capture_window(window)
    path = save_png(image, target / f"init_{time.strftime('%Y%m%d_%H%M%S')}.png")
    boxes = ocr_image(path)
    phase = detect_phase(boxes)
    return SessionInfo(
        window=window,
        phase=phase,
        screenshot=str(path),
        message=PHASE_LABELS.get(phase, "未知界面"),
        admin=is_admin(),
        windowed=windowed,
    )


def enter_game(
    window: WindowInfo,
    *,
    stop_event: Any = None,
    on_status: Callable[[str], None] | None = None,
    timeout: float = 45.0,
) -> bool:
    """在登录/提示/加载/礼赠弹窗上自动推进到游戏内；不点公告/商城等业务按钮。"""
    status = on_status or (lambda _message: None)
    deadline = time.monotonic() + timeout
    last_action = ""
    while time.monotonic() < deadline:
        if stop_event is not None and stop_event.is_set():
            return False
        image = capture_window(window)
        boxes = ocr_image(image)
        phase = detect_phase(boxes)
        joined = _texts(boxes)
        # 主界面上的确认弹窗可能同时带有 UID/HUD 文本，必须先于“已在游戏内”判断。
        if "是否要进入家园" in joined:
            box = _find_text(boxes, "取消")
            if box is not None and _click_box(window, box):
                status("已取消进入家园")
            else:
                click_client(window, 0.5, 0.61)
            time.sleep(1.0)
            continue
        if phase in (IN_GAME, MENU, SUBPAGE):
            return True
        if phase == LOGIN:
            box = _find_text(boxes, "开始旅程")
            if box is not None and _click_box(window, box):
                status("已点击「开始旅程」")
            else:
                click_client(window, 0.495, 0.816)
                status("已按校准位置点击开始")
            time.sleep(2.0)
            continue
        if phase == WARNING:
            press_key(window, VK_ENTER)
            status("已确认启动提示")
            time.sleep(1.0)
            continue
        if phase == POPUP:
            click_client(window, 0.985, 0.03)
            status("已关闭游戏内弹窗")
            time.sleep(1.0)
            continue
        # 更新/公告/加载：只处理明确的确认按钮，其他保持等待。
        if phase in (LOADING, UNKNOWN):
            box = _find_text(boxes, "确定", region=(0.25, 0.40, 0.75, 0.85), window=window)
            if box is not None and _click_box(window, box):
                status("已点击更新确认")
                last_action = "confirm"
                time.sleep(1.5)
                continue
            if "加载" not in _texts(boxes) and last_action != "wait":
                status("等待游戏加载…")
                last_action = "wait"
        time.sleep(0.8)
    return False
