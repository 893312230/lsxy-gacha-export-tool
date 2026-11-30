"""概览：玩家名片、数据完整度、需要编辑的清单、快捷入口。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..health import STATUS_LABELS, STATUS_MISSING, STATUS_OK, STATUS_WARN, data_health
from . import theme
from .editors import PlayerEditDialog
from .pages import IMAGE_FILTER, Page
from .widgets import DomainCard, ImageStrip, IssueRow, PageHeader


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


class OverviewPage(Page):
    def __init__(self, state, window: Any) -> None:
        super().__init__(state, window)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(14)

        header = PageHeader(
            "概览",
            "这里汇总你采集到的全部游戏数据。带「待确认」的项需要你核对或补填；未采集的项可以点「去采集」。",
        )
        self.collect_button = QPushButton("去采集")
        self.collect_button.clicked.connect(lambda: self.window.go_page("collect"))
        self.import_button = QPushButton("导入截图")
        self.import_button.setProperty("variant", "ghost")
        self.import_button.clicked.connect(self._pick)
        header.add_action(self.collect_button)
        header.add_action(self.import_button)
        layout.addWidget(header)

        # 玩家名片
        self.player_card = QFrame()
        self.player_card.setObjectName("PlayerCard")
        player_layout = QHBoxLayout(self.player_card)
        player_layout.setContentsMargins(20, 16, 20, 16)
        player_layout.setSpacing(18)
        identity = QVBoxLayout()
        identity.setSpacing(3)
        self.player_name = QLabel("未采集玩家")
        self.player_name.setObjectName("PlayerName")
        self.player_meta = QLabel("UID 未识别")
        self.player_meta.setObjectName("HeroHint")
        self.player_meta.setWordWrap(True)
        identity.addWidget(self.player_name)
        identity.addWidget(self.player_meta)
        player_layout.addLayout(identity, 1)
        edit_player = QPushButton("编辑玩家信息")
        edit_player.setProperty("variant", "ghost")
        edit_player.clicked.connect(self._edit_player)
        player_layout.addWidget(edit_player, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.player_card)

        # 完整度
        score_box = QFrame()
        score_box.setObjectName("Card")
        score_layout = QHBoxLayout(score_box)
        score_layout.setContentsMargins(16, 12, 16, 12)
        score_layout.setSpacing(14)
        score_text = QVBoxLayout()
        score_text.setSpacing(2)
        self.score_title = QLabel("数据完整度")
        self.score_title.setObjectName("DomainTitle")
        self.score_hint = QLabel("采集后这里会显示各数据域的完整度。")
        self.score_hint.setObjectName("Muted")
        self.score_hint.setWordWrap(True)
        score_text.addWidget(self.score_title)
        score_text.addWidget(self.score_hint)
        score_layout.addLayout(score_text, 1)
        self.score_bar = QProgressBar()
        self.score_bar.setRange(0, 100)
        self.score_bar.setFixedWidth(260)
        score_layout.addWidget(self.score_bar)
        self.score_value = QLabel("0%")
        self.score_value.setObjectName("StatValue")
        score_layout.addWidget(self.score_value)
        layout.addWidget(score_box)

        # 六个域卡片
        self.domain_cards: dict[str, DomainCard] = {}
        cards = QGridLayout()
        cards.setSpacing(10)
        specs = (
            ("characters", "角色与装备", "characters"),
            ("chibos", "奇波", "chibos"),
            ("souls", "灵子", "souls"),
            ("exploration", "探索", "exploration"),
            ("gacha", "抽卡记录", "gacha"),
            ("player", "玩家名片", "profile"),
        )
        for index, (key, label, target) in enumerate(specs):
            card = DomainCard(label)
            card.clicked.connect(lambda t=target: self.window.go_page(t))
            self.domain_cards[key] = card
            cards.addWidget(card, index // 3, index % 3)
        layout.addLayout(cards)

        # 待编辑清单
        issues_box = QFrame()
        issues_box.setObjectName("Card")
        issues_layout = QVBoxLayout(issues_box)
        issues_layout.setContentsMargins(16, 12, 16, 12)
        issues_layout.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("需要你编辑 / 确认")
        title.setObjectName("DomainTitle")
        self.issue_count = QLabel("")
        self.issue_count.setObjectName("Muted")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.issue_count)
        issues_layout.addLayout(head)
        self.issues_container = QVBoxLayout()
        self.issues_container.setSpacing(6)
        self.issues_container.setAlignment(Qt.AlignmentFlag.AlignTop)
        issues_layout.addLayout(self.issues_container)
        layout.addWidget(issues_box)

        # 最近截图
        self.strip_box = QFrame()
        self.strip_box.setObjectName("Card")
        strip_layout = QVBoxLayout(self.strip_box)
        strip_layout.setContentsMargins(16, 12, 16, 12)
        strip_title = QLabel("最近截图")
        strip_title.setObjectName("DomainTitle")
        strip_layout.addWidget(strip_title)
        self.strip = ImageStrip()
        self.strip.previewRequested.connect(self.window.preview_image)
        self.strip.setMinimumHeight(130)
        strip_layout.addWidget(self.strip)
        layout.addWidget(self.strip_box)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        outer.addWidget(scroll)

    # ---- 操作 ----
    def _pick(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择游戏截图", self.window.settings.last_dir, IMAGE_FILTER)
        if paths:
            self.window.settings.last_dir = str(Path(paths[0]).parent)
            self.window.settings.save()
            self.window.run_parse(paths, mode="auto")

    def _edit_player(self) -> None:
        dialog = PlayerEditDialog(self.state, self)
        if dialog.exec():
            self.window.refresh_all()
            self.window.toast("玩家信息已更新")

    def _go_issue(self, issue) -> None:
        target = issue.target or "overview"
        self.window.go_page(target)

    # ---- 刷新 ----
    def refresh(self) -> None:
        capture = self.state.capture
        health = data_health(capture)
        player = capture.player
        self.player_name.setText(player.nickname or ("UID " + player.uid if player.uid else "未采集玩家"))
        meta = []
        meta.append(f"UID {player.uid}" if player.uid else "UID 未识别")
        if player.play_days is not None:
            meta.append(f"降临 {player.play_days} 天")
        self.player_meta.setText(" · ".join(meta))

        self.score_bar.setValue(health.score)
        self.score_value.setText(f"{health.score}%")
        ok = sum(1 for domain in health.domains if domain.status == STATUS_OK)
        warn = sum(1 for domain in health.domains if domain.status == STATUS_WARN)
        self.score_hint.setText(f"{ok} 个数据域完整 · {warn} 个待确认 · {len(health.issues)} 条待处理")
        self.score_title.setText(f"数据完整度 {health.score}%")

        five = sum(1 for record in capture.records if record.rarity == 5)
        values = {
            "characters": (str(len(capture.characters)) if capture.characters else "—"),
            "chibos": (str(len(capture.chibos)) if capture.chibos else "—"),
            "souls": (str(len(capture.souls)) if capture.souls else "—"),
            "exploration": (f"{capture.exploration.percent}%" if capture.exploration.percent is not None else "—"),
            "gacha": (str(len(capture.records)) if capture.records else "—"),
            "player": ("已识别" if player.uid else "—"),
        }
        hints = {
            "characters": f"角色 {health.domain('characters').progress} · 装备/技能" if health.domain("characters") else "",
            "chibos": f"奇波 {health.domain('chibos').progress}" if health.domain("chibos") else "",
            "souls": f"灵子 {health.domain('souls').progress}" if health.domain("souls") else "",
            "exploration": f"{len(capture.exploration.regions)} 个区域",
            "gacha": f"{len({record.pool_id for record in capture.records})} 个卡池 · 五星 {five}",
            "player": player.nickname or "昵称未采集",
        }
        for key, card in self.domain_cards.items():
            domain = health.domain(key)
            if domain is None:
                continue
            status = domain.status
            pill = STATUS_LABELS.get(status, status)
            card.set_data(values.get(key, "—"), hints.get(key, domain.detail), status, pill)

        _clear_layout(self.issues_container)
        issues = health.issues[:6]
        if not issues:
            hint = QLabel("暂时没有需要编辑的项。可以继续采集，或直接去导出。")
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            self.issues_container.addWidget(hint)
        for issue in issues:
            row = IssueRow(issue.label, issue.detail, issue.severity)
            row.action.connect(lambda item=issue: self._go_issue(item))
            self.issues_container.addWidget(row)
        self.issue_count.setText(f"{len(health.issues)} 条" if health.issues else "0 条")

        self.strip.set_images(list(self.state.images)[-8:])
        self.strip_box.setVisible(bool(self.state.images))
