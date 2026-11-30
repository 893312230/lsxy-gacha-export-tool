"""按界面裁剪 OCR 区域（参考 OK-WW 的「小区域识别」做法）。

坐标全部用相对比例，适配 1600×900 / 1920×1080 等 16:9 窗口。
"""

from __future__ import annotations

import re
from typing import Any

from PIL import Image

Box = dict[str, Any]

# 界面 -> (左, 上, 右, 下) 以及是否需要整图另做一遍。
# gacha 只裁表格：整屏里的侧栏/说明会干扰行聚类。
REGIONS: dict[str, tuple[float, float, float, float]] = {
    "gacha": (0.25, 0.32, 0.90, 0.76),
    "profile": (0.0, 0.0, 0.52, 0.24),
    "equipment": (0.45, 0.18, 1.0, 0.86),
    # 角色详情/灵子背包/奇波小屋只读右侧面板；小字号放大后再识别。
    "character": (0.60, 0.08, 1.0, 0.84),
    "souls": (0.62, 0.10, 1.0, 0.66),
    "chibos": (0.54, 0.06, 1.0, 0.62),
}

# 只做裁剪、不再整图识别的界面。
CROP_ONLY = {"gacha", "character", "equipment", "souls", "chibos"}

# 主裁剪区之外再补一刀的小区域：等级数字很小，主区域 2× 容易漏。
EXTRA_CROPS: dict[str, tuple[tuple[tuple[float, float, float, float], float], ...]] = {
    "character": (
        ((0.70, 0.20, 0.95, 0.36), 5.0),
        ((0.70, 0.30, 0.82, 0.40), 5.0),
    ),
    # 武器/防具槽的 +N 字号很小，主区域 2× 容易漏；窄裁到前两个槽并 5× 识别。
    "equipment": (((0.69, 0.60, 0.81, 0.69), 5.0),),
}

# 裁剪后的目标倍率；输出长边上限，避免超大图拖慢 rec。
UPSCALE = 2.0
# 右侧面板字号更小，单独调高倍率。
UPSCALE_OVERRIDES = {"character": 3.0, "souls": 3.0, "chibos": 2.5}
MAX_SIDE = 2400

TIME_RE = re.compile(r"\d{4}\s*[-/年.]\s*\d{1,2}\s*[-/月.]\s*\d{1,2}")


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def region_for(screen: str | None) -> tuple[int, int, int, int] | None:
    if not screen or screen not in REGIONS:
        return None
    return REGIONS[screen]


def crop_region(
    image: Image.Image,
    region: tuple[float, float, float, float],
    *,
    upscale: float = UPSCALE,
) -> tuple[Image.Image, tuple[int, int, int, int], float] | None:
    width, height = image.size
    left = int(_clamp(region[0]) * width)
    top = int(_clamp(region[1]) * height)
    right = int(_clamp(region[2]) * width)
    bottom = int(_clamp(region[3]) * height)
    if right - left < 40 or bottom - top < 30:
        return None
    cropped = image.crop((left, top, right, bottom))
    longest = max(cropped.size)
    scale = min(upscale, MAX_SIDE / longest) if longest else 1.0
    if scale < 1.05:
        scale = 1.0
    else:
        cropped = cropped.resize(
            (max(1, int(cropped.width * scale)), max(1, int(cropped.height * scale))),
            Image.LANCZOS,
        )
    return cropped, (left, top, right, bottom), scale


def crop(
    image: Image.Image,
    screen: str | None,
    *,
    upscale: float | None = None,
) -> tuple[Image.Image, tuple[int, int, int, int], float] | None:
    """返回 (裁剪图, 原图矩形, 实际缩放倍率)。"""
    region = region_for(screen)
    if region is None:
        return None
    factor = upscale if upscale is not None else UPSCALE_OVERRIDES.get(screen or "", UPSCALE)
    return crop_region(image, region, upscale=factor)


def map_back(boxes: list[Box], rect: tuple[int, int, int, int], scale: float) -> list[Box]:
    left, top, _right, _bottom = rect
    mapped: list[Box] = []
    for box in boxes:
        mapped.append(
            {
                **box,
                "x": left + box["x"] / scale,
                "y": top + box["y"] / scale,
                "w": box["w"] / scale,
                "h": box["h"] / scale,
            }
        )
    return mapped


def merge_boxes(original: list[Box], added: list[Box], rect: tuple[int, int, int, int]) -> list[Box]:
    """裁剪区内的框用新结果替换，区域外保留原框。"""
    left, top, right, bottom = rect

    def inside(box: Box) -> bool:
        cx = box["x"] + box["w"] / 2
        cy = box["y"] + box["h"] / 2
        return left - 2 <= cx <= right + 2 and top - 2 <= cy <= bottom + 2

    return [box for box in original if not inside(box)] + added


def has_timestamp(boxes: list[Box]) -> bool:
    return any(TIME_RE.search(box.get("text", "")) for box in boxes)
