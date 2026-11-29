from __future__ import annotations

import base64
import sys

from fastapi.testclient import TestClient

from lsxy_capture.webapp import app

client = TestClient(app)

# 1x1 透明 PNG
TINY_PNG = base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000d49444154789c6360000002000154a24f5e0000000049454e44ae426082"
    )
).decode()


def test_index_served():
    response = client.get("/")
    assert response.status_code == 200
    assert "星原工坊" in response.text


def test_payload_endpoint():
    capture = {
        "schema": "lsxy-capture/1",
        "game": {"platform": "ios", "capturedAt": "2026-11-28T12:00:00+08:00"},
        "player": {"uid": "14598113254", "createdAt": "2026-11-26"},
        "counts": {"characters": 1, "chibos": 2, "souls": None},
        "characters": [{"bid": "108001", "name": "忒拉拉", "equipScore": 83}],
        "chibos": [],
        "souls": [],
        "exploration": {"mode": "global", "percent": 12.3, "level": 3, "regions": []},
        "gacha": {"pools": [], "records": [
            {"gachaTime": "2026-11-26T12:53+08:00", "gachaTimeRaw": 1795668780,
             "poolId": "xianding", "itemType": 9, "itemId": "soul-0-074",
             "itemName": "焰境之灵", "rarity": 3}
        ]},
        "provenance": {"source": "ui-ocr", "reviewed": False, "screens": {},
                       "lowConfidenceFields": [], "toolVersion": "test", "notes": ""},
    }
    response = client.post("/api/payload", json={"capture": capture})
    assert response.status_code == 200
    body = response.json()
    assert body["errors"] == []
    payload = body["payload"]
    assert payload["uid"] == "14598113254"
    assert payload["playerCreatedAt"] == "2026-11-26"
    assert payload["explorationProgress"] == 12.3
    assert payload["buildsByCharacterBid"]["108001"]["equipScore"] == 83
    assert payload["ownedChiboCount"] == 2
    assert payload["gachaPools"][0]["drawCount"] == 1


def test_parse_endpoint_tolerates_bad_image():
    response = client.post("/api/parse", json={"screen": "profile", "images": [TINY_PNG]})
    assert response.status_code == 200
    body = response.json()
    assert body["screen"] == "profile"
    assert body["warnings"]


def test_windows_list_endpoint():
    response = client.get("/api/windows")
    assert response.status_code == 200
    body = response.json()
    assert "platform" in body and isinstance(body["windows"], list)


def test_capture_rejects_missing_window():
    import sys

    response = client.post("/api/capture", json={"screen": "profile", "window": "__no_such_window__"})
    if sys.platform == "win32":
        assert response.status_code == 404
    else:
        assert response.status_code == 400


def test_token_guard_for_phone_upload():
    from lsxy_capture import webapp

    webapp.set_token("secret-token")
    try:
        assert client.get("/api/characters").status_code == 401
        assert client.get("/api/characters", headers={"X-Token": "secret-token"}).status_code == 200
        assert client.get("/api/characters?token=secret-token").status_code == 200
        assert client.get("/").status_code == 200
    finally:
        webapp.set_token("")
