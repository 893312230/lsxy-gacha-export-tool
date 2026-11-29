"""手机浏览器上传：临时启动局域网服务并显示二维码。"""

from __future__ import annotations

import io
import secrets
import socket
import threading
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from .. import webapp
from . import theme


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class PhoneServer:
    def __init__(self, port: int = 8866) -> None:
        self.port = 0
        self.token = secrets.token_urlsafe(6)
        self._server: Any = None
        self._thread: threading.Thread | None = None
        for candidate in range(port, port + 20):
            try:
                with socket.socket() as sock:
                    sock.bind(("0.0.0.0", candidate))
            except OSError:
                continue
            self.port = candidate
            break
        else:
            raise RuntimeError("没有可用端口")

    def start(self) -> None:
        import uvicorn

        webapp.set_token(self.token)
        config = uvicorn.Config(webapp.app, host="0.0.0.0", port=self.port, log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        webapp.set_token("")
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=3)

    def url(self) -> str:
        return f"http://{lan_ip()}:{self.port}/?token={self.token}"


class PhoneUploadDialog(QDialog):
    def __init__(self, port: int = 8866, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("手机上传截图")
        self.resize(520, 620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        title = QLabel("手机浏览器上传截图")
        title.setStyleSheet("font-size:17px; font-weight:700;")
        layout.addWidget(title)
        tip = QLabel("手机与电脑需在同一 Wi-Fi。用手机相机/微信扫下面的二维码，选择截图上传；识别仍在本机完成。")
        tip.setWordWrap(True)
        tip.setObjectName("Muted")
        layout.addWidget(tip)

        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setMinimumHeight(260)
        layout.addWidget(self.qr, 1)

        self.url = QLabel()
        self.url.setWordWrap(True)
        self.url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.url.setObjectName("Muted")
        layout.addWidget(self.url)

        buttons = QHBoxLayout()
        copy = QPushButton("复制链接")
        copy.setProperty("variant", "ghost")
        copy.clicked.connect(self._copy)
        close = QPushButton("停止并关闭")
        close.clicked.connect(self.close)
        buttons.addWidget(copy)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)

        self.server: PhoneServer | None = None
        try:
            self.server = PhoneServer(port)
            self.server.start()
            url = self.server.url()
            self.url.setText(url)
            self._show_qr(url)
        except Exception as error:  # noqa: BLE001
            self.url.setText(f"启动失败：{error}")
            self.qr.setText("无法启动局域网服务")
            self.qr.setStyleSheet(f"color:{theme.ERROR};")

    def _show_qr(self, url: str) -> None:
        try:
            import segno

            buffer = io.BytesIO()
            segno.make(url, error="m").save(buffer, kind="png", scale=6, border=2)
            pixmap = QPixmap()
            pixmap.loadFromData(buffer.getvalue())
            self.qr.setPixmap(
                pixmap.scaled(280, 280, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
        except Exception as error:  # noqa: BLE001
            self.qr.setText(f"二维码生成失败：{error}")

    def _copy(self) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(self.url.text())

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.server is not None:
            self.server.stop()
            self.server = None
        super().closeEvent(event)
