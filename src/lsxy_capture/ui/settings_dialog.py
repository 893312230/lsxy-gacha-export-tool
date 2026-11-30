"""设置对话框。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
)

from .settings import Settings


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.resize(560, 470)
        self.settings = settings
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        form = QFormLayout()
        self.engine = QComboBox()
        self.engine.addItem("PP-OCRv6 small（推荐，精度高）", "onnxocr")
        self.engine.addItem("RapidOCR / PP-OCRv4（兼容模式）", "rapidocr")
        index = self.engine.findData(settings.ocr_engine)
        self.engine.setCurrentIndex(max(0, index))
        self.nickname = QLineEdit(settings.default_nickname)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(settings.phone_port)
        self.crops = QCheckBox("按界面裁剪关键区域后再识别（推荐）")
        self.crops.setChecked(settings.ocr_crops)
        self.restore = QCheckBox("启动时恢复上次未导出的进度")
        self.restore.setChecked(settings.restore_draft)
        self.windowed = QCheckBox("窗口化采集（固定 1600×900）")
        self.windowed.setChecked(settings.windowed_capture)

        form.addRow("OCR 引擎", self.engine)
        form.addRow("默认昵称", self.nickname)
        form.addRow("手机上传端口", self.port)
        form.addRow("", self.crops)
        form.addRow("", self.restore)
        form.addRow("", self.windowed)
        layout.addLayout(form)

        note = QLabel(
            "OCR 引擎切换在下次启动或重新识别时生效；默认昵称只在没有识别结果时使用。\n"
            "勾选窗口化采集时，游戏未运行会写入 1600×900 窗口配置；游戏已运行则直接调整窗口（需管理员）。"
        )
        note.setWordWrap(True)
        note.setObjectName("Muted")
        layout.addWidget(note)
        layout.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def save(self) -> None:
        self.settings.ocr_engine = self.engine.currentData()
        self.settings.default_nickname = self.nickname.text().strip() or "星临者"
        self.settings.phone_port = self.port.value()
        self.settings.ocr_crops = self.crops.isChecked()
        self.settings.restore_draft = self.restore.isChecked()
        self.settings.windowed_capture = self.windowed.isChecked()
        self.settings.save()
