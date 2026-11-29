"""扫描历史截图，找出含指定 UI 文案的页面（M0 取证辅助）。

只读图片并在本机 OCR；结果写入 JSONL，便于人工核对。

    python tools/scan_screens.py --dirs D:/ap_work/out D:/ap_work/lsxy_re --out out/screen_scan.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

KEYWORDS = [
    "装备评分",
    "创号日期",
    "探索度",
    "探索等级",
    "探索记录",
    "奇波",
    "灵子",
    "昵称",
    "UID",
    "评分",
]

_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


_ENGINE = None


def _engine():
    global _ENGINE
    if _ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR

        _ENGINE = RapidOCR()
    return _ENGINE


def scan_one(args: tuple[str, int]) -> dict:
    path, max_width = args
    try:
        from PIL import Image
        import numpy as np

        image = Image.open(path).convert("RGB")
        if image.width > max_width:
            height = int(image.height * max_width / image.width)
            image = image.resize((max_width, height))
        engine = _engine()
        result, _ = engine(np.asarray(image))
        texts = [str(item[1]).strip() for item in (result or []) if str(item[1]).strip()]
        joined = " ".join(texts)
        hits = [keyword for keyword in KEYWORDS if keyword in joined]
        return {"path": path, "hits": hits, "texts": texts[:80], "error": None}
    except Exception as error:  # 单张失败继续
        return {"path": path, "hits": [], "texts": [], "error": str(error)}


def main() -> int:
    parser = argparse.ArgumentParser(description="扫描截图中的 UI 文案")
    parser.add_argument("--dirs", nargs="+", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--workers", type=int, default=max(2, (os.cpu_count() or 4) // 2))
    parser.add_argument("--max-width", type=int, default=1280)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    images: list[str] = []
    for directory in args.dirs:
        for path in Path(directory).rglob("*"):
            if path.suffix.lower() in _EXTS and path.is_file():
                images.append(str(path))
    images.sort()
    if args.limit:
        images = images[: args.limit]
    print(f"images={len(images)} workers={args.workers}", flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    hits: list[dict] = []
    with out.open("w", encoding="utf-8") as handle, ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(scan_one, (image, args.max_width)) for image in images]
        for index, future in enumerate(as_completed(futures), 1):
            result = future.result()
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
            handle.flush()
            if result["hits"]:
                hits.append(result)
                print(f"[{index}/{len(images)}] HIT {result['path']} {result['hits']}", flush=True)
            elif index % 25 == 0:
                print(f"[{index}/{len(images)}] ...", flush=True)
    print(f"done hits={len(hits)} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
