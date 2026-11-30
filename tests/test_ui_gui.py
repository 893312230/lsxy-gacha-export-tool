from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from lsxy_capture.ui.main_window import MainWindow  # noqa: E402
from lsxy_capture.ui.settings import Settings  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def window(qtbot):
    settings = Settings(restore_draft=False, ocr_engine=os.environ.get("LSXY_TEST_OCR", "onnxocr"), windowed_capture=False)
    widget = MainWindow(settings)
    qtbot.addWidget(widget)
    widget.show()
    return widget


def test_window_pages(window):
    assert window.windowTitle() == "蓝色星原抽卡记录导出小工具"
    assert set(window.pages) == {"overview", "collect", "data", "export"}
    assert set(window.subpages) == {"profile", "equipment", "roster", "counts", "exploration", "gacha"}
    window.go_page("export")
    assert window.stack.currentWidget() is window.pages["export"]
    window.go_page("profile")
    assert window.stack.currentWidget() is window.pages["data"]


def test_windowed_capture_option_is_visible_and_off_in_tests(window):
    page = window.pages["collect"]
    assert page.windowed.text() == "窗口化采集（固定 1600×900）"
    assert page.windowed.isChecked() is False
    assert "未启用" in page.windowed_status.text()


def test_manual_profile_refreshes_ui(window):
    window.state.set_profile(uid="14598113254", nickname="非酋的眼泪")
    window.refresh_all()
    assert window.subpages["profile"].uid.text() == "14598113254"
    assert window.subpages["profile"].nickname.text() == "非酋的眼泪"
    assert "%" in window.nav_buttons["overview"].text()


def test_auto_parse_images_in_gui(window, qtbot):
    paths = [
        str(ROOT / "out" / "screens" / "m0_profile_card2.png"),
        str(ROOT / "out" / "screens" / "m0_gacha_history.png"),
        str(ROOT / "out" / "screens" / "m0_bag_souls.png"),
    ]
    if not all(Path(path).is_file() for path in paths):
        pytest.skip("需要本机采集截图（out/screens）")
    window.run_parse(paths, mode="auto")
    qtbot.waitUntil(lambda: window._task is None, timeout=180000)
    assert window.state.capture.player.uid == "14598113254"
    assert window.state.capture.player.nickname == "非酋的眼泪"
    assert window.state.capture.counts.souls == 37
    names = [record.item_name for record in window.state.capture.records]
    assert names == ["焰境之灵", "残局", "禁呪", "苍鹰图腾", "枫糖"]
    assert len(window.state.images) == 3


def test_roster_page_and_export_notices(window):
    page = window.subpages["roster"]
    state = window.state
    state.capture.counts.characters = 2
    state.capture.counts.chibos = 1
    state.capture.counts.souls = 5
    state.upsert_character(bid="108001", name="忒拉拉", level=12, skill_levels={"1": 1, "5": 10})
    state.upsert_character(bid="108002", name="璐璐卡", level=1)
    state.upsert_soul(soul_id="soul-107002-132", name="暗中观察", level=1)
    state.upsert_chibo(config_id="500023", name="苗鸡", level=7)
    window.refresh_all()

    assert page.char_table.rowCount() == 2
    assert page.char_table.item(0, 3).text() == "1/Max"
    assert page.soul_table.rowCount() == 1
    assert page.chibo_table.rowCount() == 1
    assert page.char_complete.isEnabled()
    assert "1/5" in page.soul_status.text()

    payload = state.payload()["payload"]
    assert set(payload["ownedCharacterBids"]) == {"108001", "108002"}
    assert payload["ownedChiboIds"] == ["500023"]
    # 灵子 1 < 5，但灵子按勾选确认；未勾选时不上传。
    assert "ownedSoulIds" not in payload

    state.set_collection_complete("souls", True)
    window.refresh_all()
    payload = state.payload()["payload"]
    assert payload["ownedSoulIds"] == ["soul-107002-132"]
    assert payload["soulBuildsById"] == {"soul-107002-132": {"level": 1}}

    export = window.pages["export"]
    export.build()
    assert export.json.toPlainText().strip().startswith("{")


def test_collect_page_initialization_and_sections(window):
    window.show_auto()
    assert window.stack.currentWidget() is window.pages["collect"]
    page = window.pages["collect"]
    assert list(page.section_rows) == ["profile", "characters", "souls", "chibos", "gacha", "exploration"]
    assert page.start_button.text() == "请先初始化"
    assert page.start_button.isEnabled() is False
    assert len(page.section_checks) == 6


def test_locked_section_is_not_failure_and_can_manually_edit(window):
    page = window.pages["collect"]
    page._initialized = True
    page._locked_sections = {"characters"}
    page._update_section_rows()
    row = page.section_rows["characters"]
    assert row["pill"].text() == "未解锁 · 待开启"
    assert "手动补录" in row["detail"].text()
    assert row["edit"].isEnabled() and row["recollect"].isEnabled()
    page._edit_section("characters")
    assert window.stack.currentWidget() is window.pages["data"]
    assert window.pages["data"].tabs.currentWidget() is window.subpages["equipment"]


def test_shutdown_restores_unfinished_recollect(window):
    page = window.pages["collect"]
    state = window.state
    state.upsert_soul(soul_id="soul-107002-132", name="暗中观察", level=1)
    snapshot = state.section_snapshot("souls")
    state.clear_section("souls")
    assert not state.capture.souls
    page._recollect_section = "souls"
    page._recollect_snapshot = snapshot
    page.shutdown()
    assert [soul.id for soul in state.capture.souls] == ["soul-107002-132"]


def test_export_page_has_preview_and_maintenance_tabs(window, qtbot):
    window.go_page("export")
    page = window.pages["export"]
    labels = [page.tabs.tabText(index) for index in range(page.tabs.count())]
    assert labels == ["导出设置", "结果预览", "结果维护"]
    page.show_tab("preview")
    assert page.tabs.currentIndex() == 1
    page.show_tab("maintain")
    assert page.tabs.currentIndex() == 2
