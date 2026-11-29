"""真实截图 OCR 集成测试（默认跳过，需显式开启）。

需要一张 1920x1080 的角色详情截图（含 UID 左下角与六维面板）：
    set LSXY_RUN_OCR=1
    pytest tests/test_integration_ocr.py -q

截图路径可用 LSXY_ROSTER_SHOT 覆盖。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

ROSTER = Path(os.environ.get("LSXY_ROSTER_SHOT", r"D:\ap_work\out\android\roster_00.png"))

pytestmark = pytest.mark.skipif(
    os.environ.get("LSXY_RUN_OCR") != "1" or not ROSTER.exists(),
    reason="设置 LSXY_RUN_OCR=1 并提供角色详情截图后运行",
)


def test_real_roster_ocr():
    from lsxy_capture.dictionaries import DictionarySet
    from lsxy_capture.ocr import ocr_image
    from lsxy_capture.screens.equipment import parse_equipment_page
    from lsxy_capture.screens.profile import parse_profile

    boxes = ocr_image(ROSTER)
    assert len(boxes) > 20

    profile = parse_profile(boxes)
    assert profile.uid and profile.uid.isdigit()

    result = parse_equipment_page(boxes, DictionarySet())
    assert result.character_bid, result
    assert result.character_name
    # 角色详情页不一定在装备 tab，评分可以缺失；六维至少识别出 3 项
    assert len(result.stats) >= 3
