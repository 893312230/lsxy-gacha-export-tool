"""通用控件：拖放区、缩略图条、OCR 预览、小程序码卡片、统计卡。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Iterable

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .settings import MINIPROGRAM_NAME, asset_path


class StatCard(QFrame):
    def __init__(self, label: str, value: str = "—", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)
        self.value = QLabel(value)
        self.value.setObjectName("StatValue")
        self.label = QLabel(label)
        self.label.setObjectName("StatLabel")
        layout.addWidget(self.value)
        layout.addWidget(self.label)

    def set_value(self, value: Any) -> None:
        text = "—" if value is None or value == "" else str(value)
        self.value.setText(text)


class DropArea(QFrame):
    filesDropped = Signal(list)
    clicked = Signal()

    def __init__(self, title: str, hint: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setObjectName("Card")
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(4)
        self.title = QLabel(title)
        self.title.setStyleSheet(f"font-size:15px; font-weight:700; color:{theme.TEXT};")
        self.hint = QLabel(hint)
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        layout.addWidget(self.title)
        layout.addWidget(self.hint)
        self._normal = f"QFrame#Card {{ border: 1px dashed {theme.BORDER}; border-radius: 10px; }}"
        self._hover = f"QFrame#Card {{ border: 1px dashed {theme.ACCENT}; border-radius: 10px; background:{theme.SURFACE_ALT}; }}"
        self.setStyleSheet(f"QFrame#Card {{ border: 1px dashed {theme.BORDER}; border-radius: 10px; }}")

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setStyleSheet(self._hover)

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self.setStyleSheet(self._normal)

    def dropEvent(self, event) -> None:  # noqa: N802
        self.setStyleSheet(self._normal)
        paths = []
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path and Path(path).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                paths.append(path)
        if paths:
            self.filesDropped.emit(paths)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class ImageStrip(QWidget):
    previewRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setIconSize(self.list.iconSize().expandedTo(self.list.iconSize()))
        self.list.setIconSize(QPixmap(120, 68).size())
        self.list.setGridSize(QPixmap(150, 110).size())
        self.list.setSpacing(4)
        self.list.itemDoubleClicked.connect(self._preview)
        layout.addWidget(self.list)

    def _preview(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self.previewRequested.emit(path)

    def set_images(self, items: Iterable[Any]) -> None:
        self.list.clear()
        for item in items:
            path = getattr(item, "path", "")
            screen = getattr(item, "screen", None) or "未识别"
            pixmap = QPixmap(path)
            icon = QIcon()
            if not pixmap.isNull():
                icon = QIcon(pixmap.scaled(120, 68, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            label = f"{Path(path).name}\n{screen}"
            entry = QListWidgetItem(icon, label)
            entry.setData(Qt.ItemDataRole.UserRole, path)
            entry.setToolTip(path)
            self.list.addItem(entry)


class _BoxItem(QRectF):
    pass


class PreviewDialog(QWidget):
    """独立预览窗口：截图 + OCR 框 + 文本列表。"""

    def __init__(self, path: str, boxes: list[dict[str, Any]] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle(f"预览 · {Path(path).name}")
        self.resize(1180, 760)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        self.view = QGraphicsView()
        self.view.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.scene = QGraphicsScene(self)
        self.view.setScene(self.scene)
        layout.addWidget(self.view, 4)

        side = QVBoxLayout()
        self.info = QLabel(path)
        self.info.setObjectName("Muted")
        self.info.setWordWrap(True)
        side.addWidget(self.info)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._focus_box)
        side.addWidget(self.list, 1)
        close = QPushButton("关闭")
        close.setProperty("variant", "ghost")
        close.clicked.connect(self.close)
        side.addWidget(close)
        layout.addLayout(side, 1)

        self._pixmap = QPixmap(path)
        self._rects: list[Any] = []
        self._render(boxes or [])

    def _render(self, boxes: list[dict[str, Any]]) -> None:
        if self._pixmap.isNull():
            self.info.setText(f"{self.info.text()}\n无法读取图片")
            return
        self.scene.addPixmap(self._pixmap)
        rects = []
        for index, box in enumerate(boxes):
            rect = self.scene.addRect(
                QRectF(box["x"], box["y"], box["w"], box["h"]),
                QPen(QColor(theme.ACCENT), 1.6),
                QBrush(QColor(79, 156, 249, 28)),
            )
            rect.setToolTip(f"{box.get('text','')} ({box.get('score',0):.2f})")
            rects.append(rect)
            item = QListWidgetItem(f"{index + 1:02d}  {box.get('text','')}  ({box.get('score',0):.2f})")
            item.setData(Qt.ItemDataRole.UserRole, index)
            self.list.addItem(item)
        self._rects = rects
        self.view.fitInView(self.scene.itemsBoundingRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def _focus_box(self, row: int) -> None:
        if 0 <= row < len(self._rects):
            for rect in self._rects:
                rect.setPen(QPen(QColor(theme.ACCENT), 1.6))
            self._rects[row].setPen(QPen(QColor(theme.GOLD), 2.6))
            self.view.ensureVisible(self._rects[row], 60, 60)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.scene.itemsBoundingRect().width() > 0:
            self.view.fitInView(self.scene.itemsBoundingRect(), Qt.AspectRatioMode.KeepAspectRatio)


class QrCard(QFrame):
    """小程序码卡片；官方图缺失时显示占位说明。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        title = QLabel(f"扫码打开「{MINIPROGRAM_NAME}」")
        title.setStyleSheet("font-size:15px; font-weight:700;")
        layout.addWidget(title)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumSize(220, 220)
        self.image.setMaximumHeight(260)
        layout.addWidget(self.image)
        self.tip = QLabel()
        self.tip.setObjectName("Muted")
        self.tip.setWordWrap(True)
        layout.addWidget(self.tip)
        buttons = QHBoxLayout()
        self.open_btn = QPushButton("选择小程序码图片")
        self.open_btn.setProperty("variant", "ghost")
        self.open_btn.clicked.connect(self._choose)
        buttons.addWidget(self.open_btn)
        layout.addLayout(buttons)
        self._code_path = asset_path("miniprogram-code.png")
        self._load()

    def _load(self) -> None:
        if self._code_path.is_file():
            pixmap = QPixmap(str(self._code_path))
            if not pixmap.isNull():
                self.image.setPixmap(
                    pixmap.scaled(240, 240, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
                self.tip.setText(f"微信扫一扫，直达「{MINIPROGRAM_NAME}」数据导入页。")
                return
        self.image.setText("未放入官方小程序码\n（assets/miniprogram-code.png）")
        self.image.setStyleSheet(f"color:{theme.MUTED}; border:1px dashed {theme.BORDER}; border-radius:8px;")
        self.tip.setText(
            f"请在微信公众平台下载官方「小程序码」后放到 assets/miniprogram-code.png；"
            f"暂时可让用户微信搜索「{MINIPROGRAM_NAME}」。"
        )

    def _choose(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择小程序码图片", "", "图片 (*.png *.jpg *.jpeg)")
        if path:
            self._code_path = Path(path)
            self._load()
