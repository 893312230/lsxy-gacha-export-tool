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
        self.resize(560, 420)
        self.settings = settings
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        form = QFormLayout()
        self.relay_url = QLineEdit(settings.relay_url)
        self.relay_url.setPlaceholderText("https://relay.example.com")
        self.relay_token = QLineEdit(settings.relay_token)
        self.relay_token.setEchoMode(QLineEdit.EchoMode.Password)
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

        form.addRow("中转地址", self.relay_url)
        form.addRow("上传 Token", self.relay_token)
        form.addRow("OCR 引擎", self.engine)
        form.addRow("默认昵称", self.nickname)
        form.addRow("手机上传端口", self.port)
        form.addRow("", self.crops)
        form.addRow("", self.restore)
        layout.addLayout(form)

        note = QLabel("OCR 引擎切换在下次启动或重新识别时生效；默认昵称只在没有识别结果时使用。")
        note.setWordWrap(True)
        note.setObjectName("Muted")
        layout.addWidget(note)
        layout.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def save(self) -> None:
        self.settings.relay_url = self.relay_url.text().strip()
        self.settings.relay_token = self.relay_token.text().strip()
        self.settings.ocr_engine = self.engine.currentData()
        self.settings.default_nickname = self.nickname.text().strip() or "星临者"
        self.settings.phone_port = self.port.value()
        self.settings.ocr_crops = self.crops.isChecked()
        self.settings.restore_draft = self.restore.isChecked()
        self.settings.save()
