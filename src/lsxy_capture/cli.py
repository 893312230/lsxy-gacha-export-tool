"""命令行入口：``python -m lsxy_capture ...`` / ``lsxy-capture ...``。

当前可用：
- ``sync-dicts``   从星原工坊仓库 + 解包站点生成词典；
- ``ocr-dump``     对截图跑 OCR 并保存文本框 JSON（便于离线回归）；
- ``gacha-import`` 抽卡历史截图/OCR JSON -> capture.json；
- ``build-payload`` capture.json -> 小程序导入 payload；
- ``self-test``    词典与文本锚点自检。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .dictionaries import DictionarySet, build_from_repo, default_dict_dir, write_dictionaries
from .model import Capture, GameInfo, Player, Provenance
from .normalize import summary, to_payload
from .ocr import load_boxes, ocr_image
from .pools import summarize_pools
from .screens.gacha import rows_from_pages, rows_to_records
from .session import CaptureSession


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def cmd_sync_dicts(args: argparse.Namespace) -> int:
    data = build_from_repo(Path(args.repo), Path(args.wiki) if args.wiki else None)
    written = write_dictionaries(data, Path(args.out))
    for kind in ("characters", "chibos", "souls", "equipments"):
        print(f"{kind:12s} {len(data[kind]['entries']):5d} -> {written[kind]}")
    print(f"anchors      {len(data['anchors']['entries']):5d} -> {written['anchors']}")
    return 0


def cmd_ocr_dump(args: argparse.Namespace) -> int:
    boxes = ocr_image(args.image)
    _write_json(Path(args.out), boxes)
    print(f"boxes={len(boxes)} -> {args.out}")
    return 0


def _load_pages(args: argparse.Namespace) -> list[list[dict]]:
    pages: list[list[dict]] = []
    for path in args.ocr_json or []:
        pages.append(load_boxes(path))
    for path in args.images or []:
        pages.append(ocr_image(path))
    return pages


def cmd_gacha_import(args: argparse.Namespace) -> int:
    dicts = DictionarySet(Path(args.dicts) if args.dicts else default_dict_dir())
    pages = _load_pages(args)
    if not pages:
        print("需要至少一个 --ocr-json 或 --images", file=sys.stderr)
        return 2
    rows = rows_from_pages(pages, tab_hint=args.tab, dedupe_pages=not args.keep_duplicate_pages)
    records, corrections = rows_to_records(rows, dicts)
    capture = Capture(
        game=GameInfo(platform=args.platform),
        player=Player(uid=args.uid),
        records=records,
        pools=summarize_pools(records),
        provenance=Provenance(
            source="ui-ocr",
            notes=f"gacha pages={len(pages)} rows={len(rows)}",
        ),
    )
    errors = capture.validate()
    if errors:
        print("校验失败: " + "; ".join(errors), file=sys.stderr)
        return 3
    _write_json(Path(args.out), capture.to_dict())
    print(f"pages={len(pages)} rows={len(rows)} records={len(records)} -> {args.out}")
    for raw, fixed, score in corrections:
        print(f"  纠错 {raw!r} -> {fixed!r} ({score:.0f})")
    unknown = [f"{r.item_name}({r.type_label})" for r, row in zip(records, rows) if not r.item_id]
    if unknown:
        print(f"  未匹配词典 {len(unknown)} 条: {unknown[:8]}")
    return 0


def cmd_build_payload(args: argparse.Namespace) -> int:
    data = json.loads(Path(args.capture).read_text(encoding="utf-8"))
    capture = Capture.from_dict(data)
    errors = capture.validate()
    if errors:
        print("校验失败: " + "; ".join(errors), file=sys.stderr)
        return 3
    payload = to_payload(capture)
    _write_json(Path(args.out), payload)
    for line in summary(payload):
        print(line)
    print(f"-> {args.out}")
    return 0


def cmd_self_test(args: argparse.Namespace) -> int:
    dicts = DictionarySet(Path(args.dicts) if args.dicts else default_dict_dir())
    print(f"dict dir: {dicts.dir}")
    for kind in ("characters", "chibos", "souls", "equipments"):
        print(f"  {kind:12s} {dicts.count(kind):5d}")
    print(f"  anchors      {len(dicts.anchors):5d}")
    expected = ("创号日期", "装备评分", "探索度", "探索等级", "探索记录")
    missing = [word for word in expected if not dicts.find_anchor(word)]
    if missing:
        print("缺少 UI 锚点: " + ", ".join(missing))
        return 1
    print("UI 锚点齐全: " + ", ".join(expected))
    return 0


def _apply_screen(
    session: CaptureSession,
    screen: str,
    boxes: list[dict],
    dicts: DictionarySet,
    *,
    tab: str | None = None,
    image: str | None = None,
) -> int:
    """把一屏 OCR 结果解析并合并进会话。"""
    from .screens import bag, equipment, exploration, profile

    if screen == "profile":
        result = profile.parse_profile(boxes)
        session.set_profile(result, image)
        print(json.dumps(result.__dict__, ensure_ascii=False, default=list))
    elif screen == "equipment":
        result = equipment.parse_equipment_page(boxes, dicts)
        session.upsert_character(result, image)
        print(json.dumps(result.__dict__, ensure_ascii=False))
    elif screen == "exploration":
        result = exploration.parse_exploration(boxes)
        session.set_exploration(result, image)
        print(json.dumps(result.exploration.to_dict(), ensure_ascii=False))
        if result.low_confidence:
            print("低置信: " + ", ".join(result.low_confidence))
    elif screen == "bag":
        counts = bag.parse_counts(boxes)
        session.set_counts(counts, image)
        print(json.dumps(counts, ensure_ascii=False))
    elif screen == "gacha":
        rows = rows_from_pages([boxes], tab_hint=tab)
        records, corrections = rows_to_records(rows, dicts)
        added = session.merge_gacha(records, image)
        print(f"本页 {len(rows)} 行，新增 {added} 条，累计 {len(session.capture.records)} 条")
        for raw, fixed, score in corrections:
            print(f"  纠错 {raw!r} -> {fixed!r} ({score:.0f})")
    else:
        print(f"未知界面: {screen}", file=sys.stderr)
        return 2
    session.finalize()
    errors = session.capture.validate()
    if errors:
        print("校验失败: " + "; ".join(errors), file=sys.stderr)
    return 0


def _open_session(path: str | None) -> CaptureSession:
    if path and Path(path).exists():
        return CaptureSession.load(path)
    return CaptureSession(Capture(game=GameInfo(platform="win")))


def cmd_capture_win(args: argparse.Namespace) -> int:
    """Windows 窗口截图 + 单界面解析 + 合并进会话。"""
    from .capture_win import capture_window, find_game_window, list_windows, save_png

    if args.list:
        for window in list_windows():
            print(
                f"{window.hwnd:#x} pid={window.pid:<6d} {window.width:4d}x{window.height:<4d} "
                f"[{window.class_name}] {window.title}"
            )
        return 0

    window = find_game_window(args.window)
    if window is None:
        print("未找到目标窗口；用 --list 查看，或用 --window 指定标题片段", file=sys.stderr)
        return 2
    print(f"窗口: {window.title} ({window.width}x{window.height}) pid={window.pid}")

    image = capture_window(window)
    if args.image:
        save_png(image, args.image)
        print(f"截图: {args.image}")

    if not args.screen:
        return 0

    boxes = ocr_image(image)
    print(f"OCR 文本框: {len(boxes)}")
    dicts = DictionarySet(Path(args.dicts) if args.dicts else default_dict_dir())
    session = _open_session(args.session)
    if args.uid:
        session.capture.player.uid = args.uid
    if window.title:
        session.capture.game.resolution = f"{window.width}x{window.height}"

    code = _apply_screen(session, args.screen, boxes, dicts, tab=args.tab, image=args.image)
    if args.session:
        session.save(args.session)
        print(f"会话已保存: {args.session}")
    return code


def cmd_parse_image(args: argparse.Namespace) -> int:
    """离线解析单张界面截图（M0 取证/回归用）。"""
    dicts = DictionarySet(Path(args.dicts) if args.dicts else default_dict_dir())
    boxes = load_boxes(args.ocr_json) if args.ocr_json else ocr_image(args.image)
    print(f"OCR 文本框: {len(boxes)}")
    session = _open_session(args.session)
    if args.uid:
        session.capture.player.uid = args.uid
    code = _apply_screen(session, args.screen, boxes, dicts, tab=args.tab, image=args.image)
    if args.session:
        session.save(args.session)
        print(f"会话已保存: {args.session}")
    return code


def cmd_guided(args: argparse.Namespace) -> int:
    """交互式采集：按提示打开页面，回车截图并识别（M0/M1 主流程）。"""
    from .capture_win import capture_window, find_game_window, save_png
    from .screens.gacha import POOL_MAP

    window = find_game_window(args.window)
    if window is None:
        print("未找到游戏窗口；先启动游戏，或用 --window 指定标题片段", file=sys.stderr)
        return 2
    print(f"目标窗口: {window.title} ({window.width}x{window.height})")

    dicts = DictionarySet(Path(args.dicts) if args.dicts else default_dict_dir())
    session = _open_session(args.session)
    image_dir = Path(args.image_dir)
    image_dir.mkdir(parents=True, exist_ok=True)
    counters: dict[str, int] = {}

    def capture_step(key: str, screen: str, hint: str, tab: str | None = None, repeat: bool = False) -> None:
        print(f"\n=== {hint} ===")
        print("每打开一页按一次回车采集；输入 q 结束本步：" if repeat else "回车开始采集，输入 q 跳过：")
        while True:
            try:
                answer = input("> ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if answer == "q":
                return
            counters[key] = counters.get(key, 0) + 1
            path = image_dir / f"{key}_{counters[key]:02d}.png"
            image = capture_window(window)
            save_png(image, path)
            boxes = ocr_image(image)
            print(f"[{path.name}] OCR {len(boxes)} 框")
            _apply_screen(session, screen, boxes, dicts, tab=tab, image=str(path))
            if not repeat:
                return

    capture_step("profile", "profile", "请打开「名片/个人信息」页（UID、创号日期、昵称）")
    capture_step("equipment", "equipment", "请打开「角色详情 → 装备」页（逐个角色）", repeat=True)
    capture_step("chibos", "bag", "请打开「奇波图鉴/盒子」，让拥有数量可见")
    capture_step("souls", "bag", "请打开「灵子图鉴/背包」，让拥有数量可见")
    capture_step("exploration", "exploration", "请打开「大地图/探索」页（探索度/探索等级）")
    for tab, (pool_id, _name) in POOL_MAP.items():
        capture_step(f"gacha_{pool_id}", "gacha", f"抽卡历史：{tab}（每页一张）", tab=tab, repeat=True)

    session.finalize()
    errors = session.capture.validate()
    if errors:
        print("校验提示: " + "; ".join(errors))
    if args.session:
        session.save(args.session)
        print(f"会话已保存: {args.session}")
    if args.payload:
        payload = to_payload(session.capture)
        _write_json(Path(args.payload), payload)
        print(f"导入 payload: {args.payload}")
        for line in summary(payload):
            print("  " + line)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lsxy-capture", description="蓝色星原采集核心")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sync-dicts", help="从星原工坊仓库/解包站点生成词典")
    p.add_argument("--repo", default=r"D:\xingyuan-gongfang")
    p.add_argument("--wiki", default=r"E:\ap_extract\wiki_site")
    p.add_argument("--out", default=str(default_dict_dir()))
    p.set_defaults(func=cmd_sync_dicts)

    p = sub.add_parser("ocr-dump", help="截图 OCR -> 文本框 JSON")
    p.add_argument("image")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_ocr_dump)

    p = sub.add_parser("gacha-import", help="抽卡历史截图/OCR JSON -> capture.json")
    p.add_argument("--ocr-json", nargs="*", default=[])
    p.add_argument("--images", nargs="*", default=[])
    p.add_argument("--tab", default=None, help="单 tab 截图时可指定分类，如 弦定观测")
    p.add_argument("--uid", required=True)
    p.add_argument("--platform", default="win", choices=["win", "android", "ios"])
    p.add_argument("--dicts", default=None)
    p.add_argument("--keep-duplicate-pages", action="store_true")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_gacha_import)

    p = sub.add_parser("build-payload", help="capture.json -> 小程序导入 payload")
    p.add_argument("capture")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_build_payload)

    p = sub.add_parser("self-test", help="词典/锚点自检")
    p.add_argument("--dicts", default=None)
    p.set_defaults(func=cmd_self_test)

    p = sub.add_parser("capture-win", help="Windows 窗口截图 + 单界面解析（M0/M1）")
    p.add_argument("--list", action="store_true", help="列出可见窗口")
    p.add_argument("--window", default=None, help="窗口标题片段，默认匹配蓝色星原")
    p.add_argument(
        "--screen",
        default=None,
        choices=["profile", "equipment", "exploration", "bag", "gacha"],
        help="当前界面类型；省略则只截图",
    )
    p.add_argument("--tab", default=None, help="抽卡页单 tab 时指定分类")
    p.add_argument("--uid", default=None, help="OCR 失败时手动指定 UID")
    p.add_argument("--image", default=None, help="截图保存路径")
    p.add_argument("--session", default=None, help="capture.json 路径（跨截图累积）")
    p.add_argument("--dicts", default=None)
    p.set_defaults(func=cmd_capture_win)

    p = sub.add_parser("parse-image", help="离线解析单张界面截图（或已有 OCR JSON）")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--image", default=None)
    source.add_argument("--ocr-json", default=None)
    p.add_argument(
        "--screen",
        required=True,
        choices=["profile", "equipment", "exploration", "bag", "gacha"],
    )
    p.add_argument("--tab", default=None)
    p.add_argument("--uid", default=None)
    p.add_argument("--session", default=None)
    p.add_argument("--dicts", default=None)
    p.set_defaults(func=cmd_parse_image)

    p = sub.add_parser("guided", help="交互式逐屏采集（回车截图，q 结束）")
    p.add_argument("--window", default=None)
    p.add_argument("--session", default=r"out\capture.json")
    p.add_argument("--payload", default=r"out\payload.json")
    p.add_argument("--image-dir", default=r"out\screens")
    p.add_argument("--dicts", default=None)
    p.set_defaults(func=cmd_guided)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    # Windows 控制台默认 GBK，窗口标题/OCR 文本可能含不可编码字符（如零宽空格）。
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
