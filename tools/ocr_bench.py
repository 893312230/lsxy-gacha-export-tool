"""OCR 语料回归：真实截图 -> 解析 -> 字段断言，并输出准确率/耗时。

用法：
    python tools/ocr_bench.py                    # 默认引擎 + 区域裁剪
    python tools/ocr_bench.py --engine rapidocr  # 对比回退引擎
    python tools/ocr_bench.py --no-crops         # 关闭区域裁剪
    python tools/ocr_bench.py --json out/bench.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from lsxy_capture.ocr import ocr_image  # noqa: E402
from lsxy_capture.service import parse_boxes  # noqa: E402


def check(case: dict, parsed: dict) -> list[str]:
    expect = case.get("expect") or {}
    screen = case["screen"]
    failures: list[str] = []
    if screen == "gacha":
        records = parsed.get("records") or []
        if len(records) != expect.get("records"):
            failures.append(f"records {len(records)} != {expect.get('records')}")
        names = [record.get("itemName") for record in records]
        if expect.get("items") and names != expect["items"]:
            failures.append(f"items {names} != {expect['items']}")
        pools = {record.get("poolId") for record in records}
        expected_pool = expect.get("poolId") or expect.get("pool")
        if expected_pool and pools != {expected_pool}:
            failures.append(f"pool {pools} != {{{expected_pool}}}")
        rarities = [record.get("rarity") for record in records]
        if expect.get("rarities") and rarities != expect["rarities"]:
            failures.append(f"rarities {rarities} != {expect['rarities']}")
    elif screen == "profile":
        profile = parsed.get("profile") or {}
        if expect.get("uid") and profile.get("uid") != expect["uid"]:
            failures.append(f"uid {profile.get('uid')} != {expect['uid']}")
        if expect.get("nickname") and profile.get("nickname") != expect["nickname"]:
            failures.append(f"nickname {profile.get('nickname')} != {expect['nickname']}")
    elif screen == "bag":
        counts = parsed.get("counts") or {}
        for key, value in expect.items():
            if counts.get(key) != value:
                failures.append(f"{key} {counts.get(key)} != {value}")
    elif screen == "exploration":
        exploration = parsed.get("exploration") or {}
        regions = exploration.get("regions") or []
        if expect.get("regions") is not None and len(regions) != expect["regions"]:
            failures.append(f"regions {len(regions)} != {expect['regions']}")
        if expect.get("percent") is not None and exploration.get("percent") != expect["percent"]:
            failures.append(f"percent {exploration.get('percent')} != {expect['percent']}")
        names = [region.get("name") for region in regions]
        if expect.get("region_names") and names != expect["region_names"]:
            failures.append(f"region_names {names} != {expect['region_names']}")
    elif screen == "equipment":
        character = (parsed.get("characters") or [{}])[0]
        for key, value in expect.items():
            if character.get(key) != value:
                failures.append(f"{key} {character.get(key)} != {value}")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="OCR 语料回归")
    parser.add_argument("--corpus", default=str(ROOT / "tests" / "fixtures" / "ocr_corpus.json"))
    parser.add_argument("--engine", default=None, help="onnxocr（默认）或 rapidocr")
    parser.add_argument("--no-crops", action="store_true")
    parser.add_argument("--json", default=None)
    args = parser.parse_args()

    corpus = json.loads(Path(args.corpus).read_text(encoding="utf-8"))
    results = []
    total = 0
    passed = 0
    for case in corpus.get("screens", []):
        image = ROOT / case["image"]
        started = time.time()
        try:
            boxes = ocr_image(
                image,
                screen=case["screen"],
                engine_name=args.engine,
                use_crops=not args.no_crops,
            )
            parsed = parse_boxes(case["screen"], boxes, bag_kind=case.get("bag_kind"))
            failures = check(case, parsed)
        except Exception as error:  # noqa: BLE001
            boxes = []
            failures = [f"exception: {error}"]
        elapsed = time.time() - started
        total += 1
        if not failures:
            passed += 1
        results.append(
            {
                "image": case["image"],
                "screen": case["screen"],
                "seconds": round(elapsed, 2),
                "boxes": len(boxes),
                "ok": not failures,
                "failures": failures,
            }
        )
        mark = "OK " if not failures else "FAIL"
        print(f"[{mark}] {case['screen']:12s} {Path(case['image']).name:28s} {elapsed:5.2f}s boxes={len(boxes)}")
        for failure in failures:
            print(f"       - {failure}")

    print(f"\n{passed}/{total} 屏通过（engine={args.engine or '默认'}，crops={not args.no_crops}）")
    if args.json:
        Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
