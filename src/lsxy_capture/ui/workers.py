"""后台 OCR 任务：串行识别，逐张回报，可取消。"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Signal

from ..ocr import ocr_image
from ..service import parse_boxes
from ..screens.detect import detect_bag_kind, detect_screen
from .state import ImageItem


@dataclass
class ParsedImage:
    item: ImageItem
    screen: str | None
    result: dict[str, Any]
    index: int
    total: int


class WorkerSignals(QObject):
    parsed = Signal(object)  # ParsedImage
    failed = Signal(int, str)  # index, message
    finished = Signal(int, int)  # done, total
    cancelled = Signal(int, int)


class UploadSignals(QObject):
    done = Signal(object, str)  # result, error


class UploadTask(QRunnable):
    def __init__(self, payload: dict[str, Any], base_url: str, token: str = "") -> None:
        super().__init__()
        self.payload = payload
        self.base_url = base_url
        self.token = token
        self.signals = UploadSignals()

    def run(self) -> None:
        from ..service import upload_capture

        try:
            result = upload_capture(self.base_url, self.payload, self.token)
        except Exception as error:  # noqa: BLE001
            self.signals.done.emit(None, str(error))
            return
        self.signals.done.emit(result, "")



class ParseTask(QRunnable):
    """mode=auto 自动分类；mode=single 按指定界面解析。"""

    def __init__(
        self,
        paths: list[str],
        *,
        mode: str = "auto",
        screen: str | None = None,
        bag_kind: str | None = None,
        character_name: str | None = None,
    ) -> None:
        super().__init__()
        self.paths = list(paths)
        self.mode = mode
        self.screen = screen
        self.bag_kind = bag_kind
        self.character_name = character_name
        self.signals = WorkerSignals()
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        total = len(self.paths)
        done = 0
        cancelled = False
        for index, path in enumerate(self.paths):
            if self._cancel.is_set():
                cancelled = True
                break
            try:
                screen = self.screen
                confidence = 1.0
                hint = None
                if self.mode == "auto":
                    boxes = ocr_image(path)
                    screen, confidence, _ = detect_screen(boxes)
                    if screen is None:
                        from ..screens.detect import UID_RE

                        hint = "profile" if any(UID_RE.search(box.get("text", "")) for box in boxes) else None
                        warning = (
                            "含 UID 但无法判断界面（如为名片/主界面，可在名片页手填 UID）"
                            if hint
                            else "无法判断界面，已跳过"
                        )
                        item = ImageItem(
                            path=path,
                            screen=None,
                            confidence=round(confidence, 2),
                            hint=hint,
                            warnings=[warning],
                            boxes=boxes,
                        )
                        self.signals.parsed.emit(
                            ParsedImage(item=item, screen=None, result={"warnings": [warning]}, index=index, total=total)
                        )
                        done += 1
                        continue
                    kind = detect_bag_kind(boxes) if screen == "bag" else None
                    result = parse_boxes(screen, boxes, bag_kind=kind, character_name=self.character_name)
                else:
                    boxes = ocr_image(path, screen=screen)
                    result = parse_boxes(
                        screen or "",
                        boxes,
                        bag_kind=self.bag_kind,
                        character_name=self.character_name,
                    )
                item = ImageItem(
                    path=path,
                    screen=screen,
                    confidence=round(confidence, 2) if self.mode == "auto" else 1.0,
                    hint=hint,
                    warnings=list(result.get("warnings", [])),
                    boxes=boxes,
                )
                self.signals.parsed.emit(
                    ParsedImage(item=item, screen=screen, result=result, index=index, total=total)
                )
            except Exception as error:  # noqa: BLE001
                self.signals.failed.emit(index, str(error))
            done += 1
        if cancelled:
            self.signals.cancelled.emit(done, total)
        else:
            self.signals.finished.emit(done, total)
