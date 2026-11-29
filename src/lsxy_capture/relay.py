"""上传玩家资料到取件码中转服务（stdlib，无第三方依赖）。"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlparse

PLAYER_PATH = "/v1/player-sessions"


class RelayError(RuntimeError):
    def __init__(self, message: str, *, status: int = 0, code: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def relay_endpoint(base_url: str, path: str = PLAYER_PATH) -> str | None:
    """校验并拼接中转地址；生产只允许 HTTPS，本机调试允许 HTTP。"""
    base = (base_url or "").strip().rstrip("/")
    if not base:
        return None
    parsed = urlparse(base)
    if not parsed.hostname:
        return None
    if parsed.scheme == "https":
        return base + path
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"):
        return base + path
    return None


def upload_player(
    base_url: str,
    payload: dict[str, Any],
    *,
    token: str = "",
    timeout: float = 20.0,
) -> dict[str, Any]:
    url = relay_endpoint(base_url)
    if not url:
        raise RelayError("请填写 HTTPS 中转地址（本机调试可用 127.0.0.1）")
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    # 中转通常在本机/内网，绕开系统代理，避免被代理劫持。
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            status = response.status
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        message = _error_message(raw) or f"中转服务器返回 {error.code}"
        raise RelayError(message, status=error.code) from error
    except urllib.error.URLError as error:
        raise RelayError(f"无法连接中转服务器：{error.reason}") from error
    except TimeoutError as error:
        raise RelayError("中转服务器超时，请稍后重试") from error

    try:
        data = json.loads(raw)
    except ValueError as error:
        raise RelayError("中转服务器返回的不是有效 JSON") from error
    if not isinstance(data, dict):
        raise RelayError("中转服务器返回的数据格式不正确")
    if status < 200 or status >= 300:
        raise RelayError(_error_message(raw) or f"中转服务器返回 {status}", status=status)
    code = str(data.get("code") or "").strip()
    if not code:
        raise RelayError("中转服务器没有返回取件码")
    return data


def _error_message(raw: str) -> str:
    try:
        body = json.loads(raw)
    except ValueError:
        return ""
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        return str(error.get("message") or "")
    return ""
