"""自动采集：画面稳定检测与游戏内自动翻阅坐标。

只做「截屏 + 普通鼠标点击」，不读内存、不注入、不碰协议。
自动翻阅依赖游戏 UI 的相对坐标，窗口大小变化时会按比例缩放；
不同分辨率/UI 缩放仍可能偏移，因此每一步都会重新截图并用 OCR 锚点校验。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np

# 参考分辨率：M0 截图 1616x939（含标题栏）。
REFERENCE_SIZE = (1616, 939)

# 画面稳定阈值（灰度 0~255 的平均绝对差，单位 %）。
CHANGE_THRESHOLD = 1.2
STABLE_SECONDS = 0.7
POLL_SECONDS = 0.45

# 角色页左栏 7 个可见头像的中心（相对坐标）。
CHARACTER_AVATARS = tuple((0.035, y) for y in (0.148, 0.233, 0.318, 0.403, 0.488, 0.573, 0.658))
CHARACTER_DETAIL_TAB = (0.070, 0.942)
CHARACTER_EQUIP_TAB = (0.243, 0.942)

# 背包「灵子」页 9×5 可见格子中心；超出屏幕的会自动裁剪。
SOUL_GRID = tuple(
    (0.159 + 0.060 * column, 0.232 + 0.103 * row)
    for row in range(5)
    for column in range(9)
)

# 奇波小屋 6×5 可见格子中心。
CHIBO_GRID = tuple(
    (0.087 + 0.080 * column, 0.186 + 0.144 * row)
    for row in range(5)
    for column in range(6)
)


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
    """相对坐标 -> 当前窗口像素坐标；去掉过于靠边的点。"""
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


@dataclass
class AutoResult:
    path: str
    screen: str
    confidence: float
    summary: str


__all__ = [
    "CHANGE_THRESHOLD",
    "CHIBO_GRID",
    "CHARACTER_AVATARS",
    "CHARACTER_DETAIL_TAB",
    "CHARACTER_EQUIP_TAB",
    "POLL_SECONDS",
    "REFERENCE_SIZE",
    "SOUL_GRID",
    "STABLE_SECONDS",
    "AutoResult",
    "frame_signature",
    "scaled_points",
    "signature_diff",
]
