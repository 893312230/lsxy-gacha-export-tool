"""OCR 封装：引擎选择、区域裁剪、繁简归一，输出统一 Box。

解析器只依赖 ``list[Box]``（dict: x/y/w/h/text/raw/score），因此可以：
- 直接对截图跑 OCR；
- 直接加载历史保存的 OCR JSON 做离线回归（不重复跑模型）。
"""

from __future__ import annotations

import io
import json
import os
import re
from pathlib import Path
from typing import Any, Iterable

from . import layout

Box = dict[str, Any]

UID_RE = re.compile(r"UID\s*[:：]?\s*(\d{5,20})", re.I)

_cc = None


def _simplifier():
    """OCR 可能输出繁体/异体字；统一转简体后再做词典匹配。"""
    global _cc
    if _cc is None:
        try:
            from opencc import OpenCC

            _cc = OpenCC("t2s")
        except Exception:
            _cc = False  # type: ignore[assignment]
    return _cc


def to_simplified(text: str) -> str:
    converter = _simplifier()
    if not converter:
        return text
    try:
        return converter.convert(text)
    except Exception:
        return text


def engine():
    """向后兼容：返回当前 OCR 引擎实例。"""
    from .ocr_engines import get_engine

    return get_engine()


def normalize_result(result: Iterable[Any]) -> list[Box]:
    boxes: list[Box] = []
    for item in result or []:
        try:
            box, text, score = item
        except Exception:
            continue
        xs = [point[0] for point in box]
        ys = [point[1] for point in box]
        text = str(text).strip()
        if not text:
            continue
        boxes.append(
            {
                "x": float(min(xs)),
                "y": float(min(ys)),
                "w": float(max(xs) - min(xs)),
                "h": float(max(ys) - min(ys)),
                "text": text,
                "raw": text,
                "score": float(score),
            }
        )
    return boxes


def _load_image(source: str | Path | bytes | bytearray | Any):
    from PIL import Image, ImageOps

    if isinstance(source, (bytes, bytearray)):
        image = Image.open(io.BytesIO(bytes(source)))
    elif isinstance(source, (str, Path)):
        image = Image.open(source)
    elif hasattr(source, "shape") and hasattr(source, "dtype"):
        # capture_win 返回 BGR ndarray（与 OpenCV 一致）。
        array = source
        if getattr(array, "ndim", 0) == 3 and array.shape[2] >= 3:
            array = array[:, :, :3][:, :, ::-1]
        image = Image.fromarray(array)
    else:
        return source
    return ImageOps.exif_transpose(image).convert("RGB")


def _finalize(boxes: list[Box]) -> list[Box]:
    cleaned: list[Box] = []
    for box in boxes:
        raw = str(box.get("text") or "").strip()
        if not raw:
            continue
        text = to_simplified(raw)
        cleaned.append({**box, "text": text, "raw": raw})
    cleaned.sort(key=lambda item: (item["y"], item["x"]))
    return cleaned


def _merge_extra_crops(image, boxes: list[Box], screen: str, ocr) -> list[Box]:
    for extra_region, extra_scale in layout.EXTRA_CROPS.get(screen, ()):
        extra_prepared = layout.crop_region(image, extra_region, upscale=extra_scale)
        if extra_prepared is None:
            continue
        extra_image, extra_rect, extra_factor = extra_prepared
        extra_boxes = layout.map_back(ocr.recognize(extra_image), extra_rect, extra_factor)
        boxes = layout.merge_boxes(boxes, extra_boxes, extra_rect)
    return boxes


