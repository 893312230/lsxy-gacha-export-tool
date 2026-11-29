"""独立词典同步脚本（不依赖安装包）。

用法::

    python tools/sync_dictionaries.py \
        --repo D:/xingyuan-gongfang \
        --wiki E:/ap_extract/wiki_site \
        --out data/dictionaries

等价于 ``lsxy-capture sync-dicts``，方便 Windows 计划任务/打包脚本调用。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lsxy_capture.dictionaries import build_from_repo, default_dict_dir, write_dictionaries  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="生成角色/奇波/灵子/装备词典与 UI 锚点")
    parser.add_argument("--repo", default=r"D:\xingyuan-gongfang")
    parser.add_argument("--wiki", default=r"E:\ap_extract\wiki_site")
    parser.add_argument("--out", default=str(default_dict_dir()))
    args = parser.parse_args()

    data = build_from_repo(Path(args.repo), Path(args.wiki))
    written = write_dictionaries(data, Path(args.out))
    for kind in ("characters", "chibos", "souls", "equipments", "anchors"):
        print(f"{kind:12s} {len(data[kind]['entries']):5d} -> {written[kind]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
