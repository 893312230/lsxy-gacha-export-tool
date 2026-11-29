"""本地 Web 应用：Windows 直采 + 手机上传截图，生成小程序导入 JSON。

作为包内模块，便于 PyInstaller 打包（入口见 apps/web_import/desktop_main.py）。
"""

from __future__ import annotations

import base64
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .model import Capture
from .ocr import ocr_image
from .relay import RelayError
from .service import (
    auto_parse_images as service_auto_parse,
    build_payload as service_build_payload,
    character_options,
    merge_result,
    parse_boxes as service_parse_boxes,
    upload_capture,
)

WEB_DIR = Path(__file__).with_name("web")
SHOTS = Path(os.environ.get("LSXY_HOME", Path.home() / ".lsxy_collector")) / "screens"

Screen = Literal["profile", "equipment", "exploration", "bag", "gacha"]

app = FastAPI(title="蓝色星原抽卡记录导出小工具 · 手机上传", version="0.3.0")

_token: str = ""


def set_token(token: str) -> None:
    """手机上传模式的可选访问令牌（同局域网防止被随意访问）。"""
    global _token
    _token = (token or "").strip()


@app.middleware("http")
async def _guard(request, call_next):
    if _token and request.url.path.startswith("/api"):
        supplied = request.headers.get("x-token") or request.query_params.get("token") or ""
        if supplied != _token:
            from fastapi.responses import JSONResponse as _JSONResponse

            return _JSONResponse({"error": "unauthorized"}, status_code=401)
    return await call_next(request)


class ParseRequest(BaseModel):
    screen: Screen
    images: list[str] = Field(min_length=1, max_length=40)
    tab: str | None = None
    bag_kind: Literal["characters", "chibos", "souls"] | None = None
    character_name: str | None = None


class CaptureRequest(BaseModel):
    screen: Screen
    tab: str | None = None
    window: str | None = None
    bag_kind: Literal["characters", "chibos", "souls"] | None = None
    character_name: str | None = None


class PayloadRequest(BaseModel):
    capture: dict[str, Any]


class AutoParseRequest(BaseModel):
    images: list[str] = Field(min_length=1, max_length=80)
    character_name: str | None = None


class RelayUploadRequest(BaseModel):
    baseUrl: str
    token: str = ""
    payload: dict[str, Any]


def _decode(data_url: str) -> bytes:
    if "," in data_url:
        data_url = data_url.split(",", 1)[1]
    return base64.b64decode(data_url)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/characters")
def characters() -> JSONResponse:
    """角色词典（名称 + BID），用于装备页人工指定角色。"""
    return JSONResponse({"characters": character_options()})


@app.get("/api/windows")
def windows() -> JSONResponse:
    if sys.platform != "win32":
        return JSONResponse({"platform": sys.platform, "windows": []})
    from .capture_win import list_windows

    data = [window.to_dict() for window in list_windows()]
    data.sort(key=lambda item: item["title"])
    return JSONResponse({"platform": "win32", "windows": data})


@app.post("/api/capture")
def capture(request: CaptureRequest) -> JSONResponse:
    if sys.platform != "win32":
        return JSONResponse({"error": "Windows 直采仅支持 Windows"}, status_code=400)
    from .capture_win import capture_window, find_game_window, save_png

    window = find_game_window(request.window)
    if window is None:
        return JSONResponse({"error": "未找到游戏窗口，请先启动游戏"}, status_code=404)
    image = capture_window(window)
    SHOTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = SHOTS / f"{request.screen}_{stamp}.png"
    save_png(image, path)
    boxes = ocr_image(image, screen=request.screen)
    result = service_parse_boxes(request.screen, boxes, request.tab, request.bag_kind, request.character_name)
    result["image"] = str(path)
    result["window"] = window.title
    result["size"] = f"{window.width}x{window.height}"
    return JSONResponse(result)


@app.post("/api/parse")
def parse(request: ParseRequest) -> JSONResponse:
    merged: dict[str, Any] = {"screen": request.screen, "warnings": []}
    for index, image in enumerate(request.images):
        try:
            result = service_parse_boxes(
                request.screen,
                ocr_image(_decode(image), screen=request.screen),
                request.tab,
                request.bag_kind,
                request.character_name,
            )
        except Exception as error:  # 单张失败不影响其余
            merged["warnings"].append(f"第 {index + 1} 张识别失败: {error}")
            continue
        merge_result(merged, result)
    return JSONResponse(merged)


@app.post("/api/auto-parse")
def auto_parse(request: AutoParseRequest) -> JSONResponse:
    """一次上传多张截图：自动判断界面后分流解析，聚合为同一份采集结果。"""
    return JSONResponse(
        service_auto_parse((_decode(image) for image in request.images), request.character_name)
    )


@app.post("/api/relay/upload-player")
def relay_upload_player(request: RelayUploadRequest) -> JSONResponse:
    try:
        result = upload_capture(request.baseUrl, request.payload, request.token)
    except RelayError as error:
        return JSONResponse(
            {"error": error.code or "relay_error", "message": str(error)},
            status_code=400,
        )
    return JSONResponse(result)


@app.post("/api/payload")
def build_payload(request: PayloadRequest) -> JSONResponse:
    return JSONResponse(service_build_payload(Capture.from_dict(request.capture)))


def run(host: str = "127.0.0.1", port: int = 8765) -> None:
    import uvicorn

    uvicorn.run(app, host=host, port=port, log_level="warning")
