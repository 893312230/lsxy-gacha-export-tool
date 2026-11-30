"""我的数据：完整度摘要 + 现有各数据页的分页编辑。"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..health import STATUS_LABELS, data_health
from .pages import Page
from .widgets import PageHeader, StatusPill

TABS = (
    ("profile", "玩家名片"),
    ("equipment", "角色装备"),
    ("roster", "角色 / 奇波 / 灵子"),
    ("counts", "拥有数量"),
    ("exploration", "探索"),
    ("gacha", "抽卡记录"),
)


class DataPage(Page):
    def __init__(self, state, window: Any, subpages: dict[str, QWidget]) -> None:
        super().__init__(state, window)
        self.subpages = subpages
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(12)
        layout = outer

        header = PageHeader(
            "我的数据",
            "按数据域查看和编辑。表格里可直接改数值；角色/奇波/灵子/抽卡支持双击行打开编辑框。",
        )
        collect = QPushButton("去采集")
        collect.setProperty("variant", "ghost")
        collect.clicked.connect(lambda: self.window.go_page("collect"))
        export = QPushButton("去导出")
        export.clicked.connect(lambda: self.window.go_page("export"))
        header.add_action(collect)
        header.add_action(export)
        layout.addWidget(header)

        summary = QFrame()
        summary.setObjectName("Card")
        summary_layout = QVBoxLayout(summary)
        summary_layout.setContentsMargins(16, 12, 16, 12)
        summary_layout.setSpacing(8)
        top = QHBoxLayout()
        self.score_text = QLabel("数据完整度")
        self.score_text.setObjectName("DomainTitle")
        self.score_bar = QProgressBar()
        self.score_bar.setRange(0, 100)
        self.score_bar.setFixedWidth(220)
        self.score_value = QLabel("0%")
        self.score_value.setObjectName("StatValue")
        top.addWidget(self.score_text)
        top.addStretch(1)
        top.addWidget(self.score_bar)
        top.addWidget(self.score_value)
        summary_layout.addLayout(top)
        pills = QHBoxLayout()
        pills.setSpacing(8)
        self.pills: dict[str, StatusPill] = {}
        for key, label in (
            ("player", "玩家"),
            ("characters", "角色"),
            ("chibos", "奇波"),
            ("souls", "灵子"),
            ("exploration", "探索"),
            ("gacha", "抽卡"),
        ):
            pill = StatusPill(f"{label} · —", "info")
            self.pills[key] = pill
            pills.addWidget(pill)
        pills.addStretch(1)
        summary_layout.addLayout(pills)
        self.notice = QLabel("")
        self.notice.setObjectName("Muted")
        self.notice.setWordWrap(True)
        summary_layout.addWidget(self.notice)
        layout.addWidget(summary)

        self.tabs = QTabWidget()
        for key, label in TABS:
            page = subpages.get(key)
            if page is not None:
                self.tabs.addTab(page, label)
        self.tabs.currentChanged.connect(lambda _index: self._refresh_current())
        layout.addWidget(self.tabs, 1)

    def show_tab(self, key: str) -> None:
        for index in range(self.tabs.count()):
            if self.tabs.widget(index) is self.subpages.get(key):
                self.tabs.setCurrentIndex(index)
                return

    def _refresh_current(self) -> None:
        page = self.tabs.currentWidget()
        if page is not None and hasattr(page, "refresh"):
            page.refresh()

    def refresh(self) -> None:
        health = data_health(self.state.capture)
        self.score_bar.setValue(health.score)
        self.score_value.setText(f"{health.score}%")
        self.score_text.setText(f"数据完整度 {health.score}%")
        for key, pill in self.pills.items():
            domain = health.domain(key)
            if domain is None:
                continue
            pill.set_status(f"{domain.label} · {STATUS_LABELS.get(domain.status, domain.status)}", domain.status)
        if health.issues:
            first = health.issues[0]
            self.notice.setText(f"优先处理：{first.label} — {first.detail}")
        elif health.notices:
            self.notice.setText("；".join(health.notices))
        else:
            self.notice.setText("所有已采集数据都已完整，可直接去导出。")
