from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from lsxy_capture.relay import RelayError, relay_endpoint, upload_player


def test_endpoint_requires_https_or_localhost():
    assert relay_endpoint("https://relay.example.com") == "https://relay.example.com/v1/player-sessions"
    assert relay_endpoint("http://127.0.0.1:8788/") == "http://127.0.0.1:8788/v1/player-sessions"
    assert relay_endpoint("http://localhost:8788") == "http://localhost:8788/v1/player-sessions"
    assert relay_endpoint("http://relay.example.com") is None
    assert relay_endpoint("") is None


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        if body.get("uid") == "bad":
            data = json.dumps({"error": {"code": "invalid_player", "message": "uid 非法"}}).encode()
            self.send_response(400)
        else:
            data = json.dumps({"code": "ABCD-EFGH-JKMN", "expiresAt": 1, "kind": "player", "characterCount": 1}).encode()
            self.send_response(201)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        return


def test_upload_player_roundtrip():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        result = upload_player(base, {"uid": "14598113254", "schemaVersion": "lsxy-player/v1"})
        assert result["code"] == "ABCD-EFGH-JKMN"
    finally:
        server.shutdown()
        thread.join(timeout=2)


def test_upload_player_maps_server_error():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        with pytest.raises(RelayError) as info:
            upload_player(base, {"uid": "bad"})
        assert info.value.status == 400
        assert "uid 非法" in str(info.value)
    finally:
        server.shutdown()
        thread.join(timeout=2)
