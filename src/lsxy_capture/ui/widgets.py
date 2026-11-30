"""通用控件：拖放区、缩略图条、OCR 预览、统计卡、状态胶囊。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Iterable

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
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


class PageHeader(QWidget):
    """页面标题 + 副标题 + 右侧动作区。"""

    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("PageTitle")
        self.subtitle = QLabel(subtitle)
        self.subtitle.setObjectName("PageHint")
        self.subtitle.setWordWrap(True)
        text_box.addWidget(self.title)
        if subtitle:
            text_box.addWidget(self.subtitle)
        layout.addLayout(text_box, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        layout.addLayout(self.actions)

    def add_action(self, widget: QWidget) -> None:
        self.actions.addWidget(widget)


class StatusPill(QLabel):
    """完整度/状态胶囊：ok / warn / missing / info。"""

    def __init__(self, text: str = "", status: str = "info", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("StatusPill")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_status(text, status)

    def set_status(self, text: str, status: str) -> None:
        self.setText(text)
        self.setProperty("variant", f"pill-{status}")
        self.style().unpolish(self)
        self.style().polish(self)


class DomainCard(QFrame):
    """概览/我的数据用：标题 + 数值 + 说明 + 状态胶囊。"""

    clicked = Signal()

    def __init__(
        self,
        title: str,
        value: str = "—",
        hint: str = "",
        status: str = "info",
        pill: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DomainCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        head = QHBoxLayout()
        self.title = QLabel(title)
        self.title.setObjectName("DomainTitle")
        self.pill = StatusPill(pill or "—", status)
        head.addWidget(self.title, 1)
        head.addWidget(self.pill)
        layout.addLayout(head)
        self.value = QLabel(value)
        self.value.setObjectName("StatValue")
        layout.addWidget(self.value)
        self.hint = QLabel(hint)
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

    def set_data(self, value: str, hint: str, status: str, pill: str) -> None:
        self.value.setText(value)
        self.hint.setText(hint)
        self.pill.set_status(pill, status)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class EmptyState(QFrame):
    """空状态：标题 + 说明 + 可选按钮。"""

    def __init__(self, title: str, hint: str, button: QPushButton | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("EmptyCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(6)
        self.title = QLabel(title)
        self.title.setObjectName("EmptyTitle")
        self.hint = QLabel(hint)
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        layout.addWidget(self.title)
        layout.addWidget(self.hint)
        if button is not None:
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)


class IssueRow(QFrame):
    """待办行：严重度点 + 标题/说明 + 去处理。"""

    action = Signal()

    def __init__(self, title: str, detail: str, severity: str = "warn", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("IssueRow")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)
        self.dot = QLabel("●")
        self.dot.setObjectName("IssueDot")
        self.dot.setProperty("variant", severity)
        layout.addWidget(self.dot, alignment=Qt.AlignmentFlag.AlignTop)
        import html

        self.title = QLabel(f"<b>{html.escape(title)}</b><br><span style='color:{theme.MUTED}'>{html.escape(detail)}</span>")
        self.title.setObjectName("IssueTitle")
        self.title.setTextFormat(Qt.TextFormat.RichText)
        self.title.setWordWrap(True)
        self.title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        layout.addWidget(self.title, 1)
        self.button = QPushButton("去处理")
        self.button.setProperty("variant", "ghost")
        self.button.clicked.connect(self.action.emit)
        layout.addWidget(self.button, alignment=Qt.AlignmentFlag.AlignTop)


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
