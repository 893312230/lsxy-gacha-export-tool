"""自动采集：画面稳定检测与游戏内自动翻阅布局。

只做「截屏 + 普通鼠标点击」，不读内存、不注入、不碰协议。
坐标全部用**客户区相对比例**（0~1），窗口大小变化时按比例缩放；
不同分辨率/UI 缩放仍可能偏移，因此每一步都会重新截图并用 OCR 锚点校验。

实机 1600×900 客户区（窗口 1616×939，标题栏 33px、左右边框 8px）标定：
- 角色头像 8 个可见（第 8 个贴底），x≈0.042，y≈0.141 起、步长 0.0895；
- 底栏「详情」≈0.098、「装备」≈0.274，y≈0.936；
- 灵子背包 9×5 格，x≈0.151 起、步长 0.060，y≈0.203 起、步长 0.1067；
- 奇波小屋 6×4 格（不是 6×5），x≈0.075 起、步长 0.0906，y≈0.161 起、步长 0.1444；
- 奇波左右切屋箭头约 x 0.032 / 0.568，y 0.471。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

# 参考窗口（含标题栏/边框，M0 截图 1616x939）。
REFERENCE_SIZE = (1616, 939)
REFERENCE_CLIENT = (1600, 900)

# 画面稳定阈值（灰度 0~255 的平均绝对差，单位 %）。
CHANGE_THRESHOLD = 1.2
STABLE_SECONDS = 0.7
POLL_SECONDS = 0.45

# 点击安全区（客户区相对坐标，左、上、右、下）。
SAFE_ZONES: dict[str, tuple[float, float, float, float]] = {
    "characters": (0.015, 0.09, 0.36, 0.97),
    "souls": (0.10, 0.16, 0.70, 0.75),
    "chibos": (0.015, 0.08, 0.60, 0.60),
    "gacha": (0.14, 0.30, 0.88, 0.77),
}


def _grid(x0: float, y0: float, dx: float, dy: float, columns: int, rows: int) -> tuple[tuple[float, float], ...]:
    return tuple((x0 + dx * column, y0 + dy * row) for row in range(rows) for column in range(columns))


@dataclass(frozen=True)
class LayoutProfile:
    """一套客户区布局。name 用于日志/报告。"""

    name: str
    client_size: tuple[int, int]
    avatars: tuple[tuple[float, float], ...]
    detail_tab: tuple[float, float]
    equip_tab: tuple[float, float]
    soul_grid: tuple[tuple[float, float], ...]
    chibo_grid: tuple[tuple[float, float], ...]
    chibo_prev: tuple[float, float]
    chibo_next: tuple[float, float]
    gacha_prev: tuple[float, float] = (0.2656, 0.7156)
    gacha_next: tuple[float, float] = (0.8325, 0.7156)
    gacha_tabs: tuple[tuple[float, float], ...] = (
        (0.178, 0.374),
        (0.178, 0.436),
        (0.178, 0.497),
        (0.178, 0.556),
        (0.178, 0.617),
    )
    safe_zones: dict[str, tuple[float, float, float, float]] = field(default_factory=lambda: dict(SAFE_ZONES))

    def points(self, mode: str) -> tuple[tuple[float, float], ...]:
        if mode == "characters":
            return self.avatars
        if mode == "souls":
            return self.soul_grid
        if mode == "chibos":
            return self.chibo_grid
        return ()

    def in_safe_zone(self, mode: str, point: tuple[float, float]) -> bool:
        zone = self.safe_zones.get(mode)
        if zone is None:
            return True
        x, y = point
        left, top, right, bottom = zone
        return left <= x <= right and top <= y <= bottom


# 实机 1600×900 客户区标定；新分辨率/UI 缩放用 overlay 工具再校对。
DEFAULT_LAYOUT = LayoutProfile(
    name="default-1600x900",
    client_size=REFERENCE_CLIENT,
    avatars=tuple((0.042, 0.141 + 0.0895 * index) for index in range(8)),
    detail_tab=(0.098, 0.963),
    equip_tab=(0.274, 0.963),
    soul_grid=_grid(0.151, 0.203, 0.060, 0.1067, 9, 5),
    chibo_grid=_grid(0.075, 0.161, 0.0906, 0.1444, 6, 4),
    chibo_prev=(0.032, 0.471),
    chibo_next=(0.568, 0.471),
    gacha_prev=(0.2656, 0.7156),
    gacha_next=(0.8325, 0.7156),
    gacha_tabs=(
        (0.178, 0.374),
        (0.178, 0.436),
        (0.178, 0.497),
        (0.178, 0.556),
        (0.178, 0.617),
    ),
)

# 兼容旧代码/测试的常量。
CHARACTER_AVATARS = DEFAULT_LAYOUT.avatars
CHARACTER_DETAIL_TAB = DEFAULT_LAYOUT.detail_tab
CHARACTER_EQUIP_TAB = DEFAULT_LAYOUT.equip_tab
SOUL_GRID = DEFAULT_LAYOUT.soul_grid
CHIBO_GRID = DEFAULT_LAYOUT.chibo_grid
CHIBO_PREV = DEFAULT_LAYOUT.chibo_prev
CHIBO_NEXT = DEFAULT_LAYOUT.chibo_next

# 奇波网格只扫 6×4；第 5 行会落到最底部排序/整理区域。
CHIBO_ROWS = 4
CHIBO_COLUMNS = 6


def frame_signature(image: np.ndarray, size: tuple[int, int] = (48, 27)) -> bytes:
    """把 BGR 图压成小灰度签名，用于快速比较画面是否变化。"""
    if image.size == 0:
        return b""
    import cv2

    small = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    return gray.tobytes()


def signature_diff(left: bytes, right: bytes) -> float:
    """两个签名的平均绝对差（0~100）。"""
    if not left or not right or len(left) != len(right):
        return 100.0
    a = np.frombuffer(left, dtype=np.uint8).astype(np.int16)
    b = np.frombuffer(right, dtype=np.uint8).astype(np.int16)
    return float(np.abs(a - b).mean() / 255.0 * 100.0)


def scaled_points(
    points: Iterable[tuple[float, float]],
    width: int,
    height: int,
    *,
    margin: float = 0.02,
) -> list[tuple[float, float]]:
    """相对坐标 -> 当前客户区像素坐标；去掉过于靠边的点。"""
    result: list[tuple[float, float]] = []
    for x_ratio, y_ratio in points:
        x = x_ratio * width
        y = y_ratio * height
        if x < width * margin or y < height * margin:
            continue
        if x > width * (1 - margin) or y > height * (1 - margin):
            continue
        result.append((x, y))
    return result


def point_to_capture(
    point: tuple[float, float],
    client_offset: tuple[int, int],
    client_size: tuple[int, int],
) -> tuple[float, float]:
    """客户区比例 -> 整窗截图坐标（用于 overlay 预览）。"""
    offset_x, offset_y = client_offset
    width, height = client_size
    return offset_x + point[0] * width, offset_y + point[1] * height


@dataclass
class AutoResult:
    path: str
    screen: str
    confidence: float
    summary: str


__all__ = [
    "CHANGE_THRESHOLD",
    "CHIBO_COLUMNS",
    "CHIBO_GRID",
    "CHIBO_NEXT",
    "CHIBO_PREV",
    "CHIBO_ROWS",
    "CHARACTER_AVATARS",
    "CHARACTER_DETAIL_TAB",
    "CHARACTER_EQUIP_TAB",
    "DEFAULT_LAYOUT",
    "LAYOUT",
    "POLL_SECONDS",
    "REFERENCE_CLIENT",
    "REFERENCE_SIZE",
    "SAFE_ZONES",
    "SOUL_GRID",
    "STABLE_SECONDS",
    "AutoResult",
    "LayoutProfile",
    "frame_signature",
    "point_to_capture",
    "scaled_points",
    "signature_diff",
]

# 保留一个可替换的全局布局，方便 probe/测试覆盖。
LAYOUT = DEFAULT_LAYOUT
