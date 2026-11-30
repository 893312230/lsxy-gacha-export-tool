"""自动翻阅实机探针：先看窗口/坐标，再跑序列。

用法（在仓库根目录）::

    python tools/auto_probe.py --list
    python tools/auto_probe.py --shot client
    python tools/auto_probe.py --overlay --mode characters
    python tools/auto_probe.py --run characters --save-draft
    python tools/auto_probe.py --run souls --window AzurPromilia

设计：只截屏 + 普通鼠标点击/滚轮；不读内存、不注入、不碰协议。
执行前建议先以管理员身份运行（游戏通常以管理员运行，UIPI 会拦截普通权限点击）。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lsxy_capture.auto import DEFAULT_LAYOUT, point_to_capture  # noqa: E402
from lsxy_capture.auto_runner import ScreenWatchRunner, SequenceRunner  # noqa: E402
from lsxy_capture.capture_win import (  # noqa: E402
    capture_client,
    capture_window,
    click_client,
    find_game_render_window,
    is_admin,
    list_windows,
    press_key,
    save_png,
    scroll_client,
    window_tree,
)


def _print_window(window) -> None:
    if window is None:
        print("未找到游戏窗口。请先启动游戏并登录。")
        return
    print(
        json.dumps(
            {
                "title": window.title,
                "class": window.class_name,
                "pid": window.pid,
                "rect": list(window.rect),
                "client_rect": list(window.client_rect),
                "client_size": [window.client_width, window.client_height],
                "unity": window.is_unity,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def _overlay(window, mode: str, out: Path) -> Path:
    import cv2

    image = capture_window(window)
    offset = (window.client_rect[0] - window.rect[0], window.client_rect[1] - window.rect[1])
    size = (window.client_width, window.client_height)
    if mode == "characters":
        points = [(point, (255, 160, 0)) for point in DEFAULT_LAYOUT.avatars]
        points += [(DEFAULT_LAYOUT.detail_tab, (0, 200, 0)), (DEFAULT_LAYOUT.equip_tab, (0, 200, 0))]
    elif mode == "souls":
        points = [(point, (255, 160, 0)) for point in DEFAULT_LAYOUT.soul_grid]
    elif mode == "chibos":
        points = [(point, (255, 160, 0)) for point in DEFAULT_LAYOUT.chibo_grid]
        points += [(DEFAULT_LAYOUT.chibo_prev, (0, 200, 0)), (DEFAULT_LAYOUT.chibo_next, (0, 200, 0))]
    else:
        points = [(DEFAULT_LAYOUT.gacha_prev, (0, 200, 0)), (DEFAULT_LAYOUT.gacha_next, (0, 200, 0))]
    for (rx, ry), color in points:
        x, y = point_to_capture((rx, ry), offset, size)
        cv2.circle(image, (int(x), int(y)), 10, color, 2)
        cv2.putText(image, f"{rx:.3f},{ry:.3f}", (int(x) + 12, int(y) + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.35, color, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    save_png(image, out)
    print(f"overlay -> {out}（{len(points)} 个点）")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="自动翻阅实机探针")
    parser.add_argument("--list", action="store_true", help="列出顶层窗口与子窗口")
    parser.add_argument("--shot", choices=("client", "window"), help="截图")
    parser.add_argument("--overlay", action="store_true", help="把点击点画到整窗截图上")
    parser.add_argument("--mode", choices=("characters", "souls", "chibos", "gacha", "watch"), default="characters")
    parser.add_argument("--run", choices=("characters", "souls", "chibos", "gacha", "watch"), help="执行序列")
    parser.add_argument("--window", help="窗口标题片段（默认自动找 Unity 窗口）")
    parser.add_argument("--out", default="", help="输出目录（默认 out/auto_runs/<时间>）")
    parser.add_argument("--save-draft", action="store_true", help="把采集结果写成 capture/draft JSON")
    parser.add_argument("--click", nargs=2, type=float, metavar=("RX", "RY"), help="按客户区比例点击一次")
    parser.add_argument("--click-text", help="OCR 找到文本并点击")
    parser.add_argument("--press", help="发送按键名：C/B/P/F3/ESC/ENTER")
    parser.add_argument("--scroll", nargs=3, type=float, metavar=("RX", "RY", "NOTCHES"), help="滚轮，负数为向上")
    args = parser.parse_args()

    if args.list:
        print(json.dumps(window_tree(), ensure_ascii=False, indent=2))
        return 0

    window = find_game_render_window(args.window)
    _print_window(window)
    if window is None:
        return 2
    print("admin:", is_admin())

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.out) if args.out else ROOT / "out" / "auto_runs" / stamp
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.shot == "client":
        path = save_png(capture_client(window), out_dir / "client.png")
        print("saved", path)
        return 0
    if args.shot == "window":
        path = save_png(capture_window(window), out_dir / "window.png")
        print("saved", path)
        return 0
    if args.overlay:
        _overlay(window, args.mode, out_dir / f"overlay_{args.mode}.png")
        return 0
    if args.click:
        rx, ry = args.click
        print("click", click_client(window, rx, ry))
        return 0
    if args.click_text:
        from lsxy_capture.capture_win import click_text

        print("click_text", click_text(window, args.click_text, exact=True, min_score=0.45, timeout=2.0))
        return 0
    if args.press:
        keys = {"C": 0x43, "B": 0x42, "P": 0x50, "F3": 0x72, "ESC": 0x1B, "ENTER": 0x0D}
        vk = keys.get(args.press.upper())
        if vk is None:
            print("未知按键", args.press)
            return 2
        print("press", press_key(window, vk))
        return 0
    if args.scroll:
        rx, ry, notches = args.scroll
        print("scroll", scroll_client(window, rx, ry, int(abs(notches)), up=notches < 0))
        return 0

    if not args.run:
        parser.print_help()
        return 0

    captured: list[tuple] = []

    def on_capture(path, screen, result, boxes, warnings):
        captured.append((path, screen, result, boxes, warnings))
        print(f"[capture] {screen} {Path(path).name}")

    def on_status(message):
        print(f"[status] {message}")

    def on_progress(mode, current, total):
        if current == 1 or current == total:
            print(f"[progress] {mode} {current}/{total}")

    try:
        if args.run == "watch":
            runner = ScreenWatchRunner(
                window,
                out_dir,
                on_capture=on_capture,
                on_status=on_status,
            )
            manifest = runner.run()
        else:
            runner = SequenceRunner(
                window,
                out_dir,
                DEFAULT_LAYOUT,
                on_capture=on_capture,
                on_status=on_status,
                on_progress=on_progress,
            )
            if args.run == "characters":
                manifest = runner.run_characters()
            elif args.run == "souls":
                manifest = runner.run_souls()
            elif args.run == "chibos":
                manifest = runner.run_chibos()
            else:
                manifest = runner.run_gacha()
    except KeyboardInterrupt:
        print("已中断")
        return 130
    except Exception as error:  # noqa: BLE001
        print("失败:", error)
        return 1

    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    if args.save_draft:
        from lsxy_capture.ui.state import CaptureState

        state = CaptureState()
        for path, screen, result, boxes, warnings in captured:
            state.add_parsed(path, screen, result, boxes=boxes, warnings=list(warnings or []), confidence=1.0)
        draft = out_dir / "draft.json"
        state.save_draft(draft)
        capture = out_dir / "capture.json"
        capture.write_text(json.dumps(state.capture.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        print("draft:", draft)
        print("capture:", capture)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
