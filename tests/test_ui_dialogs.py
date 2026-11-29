from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from lsxy_capture.ui.phone_dialog import PhoneServer  # noqa: E402
from lsxy_capture.ui.widgets import PreviewDialog  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def test_preview_dialog_draws_boxes(qtbot):
    image = ROOT / "out" / "screens" / "m0_gacha_history.png"
    if not image.is_file():
        pytest.skip("需要本机采集截图 out/screens/m0_gacha_history.png")
    boxes = [
        {"x": 449, "y": 376, "w": 41, "h": 26, "text": "类型", "score": 0.99},
        {"x": 500, "y": 400, "w": 120, "h": 26, "text": "焰境之灵(3星)", "score": 0.98},
    ]
    dialog = PreviewDialog(str(image), boxes)
    qtbot.addWidget(dialog)
    assert dialog.list.count() == 2
    assert len(dialog._rects) == 2
    dialog.close()


def test_phone_server_token(qtbot):
    server = PhoneServer(18866)
    server.start()
    try:
        url = server.url()
        assert "token=" in url
        with urlopen("http://127.0.0.1:%d/" % server.port, timeout=5) as response:
            assert response.status == 200
        with pytest.raises(HTTPError) as error:
            urlopen("http://127.0.0.1:%d/api/characters" % server.port, timeout=5)
        assert error.value.code == 401
        request = Request(
            "http://127.0.0.1:%d/api/characters" % server.port,
            headers={"X-Token": server.token},
        )
        with urlopen(request, timeout=5) as response:
            body = json.loads(response.read().decode())
        assert body["characters"]
    finally:
        server.stop()