def ocr_image(
    source: str | Path | bytes | bytearray | Any,
    screen: str | None = None,
    *,
    engine_name: str | None = None,
    use_crops: bool | None = None,
) -> list[Box]:
    """对 路径 / 图片字节 / PIL / numpy 跑 OCR。

    screen 指定时会按界面裁剪关键区域（抽卡表格只识别表格，名片额外识别左上角昵称）。
    """
    from .ocr_engines import get_engine

    if use_crops is None:
        use_crops = os.environ.get("LSXY_OCR_CROPS", "1") != "0"
    image = _load_image(source)
    ocr = get_engine(engine_name)

    if use_crops and screen in layout.CROP_ONLY:
        prepared = layout.crop(image, screen)
        if prepared is not None:
            cropped, rect, scale = prepared
            boxes = layout.map_back(ocr.recognize(cropped), rect, scale)
            return _finalize(_merge_extra_crops(image, boxes, screen, ocr))

    boxes = ocr.recognize(image)
    if use_crops and screen in layout.REGIONS:
        prepared = layout.crop(image, screen)
        if prepared is not None:
            cropped, rect, scale = prepared
            extra = layout.map_back(ocr.recognize(cropped), rect, scale)
            boxes = layout.merge_boxes(boxes, extra, rect)
    if use_crops and screen:
        boxes = _merge_extra_crops(image, boxes, screen, ocr)
    return _finalize(boxes)


def load_boxes(path: str | Path) -> list[Box]:
    """加载既有 OCR JSON（x/y/w/h/text/score 数组）。"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and "boxes" in data:
        data = data["boxes"]
    boxes: list[Box] = []
    for item in data:
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        boxes.append(
            {
                "x": float(item.get("x", 0)),
                "y": float(item.get("y", 0)),
                "w": float(item.get("w", 0)),
                "h": float(item.get("h", 0)),
                "text": text,
                "raw": str(item.get("raw") or text),
                "score": float(item.get("score", 1.0)),
            }
        )
    return boxes


def find_uid(boxes: Iterable[Box]) -> str | None:
    for box in boxes:
        match = UID_RE.search(box["text"])
        if match:
            return match.group(1)
    return None


def find_box(boxes: Iterable[Box], keyword: str, exact: bool = False) -> Box | None:
    for box in boxes:
        text = box["text"].strip()
        if (text == keyword) if exact else (keyword in text):
            return box
    return None


def right_of(boxes: Iterable[Box], anchor: Box, max_dy: float | None = None) -> Box | None:
    """锚点右侧最近的文本框（同一行）。"""
    center_y = anchor["y"] + anchor["h"] / 2
    limit = max_dy if max_dy is not None else max(12.0, anchor["h"] * 0.8)
    candidates = [
        box
        for box in boxes
        if box["x"] >= anchor["x"] + anchor["w"] - 4
        and abs((box["y"] + box["h"] / 2) - center_y) <= limit
    ]
    return min(candidates, key=lambda box: box["x"]) if candidates else None


def below(boxes: Iterable[Box], anchor: Box, max_dx: float | None = None) -> Box | None:
    """锚点正下方最近的文本框（同列）。"""
    center_x = anchor["x"] + anchor["w"] / 2
    limit = max_dx if max_dx is not None else max(20.0, anchor["w"] * 0.6)
    candidates = [
        box
        for box in boxes
        if box["y"] >= anchor["y"] + anchor["h"] - 4
        and abs((box["x"] + box["w"] / 2) - center_x) <= limit
    ]
    return min(candidates, key=lambda box: box["y"]) if candidates else None


def cluster_rows(boxes: Iterable[Box], tolerance: float = 0.65) -> list[list[Box]]:
    """按纵向位置聚成行，行内按 x 排序（与既有抽卡解析一致）。"""
    rows: list[dict[str, Any]] = []
    for det in sorted(boxes, key=lambda d: (d["y"], d["x"])):
        center = det["y"] + det["h"] / 2
        best = None
        best_delta = None
        for row in rows:
            delta = abs(center - row["center"])
            limit = max(10.0, min(det["h"], row["height"]) * tolerance)
            if delta <= limit and (best_delta is None or delta < best_delta):
                best, best_delta = row, delta
        if best is None:
            rows.append({"center": center, "height": det["h"], "dets": [det]})
        else:
            best["dets"].append(det)
            best["center"] = (best["center"] * (len(best["dets"]) - 1) + center) / len(best["dets"])
    for row in rows:
        row["dets"].sort(key=lambda d: d["x"])
    return [row["dets"] for row in rows]
