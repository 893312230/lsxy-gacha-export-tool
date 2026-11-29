"""提权采集代理：以管理员运行，提供窗口截图/OCR/点击/按键的本地 HTTP 接口。

用途：官方启动器与游戏以管理员运行，普通权限进程的 SendInput 会被 UIPI 拦截；
本代理以管理员启动后，可以驱动游戏窗口完成 M0 取证（只点击/截图，不读内存、不碰协议）。

启动（需要管理员；本机 UAC 为“提权不弹窗”时可静默）::

    python tools/elev_agent.py --port 8791 --token <随机串>

接口（仅 127.0.0.1，需 X-Token）：
- GET  /windows
- POST /capture  {"window": "蓝色星原", "save": "out/screens/x.png", "ocr": true}
- POST /click    {"window": "...", "x": 1029, "y": 693}
- POST /key      {"window": "...", "vk": 13}
- POST /exit
"""

from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lsxy_capture.capture_win import (  # noqa: E402
    click_at,
    capture_window,
    find_game_window,
    list_windows,
    save_png,
)
from lsxy_capture.ocr import ocr_image  # noqa: E402

TOKEN = ""


class Handler(BaseHTTPRequestHandler):
    def _auth(self) -> bool:
        return self.headers.get("X-Token") == TOKEN

    def _json(self, payload: dict[str, Any], status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if not self._auth():
            self._json({"error": "unauthorized"}, 401)
            return
        if self.path == "/windows":
            self._json({"windows": [window.to_dict() for window in list_windows()]})
            return
        self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        if not self._auth():
            self._json({"error": "unauthorized"}, 401)
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self._json({"error": "invalid json"}, 400)
            return

        if self.path == "/capture":
            window = find_game_window(body.get("window"))
            if window is None:
                self._json({"error": "window not found"}, 404)
                return
            image = capture_window(window)
            save = body.get("save")
            if save:
                save_png(image, save)
            payload: dict[str, Any] = {
                "window": window.title,
                "size": [window.width, window.height],
                "rect": list(window.rect),
                "image": save,
            }
            if body.get("ocr", True):
                payload["boxes"] = ocr_image(image)
            self._json(payload)
            return

        if self.path == "/click":
            window = find_game_window(body.get("window"))
            if window is None:
                self._json({"error": "window not found"}, 404)
                return
            click_at(window, float(body.get("x")), float(body.get("y")))
            self._json({"ok": True, "window": window.title})
            return

        if self.path == "/key":
            window = find_game_window(body.get("window"))
            if window is None:
                self._json({"error": "window not found"}, 404)
                return
            import ctypes
            import ctypes.wintypes as wt
            import time

            class MOUSEINPUT(ctypes.Structure):
                _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                            ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]

            class KEYBDINPUT(ctypes.Structure):
                _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                            ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]

            class HARDWAREINPUT(ctypes.Structure):
                _fields_ = [("uMsg", wt.WORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]

            class INPUT(ctypes.Structure):
                class _I(ctypes.Union):
                    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

                _anonymous_ = ("i",)
                _fields_ = [("type", wt.DWORD), ("i", _I)]

            from lsxy_capture.capture_win import focus_window

            focus_window(window)
            time.sleep(0.3)
            user32 = ctypes.windll.user32
            vk = int(body.get("vk"))
            scan = user32.MapVirtualKeyW(vk, 0)
            down = INPUT(type=1)
            down.ki = KEYBDINPUT(0, scan, 0x0008, 0, None)
            up = INPUT(type=1)
            up.ki = KEYBDINPUT(0, scan, 0x0008 | 0x0002, 0, None)
            user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
            time.sleep(max(0.05, float(body.get("hold_ms", 50)) / 1000.0))
            user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))
            self._json({"ok": True, "vk": vk, "scan": scan})
            return

        if self.path == "/exit":
            self._json({"ok": True})
            import threading

            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        self._json({"error": "not found"}, 404)

    def log_message(self, *args: Any) -> None:
        return


def main() -> int:
    global TOKEN
    parser = argparse.ArgumentParser(description="提权采集代理")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--token", required=True)
    args = parser.parse_args()
    TOKEN = args.token
    server = HTTPServer((args.host, args.port), Handler)
    print(f"agent listening on {args.host}:{args.port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
