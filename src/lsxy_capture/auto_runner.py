"""自动翻阅执行器：角色+装备 / 灵子 / 奇波。

设计原则：
- 只截屏 + 普通鼠标点击/滚轮，不读内存、不注入、不碰协议；
- 点击统一用客户区相对坐标（``capture_win.click_client``），避免标题栏偏移；
- 每一步用 OCR 锚点校验，固定 sleep 只作为兜底；
- 所有点击先过安全区（``LayoutProfile.in_safe_zone``），绝不点到底部危险按钮；
- 支持滚动/切屋翻页，按 BID/ID 去重，连续无新增即停。

GUI（``ui/auto_dialog.py`` / ``ui/collect_page.py``）和命令行 probe 共用本模块。
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import __version__
from .auto import (
    CHIBO_COLUMNS,
    CHIBO_ROWS,
    DEFAULT_LAYOUT,
    LayoutProfile,
    frame_signature,
    signature_diff,
)
from .capture_win import (
    WindowInfo,
    capture_window,
    click_client,
    click_text,
    is_admin,
    press_key,
    save_png,
    scroll_client,
)
from .ocr import ocr_image
from .game_session import (
    IN_GAME,
    LOGIN,
    MENU,
    PHASE_LABELS,
    SUBPAGE,
    FeatureLocked,
    detect_phase,
    enter_game,
    is_locked,
)
from .screens.detect import detect_bag_kind, detect_screen
from .service import ImageResult, parse_image

HOUSE_RE = re.compile(r"(\d{1,2})\s*奇波小屋")
SECTION_ORDER = ("profile", "characters", "souls", "chibos", "gacha", "exploration")
SECTION_LABELS = {
    "profile": "玩家名片",
    "characters": "角色 + 装备",
    "souls": "灵子",
    "chibos": "奇波",
    "gacha": "抽卡历史",
    "exploration": "探索",
}
ANCHOR_CHARACTER = ("临阶度", "BATTLE SKILL")
ANCHOR_EQUIPMENT = ("一键装备",)
ANCHOR_CHIBO = ("奇波小屋",)
ANCHOR_SOULS = ("灵子分解", "库存")
GACHA_TABS = ("弦定观测", "羁点观测", "新手观测", "角色常驻", "灵子常驻")
VK_ESC = 0x1B
VK_C = 0x43
VK_P = 0x50
VK_F3 = 0x72
VK_M = 0x4D


@dataclass
class RunItem:
    kind: str
    key: str
    name: str
    screenshot: str
    level: int | None = None
    weapon: int | None = None
    armor: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "key": self.key,
            "name": self.name,
            "level": self.level,
            "weapon": self.weapon,
            "armor": self.armor,
            "screenshot": self.screenshot,
            **({"extra": self.extra} if self.extra else {}),
        }


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]


def _texts(boxes: list[dict[str, Any]]) -> str:
    return "\n".join(str(box.get("text") or "") for box in boxes)


def _has_anchor(boxes: list[dict[str, Any]], anchors: tuple[str, ...]) -> bool:
    joined = _texts(boxes)
    return any(anchor in joined for anchor in anchors)


def _norm_house(label: str | None) -> str:
    if not label:
        return ""
    match = HOUSE_RE.search(label)
    return match.group(1) if match else label.strip()


class SequenceRunner:
    """同步执行器；GUI 放到 QThreadPool，probe 直接调用。"""

    def __init__(
        self,
        window: WindowInfo,
        out_dir: str | Path,
        layout: LayoutProfile = DEFAULT_LAYOUT,
        *,
        stop_event: threading.Event | None = None,
        pause_event: threading.Event | None = None,
        on_capture: Callable[[str, str, dict[str, Any], list[dict[str, Any]], list[str]], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_progress: Callable[[str, int, int], None] | None = None,
        on_section_status: Callable[[str, str], None] | None = None,
    ) -> None:
        self.window = window
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.layout = layout
        self.stop_event = stop_event or threading.Event()
        self.pause_event = pause_event or threading.Event()
        self.on_capture = on_capture or (lambda *args: None)
        self.on_status = on_status or (lambda message: None)
        self.on_progress = on_progress or (lambda *args: None)
        self.on_section_status = on_section_status or (lambda _section, _status: None)
        self.count = 0
        self.warnings: list[str] = []
        self.items: list[RunItem] = []
        self.started_at = datetime.now().isoformat(timespec="seconds")
        self._last_signature: bytes | None = None
        self._text_points: dict[str, tuple[float, float]] = {}

    # ---- 基础 ----
    def _check(self) -> bool:
        while self.pause_event.is_set() and not self.stop_event.is_set():
            time.sleep(0.1)
        return not self.stop_event.is_set()

    def _sleep(self, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if not self._check():
                return False
            time.sleep(0.05)
        return True

    def _status(self, message: str) -> None:
        self.on_status(message)

    def _warn(self, message: str) -> None:
        self.warnings.append(message)
        self._status("! " + message)

    def _shot(self, tag: str) -> tuple[np.ndarray, Path]:
        image = capture_window(self.window)
        path = save_png(image, self.out_dir / f"{tag}_{_stamp()}.png")
        self._last_signature = frame_signature(image)
        return image, path

    def _parse(self, path: Path, screen: str, *, bag_kind: str | None = None, character_name: str | None = None) -> ImageResult:
        return parse_image(path, screen, bag_kind=bag_kind, character_name=character_name)

    def _emit(self, item: ImageResult, *, kind: str, key: str, name: str, **extra: Any) -> None:
        if not item.screen:
            return
        self.count += 1
        self.items.append(
            RunItem(
                kind=kind,
                key=key,
                name=name,
                screenshot=item.path,
                level=extra.pop("level", None),
                weapon=extra.pop("weapon", None),
                armor=extra.pop("armor", None),
                extra=extra,
            )
        )
        self.on_capture(
            item.path,
            item.screen,
            item.result or {},
            list(item.boxes or []),
            list(item.warnings or []),
        )

    def _safe_click(self, mode: str, point: tuple[float, float], label: str = "") -> bool:
        if not self.layout.in_safe_zone(mode, point):
            self._warn(f"{label or mode} 点击点越界，已跳过：{point[0]:.3f},{point[1]:.3f}")
            return False
        if not click_client(self.window, point[0], point[1]):
            self._warn(f"{label or mode} 点击失败")
            return False
        return True

    # ---- 起始校验 ----
    def _check_resolution(self) -> None:
        width, height = self.window.client_width, self.window.client_height
        if height <= 0:
            return
        aspect = width / height
        # 游戏 HUD 按高度缩放、保持 16:9；比例坐标在 1600×900 / 1920×1080 / 2560×1440 下通用。
        # 只有非 16:9（被拉伸/加黑边）或未知 UI 缩放时才提示校准。
        if abs(aspect - 16 / 9) > 0.02:
            self._warn(
                f"当前客户区 {width}×{height}（{aspect:.3f}，非 16:9）；"
                "HUD 可能留黑边/被拉伸，建议窗口化 16:9 或先运行 tools/auto_probe.py --overlay 校准。"
            )

    def _start_screen(self, mode: str) -> tuple[bool, str]:
        _image, path = self._shot("anchor")
        boxes = ocr_image(path)
        screen, confidence, _scores = detect_screen(boxes)
        joined = _texts(boxes)
        if mode == "characters":
            if screen == "character" or _has_anchor(boxes, ANCHOR_CHARACTER):
                return True, ""
            if screen == "equipment" or _has_anchor(boxes, ANCHOR_EQUIPMENT):
                # 已在装备页，先点回详情。
                if self._click_tab(self.layout.detail_tab, "详情", ANCHOR_CHARACTER):
                    return True, ""
            return False, f"当前不是角色详情页（识别为 {screen or '未知'}，置信度 {confidence:.2f}）。请先打开角色页并停在任一角色详情。"
        if mode == "souls":
            kind = detect_bag_kind(boxes)
            if (screen == "bag" and kind == "souls") or ("灵子分解" in joined) or ("库存" in joined and "灵子" in joined):
                return True, ""
            return False, f"当前不是灵子背包（识别为 {screen or '未知'}，页签 {kind or '未知'}）。请打开背包 → 灵子，并让右上角显示库存。"
        if mode == "chibos":
            if screen == "chibos" or _has_anchor(boxes, ANCHOR_CHIBO):
                return True, ""
            return False, f"当前不是奇波小屋（识别为 {screen or '未知'}）。请按 P 打开奇波小屋，停在 01 号小屋。"
        if mode == "gacha":
            if screen == "gacha" or _has_anchor(boxes, ("历史记录", "卡池名称", "抽卡时间")):
                return True, ""
            return False, f"当前不是抽卡历史（识别为 {screen or '未知'}）。请打开 观测(F3) → 概率说明 → 历史记录，并停在任一卡池第一页。"
        return False, f"未知模式 {mode}"

    def _click_and_wait_change(
        self,
        mode: str,
        point: tuple[float, float],
        label: str,
        *,
        timeout: float = 4.0,
        threshold: float = 0.6,
    ) -> bool:
        """点击后等画面真正变化，避免 OCR 读到上一页（角色切换动画有延迟）。"""
        _image, _path = self._shot("click_before")
        before = frame_signature(_image)
        if not self._safe_click(mode, point, label):
            return False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self._check():
                return False
            image, _path = self._shot("click_after")
            if signature_diff(before, frame_signature(image)) >= threshold:
                return True
            if not self._sleep(0.25):
                return False
        return False

    def _locate_text(
        self,
        text: str,
        *,
        region: tuple[float, float, float, float] | None = None,
        contains: bool = False,
    ) -> tuple[float, float] | None:
        """OCR 找文本中心，返回客户区相对坐标；region 用于限定底栏 tab 区域。"""
        image = capture_window(self.window)
        boxes = ocr_image(image)
        offset_x = self.window.client_rect[0] - self.window.rect[0]
        offset_y = self.window.client_rect[1] - self.window.rect[1]
        width, height = self.window.client_width, self.window.client_height
        if width <= 0 or height <= 0:
            return None
        candidates: list[tuple[float, float, dict]] = []
        for box in boxes:
            content = str(box.get("text") or "").strip()
            if (text not in content if contains else content != text) or (box.get("score") or 0) < 0.45:
                continue
            x = (box["x"] + box["w"] / 2 - offset_x) / width
            y = (box["y"] + box["h"] / 2 - offset_y) / height
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                continue
            if region is not None:
                left, top, right, bottom = region
                if not (left <= x <= right and top <= y <= bottom):
                    continue
            candidates.append((x, y, box))
        if not candidates:
            return None
        best = max(candidates, key=lambda item: item[2].get("score") or 0)
        return best[0], best[1]

    def _click_tab(self, point: tuple[float, float], text: str, anchor: tuple[str, ...], timeout: float = 4.0, wait: bool = True) -> bool:
        # 优先用 OCR 文本锚点：不同分辨率/全屏下底栏 tab 是固定像素，比例会漂移。
        tab_region = (0.0, 0.90, 0.45, 1.0)
        cached = self._text_points.get(text)
        if cached is not None:
            left, top, right, bottom = tab_region
            if not (left <= cached[0] <= right and top <= cached[1] <= bottom):
                cached = None
        if cached is None:
            cached = self._locate_text(text, region=tab_region)
            if cached is not None:
                self._text_points[text] = cached
        if cached is not None and self._safe_click("characters", cached, text):
            if not wait or self._wait_anchor(anchor, timeout):
                return True
        # 文本没找到或点击没生效时，用校准比例的坐标兜底。
        self._safe_click("characters", point, text)
        if not wait:
            return True
        if self._wait_anchor(anchor, timeout):
            return True
        return False

    def _wait_anchor(self, anchor: tuple[str, ...], timeout: float = 4.0, interval: float = 0.45) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self._check():
                return False
            _image, path = self._shot("wait")
            boxes = ocr_image(path)
            if _has_anchor(boxes, anchor):
                return True
            if not self._sleep(interval):
                return False
        return False

    def _wait_character(self, avoid_key: str | None, timeout: float = 6.0) -> ImageResult | None:
        deadline = time.monotonic() + timeout
        last_key: str | None = None
        last_item: ImageResult | None = None
        last_at = 0.0
        while time.monotonic() < deadline:
            if not self._check():
                return None
            _image, path = self._shot("character")
            item = self._parse(path, "character")
            rows = item.result.get("characters") or []
            if rows:
                row = rows[0]
                key = str(row.get("bid") or row.get("name") or "")
                if key and key != avoid_key:
                    # 切换角色有淡出/淡入，必须连续两次读到同一个名字才算稳定。
                    now = time.monotonic()
                    if key == last_key and now - last_at >= 0.35:
                        return item
                    last_key = key
                    last_item = item
                    last_at = now
                else:
                    last_key = None
                    last_item = None
            if not self._sleep(0.35):
                return None
        return last_item if last_key and last_key != avoid_key else None

    def _wait_equipment(self, character_name: str | None, timeout: float = 5.5) -> ImageResult | None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self._check():
                return None
            _image, path = self._shot("equipment")
            item = self._parse(path, "equipment", character_name=character_name)
            if _has_anchor(item.boxes, ANCHOR_EQUIPMENT):
                return item
            if not self._sleep(0.4):
                return None
        return None

    # ---- 角色 + 装备 ----
    def run_characters(self) -> dict[str, Any]:
        self._check_resolution()
        ok, error = self._start_screen("characters")
        if not ok:
            raise RuntimeError(error)
        if not is_admin():
            self._warn("当前不是管理员；若点击无效，请以管理员身份运行工具。")
        # 先滚到左栏顶部，避免上次停在中间。
        scroll_client(self.window, 0.055, 0.45, 8, up=True)
        self._sleep(0.8)
        # 预检：切到装备页，确认点击能生效。
        if not self._click_tab(self.layout.equip_tab, "装备", ANCHOR_EQUIPMENT):
            raise RuntimeError(
                "点击没有生效：请确认游戏与工具都以管理员身份运行（UIPI 会拦截普通权限点击）。"
            )
        self._click_tab(self.layout.detail_tab, "详情", ANCHOR_CHARACTER)
        self._status("已确认点击生效，开始逐个翻阅角色。")

        seen: set[str] = set()
        seen_bids: set[str] = set()
        no_new_pages = 0
        total_pages = 6
        previous_page_first: str | None = None
        protagonist_name: str | None = None
        for page in range(total_pages):
            if not self._check():
                break
            page_added = 0
            page_first_key: str | None = None
            previous_key: str | None = None
            for index, point in enumerate(self.layout.avatars):
                if not self._check():
                    break
                label = f"角色 {page * len(self.layout.avatars) + index + 1}"
                self.on_progress("characters", index + 1, len(self.layout.avatars))
                changed = self._click_and_wait_change("characters", point, label)
                if not changed:
                    # 该头像可能本来就被选中；再点一次并给动画更多时间。
                    self._safe_click("characters", point, label)
                    if not self._sleep(0.9):
                        break
                # 淡入淡出期间 OCR 可能读到上一页的残影，先等动画稳定。
                if not self._sleep(0.55):
                    break
                detail = self._wait_character(previous_key)
                if detail is None:
                    # 再点一次，容忍一次漏点/动画。
                    self._safe_click("characters", point, label)
                    detail = self._wait_character(previous_key, timeout=3.0)
                if detail is None:
                    self._status(f"{label} 未进入角色详情，跳过。")
                    continue
                row = (detail.result.get("characters") or [{}])[0]
                name = str(row.get("name") or "未识别")
                bid = str(row.get("bid") or "")
                if page == 0 and index == 0 and not bid:
                    # 左栏第一位固定是主角，OCR 识别的是自定义名字。
                    bid = "199001"
                    protagonist_name = name
                    row["bid"] = bid
                elif not bid and protagonist_name and name == protagonist_name:
                    # 后续页再次点到主角时，OCR 仍然读自定义名字；按主角 BID 归档。
                    bid = "199001"
                    row["bid"] = bid
                key = bid or name
                previous_key = key
                if index == 0:
                    page_first_key = key
                    if page > 0 and previous_page_first and key == previous_page_first:
                        self._status("角色左栏没有滚动（首个角色未变），结束。")
                        break
                if key in seen:
                    self._status(f"{label}：{name} 已采集，跳过重复")
                    continue
                seen.add(key)
                if bid:
                    if bid not in seen_bids:
                        seen_bids.add(bid)
                        page_added += 1
                elif page == 0 and index == 0:
                    page_added += 1
                self._emit(
                    detail,
                    kind="character",
                    key=key,
                    name=name,
                    level=row.get("level"),
                    extra={"bid": bid},
                )
                self._status(f"{label}：{name} Lv.{row.get('level') or '?'}")

                # 装备页
                # 不在这里等锚点：_wait_equipment 会抓图并校验「一键装备」，少做一次整页 OCR。
                if self._click_tab(self.layout.equip_tab, "装备", ANCHOR_EQUIPMENT, wait=False):
                    equipment = self._wait_equipment(name)
                    if equipment is not None:
                        rows = equipment.result.get("characters") or []
                        weapon = rows[0].get("weapon") if rows else None
                        armor = rows[0].get("armor") if rows else None
                        if weapon is None and armor is None:
                            self._status(f"{name} 没有已装备的武器/防具，跳过")
                        else:
                            if rows:
                                if not rows[0].get("bid") and bid:
                                    rows[0]["bid"] = bid
                                if not rows[0].get("name") and name:
                                    rows[0]["name"] = name
                            self._emit(
                                equipment,
                                kind="equipment",
                                key=bid or name,
                                name=name,
                                weapon=weapon,
                                armor=armor,
                            )
                    else:
                        self._warn(f"{name} 的装备页未在超时内加载。")
                else:
                    self._warn(f"{name} 的装备 tab 点击失败。")
                self._click_tab(self.layout.detail_tab, "详情", ANCHOR_CHARACTER)
                if not self._sleep(0.15):
                    break

            if page_first_key and previous_page_first and page_first_key == previous_page_first:
                self._status("角色左栏没有滚动（首个头像未变），结束。")
                break
            previous_page_first = page_first_key
            if page_added == 0:
                self._status("角色左栏已到底，结束。")
                break
            # 滚动左栏，继续下一页。
            _image, before_path = self._shot("characters_scroll_before")
            before = frame_signature(_image)
            scroll_client(self.window, 0.055, 0.45, 3, up=False)
            if not self._sleep(0.9):
                break
            _image2, _after_path = self._shot("characters_scroll_after")
            after = frame_signature(_image2)
            if signature_diff(before, after) < 0.35:
                self._status("角色左栏已到底，结束。")
                break
        self._status(f"角色列表翻阅结束：{len([i for i in self.items if i.kind == 'character'])} 名角色。")
        return self._finish("characters")

    def _wait_panel(self, screen: str, timeout: float = 2.0, interval: float = 0.3) -> ImageResult | None:
        """右侧面板选中项切换有动画；连续两次读到同一项才算稳定。"""
        deadline = time.monotonic() + timeout
        last_key: str | None = None
        last_item: ImageResult | None = None
        last_at = 0.0
        while time.monotonic() < deadline:
            if not self._check():
                return None
            _image, path = self._shot(screen)
            item = self._parse(path, screen)
            rows = (item.result.get("souls") if screen == "souls" else item.result.get("chibos")) or []
            if rows:
                row = rows[0]
                key = str(row.get("id") or row.get("configId") or row.get("name") or "")
                if key:
                    now = time.monotonic()
                    if key == last_key and now - last_at >= 0.25:
                        return item
                    last_key = key
                    last_item = item
                    last_at = now
            if not self._sleep(interval):
                return None
        return last_item

    # ---- 灵子 ----
    def run_souls(self) -> dict[str, Any]:
        self._check_resolution()
        ok, error = self._start_screen("souls")
        if not ok:
            raise RuntimeError(error)
        # 首帧用整页解析一次，拿到「库存 37」与当前选中灵子；之后只裁右侧面板，快很多。
        _image, anchor_path = self._shot("souls_anchor")
        anchor = self._parse(anchor_path, "bag", bag_kind="souls")
        if anchor.result.get("counts") or anchor.result.get("souls"):
            self.on_capture(anchor.path, "bag", anchor.result or {}, list(anchor.boxes or []), list(anchor.warnings or []))
        self._status("检测到灵子背包，开始逐格点击。")
        seen: dict[str, RunItem] = {}
        empty_streak = 0
        no_new_pages = 0
        points = self.layout.soul_grid
        for page in range(4):
            if not self._check():
                break
            page_added = 0
            for index, point in enumerate(points):
                if not self._check():
                    break
                self.on_progress("souls", index + 1, len(points))
                if not self._safe_click("souls", point, f"灵子格 {index + 1}"):
                    continue
                item = self._wait_panel("souls")
                if item is None:
                    empty_streak += 1
                    if empty_streak >= 10 and seen:
                        self._status("连续空格，灵子格已扫描完。")
                        break
                    continue
                rows = item.result.get("souls") or []
                if not rows:
                    empty_streak += 1
                else:
                    soul = rows[0]
                    key = str(soul.get("id") or soul.get("name") or "")
                    if key and key not in seen:
                        empty_streak = 0
                        page_added += 1
                        record = RunItem(
                            kind="soul",
                            key=key,
                            name=str(soul.get("name") or key),
                            screenshot=item.path,
                            level=soul.get("level"),
                            extra={"id": soul.get("id") or ""},
                        )
                        seen[key] = record
                        self.items.append(record)
                        self.count += 1
                        self.on_capture(item.path, item.screen or "souls", item.result or {}, list(item.boxes or []), list(item.warnings or []))
                        self._status(f"灵子 {len(seen)}：{record.name} Lv.{record.level or '?'}")
                    else:
                        empty_streak += 1
                if empty_streak >= 10 and seen:
                    self._status("连续空格，灵子格已扫描完。")
                    break
            if empty_streak >= 10 and seen:
                break
            if page_added == 0:
                self._status("灵子网格已到底，结束。")
                break
            _image, _path = self._shot("souls_scroll_before")
            before = frame_signature(_image)
            scroll_client(self.window, 0.40, 0.45, 3, up=False)
            if not self._sleep(0.7):
                break
            _image2, _path2 = self._shot("souls_scroll_after")
            after = frame_signature(_image2)
            if signature_diff(before, after) < 0.35:
                self._status("灵子网格已到底，结束。")
                break
            empty_streak = 0
        self._status(f"灵子翻阅结束：{len(seen)} 种。")
        return self._finish("souls")

    # ---- 奇波 ----
    def _house_label(self) -> str:
        _image, path = self._shot("house")
        boxes = ocr_image(path)
        for box in boxes:
            text = str(box.get("text") or "")
            if HOUSE_RE.search(text):
                return _norm_house(text)
        return ""

    def run_chibos(self) -> dict[str, Any]:
        self._check_resolution()
        ok, error = self._start_screen("chibos")
        if not ok:
            raise RuntimeError(error)
        self._status("检测到奇波小屋，开始逐格点击（6×4，只点列表区）。")
        seen: dict[str, RunItem] = {}
        houses: list[str] = []
        no_new_pages = 0
        for page in range(5):
            if not self._check():
                break
            house = self._house_label()
            if house and house in houses:
                self._status(f"已回到 {house} 号小屋，结束。")
                break
            if house:
                houses.append(house)
            page_added = 0
            repeat_streak = 0
            for index, point in enumerate(self.layout.chibo_grid):
                if not self._check():
                    break
                self.on_progress("chibos", index + 1, len(self.layout.chibo_grid))
                if not self._safe_click("chibos", point, f"奇波格 {index + 1}"):
                    continue
                item = self._wait_panel("chibos")
                if item is None:
                    repeat_streak += 1
                    if repeat_streak >= 8 and seen:
                        self._status("连续空格，当前小屋已扫描完。")
                        break
                    continue
                rows = item.result.get("chibos") or []
                if rows:
                    chibo = rows[0]
                    key = str(chibo.get("configId") or chibo.get("name") or "")
                    if key and key not in seen:
                        repeat_streak = 0
                        page_added += 1
                        record = RunItem(
                            kind="chibo",
                            key=key,
                            name=str(chibo.get("name") or key),
                            screenshot=item.path,
                            level=chibo.get("level"),
                            extra={"configId": chibo.get("configId") or ""},
                        )
                        seen[key] = record
                        self.items.append(record)
                        self.count += 1
                        self.on_capture(item.path, item.screen or "chibos", item.result or {}, list(item.boxes or []), list(item.warnings or []))
                        self._status(f"奇波 {len(seen)}：{record.name} Lv.{record.level or '?'}")
                    else:
                        repeat_streak += 1
                else:
                    repeat_streak += 1
                if repeat_streak >= 12 and seen:
                    self._status("连续重复/空格，当前小屋已扫描完。")
                    break
            if page_added == 0:
                no_new_pages += 1
            else:
                no_new_pages = 0
            if no_new_pages >= 2:
                self._status("连续两间小屋没有新奇波，结束。")
                break
            # 切下一间小屋；屋号不变则停。
            previous = house
            self._safe_click("chibos", self.layout.chibo_next, "下一间小屋")
            if not self._sleep(1.1):
                break
            new_house = self._house_label()
            if previous and new_house == previous:
                self._status("没有下一间小屋，结束。")
                break
        self._status(f"奇波翻阅结束：{len(seen)} 只。")
        return self._finish("chibos")

    # ---- 抽卡历史 ----
    def _rewind_gacha(self) -> None:
        # 每个卡池先连点上一页，确保从第一页开始；已在第一页时点击无副作用。
        for _ in range(10):
            if not self._check():
                return
            self._safe_click("gacha", self.layout.gacha_prev, "上一页")
            if not self._sleep(0.22):
                return
        self._sleep(0.5)

    def run_gacha(self) -> dict[str, Any]:
        self._check_resolution()
        ok, error = self._start_screen("gacha")
        if not ok:
            raise RuntimeError(error)
        self._status("检测到抽卡历史，开始逐卡池、逐页采集。")
        total_pages = 0
        for tab_index, tab in enumerate(GACHA_TABS):
            if not self._check():
                break
            self._rewind_gacha()
            clicked = click_text(self.window, tab, exact=True, min_score=0.45, timeout=1.2)
            if not clicked and tab_index < len(self.layout.gacha_tabs):
                self._safe_click("gacha", self.layout.gacha_tabs[tab_index], tab)
            if not self._sleep(1.0):
                break
            self._status(f"卡池「{tab}」：开始逐页采集")
            seen: set[tuple] = set()
            pages = 0
            while pages < 30:
                if not self._check():
                    break
                _image, path = self._shot("gacha")
                item = self._parse(path, "gacha")
                records = item.result.get("records") or []
                if not records:
                    self._status(f"卡池「{tab}」本页没有记录，跳过。")
                    break
                signature = tuple(
                    sorted(
                        (
                            str(record.get("gachaTime") or ""),
                            str(record.get("itemId") or ""),
                            str(record.get("itemName") or ""),
                            int(record.get("rarity") or 0),
                        )
                        for record in records
                    )
                )
                if signature in seen:
                    self._status(f"卡池「{tab}」页面内容重复（已到最后一页）。")
                    break
                seen.add(signature)
                pages += 1
                total_pages += 1
                self._emit(
                    item,
                    kind="gacha",
                    key=f"{tab}-p{pages}",
                    name=f"{len(records)} 条",
                    extra={"pool": tab, "page": pages, "records": len(records)},
                )
                self._status(f"「{tab}」第 {pages} 页：{len(records)} 条")
                if pages >= 30:
                    self._warn(f"卡池「{tab}」达到 30 页上限。")
                    break
                if not self._safe_click("gacha", self.layout.gacha_next, "下一页"):
                    break
                if not self._sleep(0.9):
                    break
            self._status(f"卡池「{tab}」结束：{pages} 页。")
        self._status(f"抽卡历史翻阅结束：{len(GACHA_TABS)} 个卡池 / {total_pages} 页。")
        return self._finish("gacha")

    # ---- 全自动串场 ----
    def _nav_texts(self, tag: str) -> tuple[set[str], Path]:
        _image, path = self._shot(tag)
        return {str(box.get("text") or "").strip() for box in ocr_image(path)}, path

    def _wait_text(self, text: str, timeout: float = 6.0, interval: float = 0.45) -> tuple[bool, Path | None]:
        deadline = time.monotonic() + timeout
        last_path: Path | None = None
        while time.monotonic() < deadline:
            texts, last_path = self._nav_texts("nav_wait")
            if any(text in item for item in texts):
                return True, last_path
            if not self._sleep(interval):
                break
        return False, last_path

    def _ensure_in_game(self) -> bool:
        """识别当前界面；登录/加载/提示页自动推进到游戏内。"""
        _image, path = self._shot("session")
        boxes = ocr_image(path)
        phase = detect_phase(boxes)
        if phase in (IN_GAME, MENU, SUBPAGE):
            return True
        self._status(f"当前界面：{PHASE_LABELS.get(phase, '未知')}，尝试自动进入游戏")
        if enter_game(self.window, stop_event=self.stop_event, on_status=self._status):
            return True
        self._warn(f"未能从「{PHASE_LABELS.get(phase, '未知界面')}」进入游戏")
        return False

    def _ensure_main(self, attempts: int = 8) -> bool:
        """把界面退回游戏主界面（有 UID/Tab、没有菜单的背包/商城）。"""
        for _ in range(attempts):
            if not self._check():
                return False
            texts, _path = self._nav_texts("nav_main")
            joined = "\n".join(texts)
            if "是否要进入家园" in joined:
                point = self._locate_text("取消", contains=True)
                click_client(self.window, point[0], point[1]) if point else click_client(self.window, 0.5, 0.61)
                if not self._sleep(0.8):
                    return False
                continue
            if "背包" in joined and "商城" in joined:
                press_key(self.window, VK_ESC)
                if not self._sleep(0.7):
                    return False
                continue
            if "UID" in joined and ("Tab" in joined or "Esc" in joined):
                return True
            if any(word in joined for word in ("来自星海", "今日份", "的礼赠")):
                click_client(self.window, 0.985, 0.03)
            # 子页面不会响应 ESC 关闭，优先点右上角 X；抽卡历史弹窗的 X 在右中。
            elif "概率说明" in joined or "历史记录" in joined:
                click_client(self.window, 0.87, 0.25)
            elif "冒险地图" in joined:
                press_key(self.window, VK_ESC)
            elif any(word in joined for word in ("临阶度", "BATTLE SKILL", "奇波小屋", "总评", "观测详情")):
                click_client(self.window, 0.985, 0.03)
            else:
                press_key(self.window, VK_ESC)
            if not self._sleep(0.8):
                return False
        return False

    def _ensure_menu(self, attempts: int = 5) -> bool:
        for _ in range(attempts):
            if not self._check():
                return False
            texts, _path = self._nav_texts("nav_menu")
            joined = "\n".join(texts)
            # OCR 常读成「·背包·」，按子串判断，避免精确 token 失败。
            if "背包" in joined and "商城" in joined:
                return True
            press_key(self.window, VK_ESC)
            if not self._sleep(0.7):
                return False
        return False

    def _click_exact(
        self,
        text: str,
        region: tuple[float, float, float, float],
        wait: str | None = None,
        timeout: float = 6.0,
        fallback: tuple[float, float] | None = None,
    ) -> bool:
        deadline = time.monotonic() + timeout
        point = None
        while time.monotonic() < deadline:
            point = self._locate_text(text, region=region, contains=True)
            if point is not None:
                break
            if not self._sleep(0.35):
                return False
        if point is None and fallback is not None:
            self._warn(f"OCR 未找到「{text}」，使用校准坐标")
            point = fallback
        if point is None:
            self._warn(f"未找到「{text}」，跳过")
            return False
        self._status(f"全自动：点击「{text}」")
        click_client(self.window, point[0], point[1])
        if wait is None:
            return self._sleep(0.8)
        ok, _path = self._wait_text(wait, timeout)
        return ok

    def _capture_profile(self) -> None:
        if not self._ensure_menu():
            raise RuntimeError("无法打开菜单")
        texts, path = self._nav_texts("all_profile")
        if not path:
            return
        item = self._parse(path, "profile")
        warnings = [warning for warning in item.warnings if warning != "player.createdAt"]
        self.on_capture(path, "profile", item.result or {}, list(item.boxes or []), warnings)
        self.count += 1
        self._status("全自动：玩家名片已采集（创号日期不采集）")

    def _assert_unlocked(self, section: str) -> None:
        _image, path = self._shot("locked")
        boxes = ocr_image(path)
        if is_locked(boxes):
            raise FeatureLocked(section, f"{SECTION_LABELS.get(section, section)}功能尚未解锁")

    def _fail_or_locked(self, section: str, message: str) -> None:
        _image, path = self._shot("locked")
        if is_locked(ocr_image(path)):
            raise FeatureLocked(section, f"{SECTION_LABELS.get(section, section)}功能尚未解锁")
        raise RuntimeError(message)

    def _open_characters(self) -> None:
        if not self._ensure_in_game():
            raise RuntimeError("无法进入游戏")
        if not self._ensure_main():
            raise RuntimeError("无法回到游戏主界面")
        self._status("全自动：打开角色页")
        press_key(self.window, VK_C)
        if not self._wait_anchor(ANCHOR_CHARACTER, timeout=8.0):
            self._fail_or_locked("characters", "未能打开角色详情页")
        self._assert_unlocked("characters")
        self.run_characters()

    def _open_souls(self) -> None:
        if not self._ensure_in_game():
            raise RuntimeError("无法进入游戏")
        if not self._ensure_menu():
            raise RuntimeError("无法打开游戏菜单")
        if not self._click_exact("背包", (0.20, 0.84, 0.70, 1.0), "灵子", fallback=(0.39, 0.93)):
            raise RuntimeError("未能打开背包")
        if not self._click_exact("灵子", (0.0, 0.35, 0.20, 0.75), timeout=5.0, fallback=(0.09, 0.54)):
            raise RuntimeError("未能切换到灵子页")
        if not self._wait_anchor(ANCHOR_SOULS, timeout=6.0):
            self._fail_or_locked("souls", "灵子页未加载完成")
        self._assert_unlocked("souls")
        self.run_souls()

    def _open_chibos(self) -> None:
        if not self._ensure_in_game():
            raise RuntimeError("无法进入游戏")
        if not self._ensure_main():
            raise RuntimeError("无法回到游戏主界面")
        self._status("全自动：打开奇波小屋")
        press_key(self.window, VK_P)
        if not self._wait_anchor(ANCHOR_CHIBO, timeout=8.0):
            self._fail_or_locked("chibos", "未能打开奇波小屋")
        self._assert_unlocked("chibos")
        # 首次进入奇波页可能弹出「点击奇波羁绊按钮」引导，先点掉，避免挡住后续格子点击。
        texts, _path = self._nav_texts("chibos_guide")
        if any("点击奇波羁绊按钮" in text for text in texts):
            self._status("全自动：关闭奇波引导")
            click_client(self.window, 0.956, 0.51)
            self._sleep(1.0)
        self.run_chibos()

    def _open_gacha(self) -> None:
        if not self._ensure_in_game():
            raise RuntimeError("无法进入游戏")
        if not self._ensure_main():
            raise RuntimeError("无法回到游戏主界面")
        self._status("全自动：打开观测历史")
        press_key(self.window, VK_F3)
        ok, _path = self._wait_text("观测详情", timeout=8.0)
        if not ok:
            self._fail_or_locked("gacha", "未能打开观测页")
        if not self._click_exact("观测详情", (0.0, 0.84, 0.30, 1.0), "历史记录", fallback=(0.11, 0.93)):
            raise RuntimeError("未能打开观测详情")
        if not self._click_exact("历史记录", (0.40, 0.20, 0.80, 0.40), timeout=6.0, fallback=(0.57, 0.29)):
            raise RuntimeError("未能打开历史记录")
        self._assert_unlocked("gacha")
        self.run_gacha()

    def _capture_map(self) -> None:
        if not self._ensure_in_game():
            self._warn("无法进入游戏，跳过探索")
            return
        if not self._ensure_main():
            self._warn("无法回到主界面，跳过探索")
            return
        self._status("全自动：打开冒险地图")
        press_key(self.window, VK_M)
        ok, path = self._wait_text("冒险地图", timeout=7.0)
        if not ok or path is None:
            self._fail_or_locked("exploration", "未能打开冒险地图")
        self._assert_unlocked("exploration")
        item = self._parse(path, "exploration")
        if item.result.get("exploration"):
            self.on_capture(path, "exploration", item.result or {}, list(item.boxes or []), list(item.warnings or []))
            self.count += 1
            self._status("全自动：探索度已采集")
        else:
            self._warn("地图上未识别到探索度")

    def _emit_counts(self) -> None:
        characters = {item.key for item in self.items if item.kind == "character"}
        chibos = {item.key for item in self.items if item.kind == "chibo"}
        counts: dict[str, int] = {}
        if characters:
            counts["characters"] = len(characters)
        if chibos:
            counts["chibos"] = len(chibos)
        if counts:
            counts_path = self.items[-1].screenshot if self.items else ""
            self.on_capture(counts_path, "counts", {"counts": counts}, [], [])

    def _section_actions(self) -> dict[str, Callable[[], None]]:
        return {
            "profile": self._capture_profile,
            "characters": self._open_characters,
            "souls": self._open_souls,
            "chibos": self._open_chibos,
            "gacha": self._open_gacha,
            "exploration": self._capture_map,
        }

    def run_all(self, sections: list[str] | None = None) -> dict[str, Any]:
        """自动进入游戏后，按选中数据域串场采集；未解锁项跳过。"""
        self._check_resolution()
        selected = [section for section in SECTION_ORDER if sections is None or section in sections]
        if not selected:
            raise ValueError("没有选择采集项")
        if not self._ensure_in_game():
            raise RuntimeError("无法进入游戏；请先启动并登录游戏。")
        actions = self._section_actions()
        locked: list[str] = []
        total = len(selected)
        for index, section in enumerate(selected, start=1):
            if not self._check():
                break
            label = SECTION_LABELS[section]
            self.on_section_status(section, "running")
            self.on_progress("all", index, total)
            self._status(f"全自动 {index}/{total}：{label}")
            try:
                actions[section]()
            except FeatureLocked as error:
                locked.append(section)
                self._warn(f"{label}未解锁：{error}")
                self.on_section_status(section, "locked")
            except Exception as error:  # noqa: BLE001
                self._warn(f"{label}失败：{error}")
                self.on_section_status(section, "failed")
            else:
                self.on_section_status(section, "ok")
        self._emit_counts()
        # 结束时尽量回到主界面，避免把游戏留在历史弹窗/地图里。
        self._ensure_main(attempts=4)
        self._status(
            f"全自动结束：角色 {len([i for i in self.items if i.kind == 'character'])}、"
            f"奇波 {len([i for i in self.items if i.kind == 'chibo'])}、"
            f"灵子 {len([i for i in self.items if i.kind == 'soul'])}、"
            f"抽卡页 {len([i for i in self.items if i.kind == 'gacha'])}。"
        )
        return self._finish("all", sections=selected, lockedSections=locked)

    def run_section(self, section: str) -> dict[str, Any]:
        """只跑一个数据域；未解锁返回 locked 结果，其他失败向上抛。"""
        if section not in SECTION_ORDER:
            raise ValueError(f"未知采集项 {section}")
        self._check_resolution()
        if not self._ensure_in_game():
            raise RuntimeError("无法进入游戏；请先启动并登录游戏。")
        self.on_section_status(section, "running")
        self.on_progress(section, 0, 1)
        self._status(f"重采：{SECTION_LABELS[section]}")
        try:
            self._section_actions()[section]()
        except FeatureLocked as error:
            self._warn(f"{SECTION_LABELS[section]}未解锁：{error}")
            self.on_section_status(section, "locked")
            return self._finish(f"section-{section}", sections=[section], lockedSections=[section])
        except Exception:
            self.on_section_status(section, "failed")
            raise
        self._emit_counts()
        self._ensure_main(attempts=4)
        self.on_section_status(section, "ok")
        return self._finish(f"section-{section}", sections=[section], lockedSections=[])

    # ---- 收尾 ----
    def _finish(self, mode: str, **extra: Any) -> dict[str, Any]:
        manifest = {
            "mode": mode,
            "toolVersion": __version__,
            "startedAt": self.started_at,
            "finishedAt": datetime.now().isoformat(timespec="seconds"),
            "window": self.window.to_dict(),
            "layout": self.layout.name,
            "count": self.count,
            "items": [item.to_dict() for item in self.items],
            "warnings": self.warnings,
            **extra,
        }
        path = self.out_dir / f"manifest_{mode}_{_stamp()}.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest["manifestPath"] = str(path)
        self._prune()
        return manifest

    def _prune(self, keep: int = 300) -> None:
        files = sorted(self.out_dir.glob("*.png"), key=lambda item: item.stat().st_mtime, reverse=True)
        for old in files[keep:]:
            try:
                old.unlink()
            except OSError:
                pass


class ScreenWatchRunner:
    """屏幕监听：画面稳定后截图识别，不需要点击。"""

    def __init__(
        self,
        window: WindowInfo,
        out_dir: str | Path,
        *,
        stop_event: threading.Event | None = None,
        pause_event: threading.Event | None = None,
        on_capture: Callable[[str, str, dict[str, Any], list[dict[str, Any]], list[str]], None] | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.window = window
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.stop_event = stop_event or threading.Event()
        self.pause_event = pause_event or threading.Event()
        self.on_capture = on_capture or (lambda *args: None)
        self.on_status = on_status or (lambda message: None)
        self.count = 0

    def run(self) -> dict[str, Any]:
        from .auto import CHANGE_THRESHOLD, POLL_SECONDS, STABLE_SECONDS
        from .service import auto_parse_image

        last_sig: bytes | None = None
        pending_sig: bytes | None = None
        pending_since = 0.0
        processed: set[bytes] = set()
        self.on_status("屏幕监听已启动：现在正常翻游戏页面即可。")
        while not self.stop_event.is_set():
            while self.pause_event.is_set() and not self.stop_event.is_set():
                time.sleep(0.1)
            image = capture_window(self.window)
            signature = frame_signature(image)
            now = time.monotonic()
            if last_sig is None:
                pending_sig = signature
                pending_since = now
            elif signature_diff(signature, last_sig) > CHANGE_THRESHOLD:
                pending_sig = signature
                pending_since = now
            last_sig = signature
            if pending_sig is not None and pending_since and now - pending_since >= STABLE_SECONDS and pending_sig not in processed:
                pending_since = 0.0
                processed.add(pending_sig)
                if len(processed) > 80:
                    processed.clear()
                path = save_png(image, self.out_dir / f"watch_{_stamp()}.png")
                item = auto_parse_image(path)
                if item.screen:
                    self.count += 1
                    self.on_capture(item.path, item.screen, item.result or {}, list(item.boxes or []), list(item.warnings or []))
                    self.on_status(f"已采集：{item.screen}")
                else:
                    self.on_status("画面稳定但未识别出采集页面，已跳过。")
            end = time.monotonic() + POLL_SECONDS
            while time.monotonic() < end and not self.stop_event.is_set():
                time.sleep(0.05)
        return {"mode": "watch", "count": self.count, "warnings": []}


__all__ = [
    "RunItem",
    "ScreenWatchRunner",
    "SequenceRunner",
]
