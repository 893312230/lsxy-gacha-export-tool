"""OCR 引擎适配层：PP-OCRv6 small（onnxocr，默认）与 RapidOCR（回退）。

只负责「图片 -> 文本框」，不做界面解析；解析器统一消费 ocr.Box。
"""

from __future__ import annotations

import os
from typing import Any, Iterable

Box = dict[str, Any]

DEFAULT_ENGINE = "onnxocr"
ENGINE_ENV = "LSXY_OCR_ENGINE"
TEXT_SCORE = float(os.environ.get("LSXY_OCR_TEXT_SCORE", "0.3"))


def _normalize_points(points: Iterable[Any], text: str, score: float) -> Box | None:
    xs = [float(point[0]) for point in points]
    ys = [float(point[1]) for point in points]
    text = str(text or "").strip()
    if not text or not xs or not ys:
        return None
    return {
        "x": min(xs),
        "y": min(ys),
        "w": max(xs) - min(xs),
        "h": max(ys) - min(ys),
        "text": text,
        "score": float(score),
    }


class RapidOcrEngine:
    name = "rapidocr"

    def __init__(self) -> None:
        from rapidocr_onnxruntime import RapidOCR

        options = {
            "text_score": TEXT_SCORE,
            "det_limit_type": "max",
            "det_limit_side_len": 1280,
            "unclip_ratio": 1.8,
            "use_cls": False,
        }
        try:
            self._engine = RapidOCR(**options)
        except TypeError:
            self._engine = RapidOCR()

    def recognize(self, image: Any) -> list[Box]:
        import numpy as np

        result, _ = self._engine(np.asarray(image))
        boxes: list[Box] = []
        for item in result or []:
            try:
                points, text, score = item
            except Exception:
                continue
            box = _normalize_points(points, text, score)
            if box and box["score"] >= TEXT_SCORE:
                boxes.append(box)
        return boxes


class OnnxOcrEngine:
    """PP-OCRv6 small（与 OK-WW 同款模型）。"""

    name = "onnxocr"

    def __init__(self) -> None:
        import logging
        from pathlib import Path

        from onnxocr.onnx_paddleocr import ONNXPaddleOcr

        # onnxocr 会把优化后的模型写到「当前工作目录/cache」；打包后 CWD 可能不可写。
        cache_root = Path(
            os.environ.get("LSXY_CACHE_DIR", Path.home() / ".lsxy_collector" / "cache")
        )
        cache_root.mkdir(parents=True, exist_ok=True)
        previous = os.getcwd()
        logger = logging.getLogger("onnxocr")
        logger.setLevel(logging.WARNING)
        try:
            os.chdir(cache_root)
            options = {"use_angle_cls": False}
            try:
                self._engine = ONNXPaddleOcr(**options, drop_score=TEXT_SCORE, logger=logger)
            except TypeError:
                self._engine = ONNXPaddleOcr(**options, logger=logger)
        finally:
            os.chdir(previous)

    @staticmethod
    def _flatten(raw: Any) -> list[Any]:
        if not raw:
            return []
        if isinstance(raw, list) and raw and isinstance(raw[0], list) and raw[0] and isinstance(raw[0][0], list):
            # PaddleOCR 2.x: [[ [box, (text, score)], ... ]]
            return raw[0]
        return raw

    def recognize(self, image: Any) -> list[Box]:
        import numpy as np

        raw = self._engine.ocr(np.asarray(image))
        boxes: list[Box] = []
        for item in self._flatten(raw):
            try:
                points, payload = item[0], item[1]
            except Exception:
                continue
            if isinstance(payload, (list, tuple)) and payload:
                text = payload[0]
                score = payload[1] if len(payload) > 1 else 1.0
            else:
                text, score = str(payload), 1.0
            box = _normalize_points(points, text, float(score))
            if box and box["score"] >= TEXT_SCORE:
                boxes.append(box)
        return boxes


_engine: Any = None
_engine_name: str | None = None


def engine_name() -> str:
    return (os.environ.get(ENGINE_ENV) or DEFAULT_ENGINE).strip().lower()


def get_engine(name: str | None = None, *, reset: bool = False) -> Any:
    """按名称取引擎；onnxocr 不可用时自动回退 RapidOCR。"""
    global _engine, _engine_name
    requested = (name or engine_name()).strip().lower()
    if _engine is not None and not reset and _engine_name == requested:
        return _engine
    if requested in ("onnx", "onnxocr", "v6"):
        try:
            _engine = OnnxOcrEngine()
            _engine_name = "onnxocr"
            return _engine
        except Exception:
            pass
    _engine = RapidOcrEngine()
    _engine_name = "rapidocr"
    return _engine


def engine_label(name: str | None = None) -> str:
    return "PP-OCRv6 small" if (name or engine_name()) in ("onnx", "onnxocr", "v6") else "RapidOCR (PP-OCRv4)"
