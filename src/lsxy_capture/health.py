"""数据完整度与“需要你编辑”清单。

纯 Python，不依赖 Qt；桌面概览/我的数据/导出页共用，也便于单测。
复用 ``normalize.collection_status`` 的名录完整性判定，避免两套规则漂移。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .model import Capture
from .normalize import collection_status, roster_notices

STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_MISSING = "missing"

STATUS_LABELS = {
    STATUS_OK: "已完整",
    STATUS_WARN: "待确认",
    STATUS_MISSING: "未采集",
}


@dataclass
class Issue:
    key: str
    label: str
    detail: str
    target: str
    severity: str = STATUS_WARN
    field: str = ""
    row: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "detail": self.detail,
            "target": self.target,
            "severity": self.severity,
            "field": self.field,
            "row": self.row,
        }


@dataclass
class DomainHealth:
    key: str
    label: str
    status: str
    collected: int
    expected: int | None
    detail: str
    issues: list[Issue] = field(default_factory=list)

    @property
    def progress(self) -> str:
        if self.expected:
            return f"{self.collected}/{self.expected}"
        return str(self.collected)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "collected": self.collected,
            "expected": self.expected,
            "progress": self.progress,
            "detail": self.detail,
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass
class DataHealth:
    domains: list[DomainHealth]
    issues: list[Issue]
    score: int
    notices: list[str] = field(default_factory=list)

    def domain(self, key: str) -> DomainHealth | None:
        return next((item for item in self.domains if item.key == key), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "domains": [domain.to_dict() for domain in self.domains],
            "issues": [issue.to_dict() for issue in self.issues],
            "notices": self.notices,
        }


def _status_from(issues: list[Issue], has_data: bool) -> str:
    if not has_data:
        return STATUS_MISSING
    # 已有数据但缺字段/ID 时是「待确认」，不是「未采集」。
    if issues:
        return STATUS_WARN
    return STATUS_OK


def _player_domain(capture: Capture) -> DomainHealth:
    issues: list[Issue] = []
    player = capture.player
    if not player.uid:
        issues.append(Issue("player.uid", "缺少 UID", "UID 是导出的必填项；可在名片页手填。", "profile", STATUS_MISSING, "uid"))
    elif not player.uid.isdigit() or len(player.uid) > 20:
        issues.append(Issue("player.uid", "UID 格式异常", "UID 应为 5~20 位数字。", "profile", STATUS_WARN, "uid"))
    if not player.nickname:
        issues.append(Issue("player.nickname", "昵称未采集", "导出会使用默认「星临者」，可在名片页填写。", "profile", STATUS_WARN, "nickname"))
    detail = player.nickname or "未识别昵称"
    if player.uid:
        detail = f"{detail} · UID {player.uid}"
    return DomainHealth(
        key="player",
        label="玩家名片",
        status=_status_from(issues, bool(player.uid or player.nickname)),
        collected=1 if player.uid else 0,
        expected=1,
        detail=detail,
        issues=issues,
    )


def _character_domain(capture: Capture, status: dict[str, Any]) -> DomainHealth:
    info = status.get("characters") or {}
    rows = capture.characters
    issues: list[Issue] = []
    for index, character in enumerate(rows):
        name = character.name or character.bid or f"第 {index + 1} 行"
        if not character.bid:
            issues.append(Issue(f"character.identity.{index}", f"{name} 未匹配 BID", "在角色表里指定角色，导出才能写入拥有列表。", "roster", STATUS_MISSING, "bid", index))
        if character.level is None:
            issues.append(Issue(f"character.level.{index}", f"{name} 缺等级", "角色详情页可识别等级，也可手动填写。", "roster", STATUS_WARN, "level", index))
        if not character.skill_levels:
            issues.append(Issue(f"character.skills.{index}", f"{name} 缺技能等级", "角色详情页右下 5 个技能；可手动补。", "roster", STATUS_WARN, "skillLevels", index))
        # 空装备槽不采集；weapon/armor 都为 None 表示该角色没有已装备的武器/防具，不提示补录。
    if info.get("rows") and not info.get("complete"):
        issues.append(
            Issue(
                "roster.characters.incomplete",
                "角色名录未收齐",
                f"已采集 {info.get('known', 0)}/{info.get('expected') or info.get('rows', 0)}；未收齐不会导出拥有/养成，避免用部分数据覆盖已有数据。",
                "roster",
                STATUS_WARN,
                "complete",
            )
        )
    collected = int(info.get("known") or 0)
    expected = info.get("expected")
    detail = f"{collected} 名有 BID" + (f" / 背包 {expected} 名" if expected else "")
    return DomainHealth("characters", "角色与装备", _status_from(issues, bool(rows)), collected, expected, detail, issues)


def _chibo_domain(capture: Capture, status: dict[str, Any]) -> DomainHealth:
    info = status.get("chibos") or {}
    rows = capture.chibos
    issues: list[Issue] = []
    for index, chibo in enumerate(rows):
        name = chibo.name or chibo.config_id or f"第 {index + 1} 行"
        if not chibo.config_id:
            issues.append(Issue(f"chibo.id.{index}", f"{name} 缺图鉴 ID", "在奇波名录里指定奇波。", "roster", STATUS_MISSING, "configId", index))
        if chibo.level is None:
            issues.append(Issue(f"chibo.level.{index}", f"{name} 缺等级", "奇波小屋右侧面板可识别等级。", "roster", STATUS_WARN, "level", index))
    if info.get("rows") and not info.get("complete"):
        issues.append(
            Issue(
                "roster.chibos.incomplete",
                "奇波名录未收齐",
                f"已采集 {info.get('known', 0)}/{info.get('expected') or info.get('rows', 0)}；未收齐不会导出拥有列表。",
                "roster",
                STATUS_WARN,
                "complete",
            )
        )
    collected = int(info.get("known") or 0)
    expected = info.get("expected")
    detail = f"{collected} 只有 ID" + (f" / 背包 {expected} 只" if expected else "")
    return DomainHealth("chibos", "奇波", _status_from(issues, bool(rows)), collected, expected, detail, issues)


def _soul_domain(capture: Capture, status: dict[str, Any]) -> DomainHealth:
    info = status.get("souls") or {}
    rows = capture.souls
    issues: list[Issue] = []
    for index, soul in enumerate(rows):
        name = soul.name or soul.id or f"第 {index + 1} 行"
        if not soul.id:
            issues.append(Issue(f"soul.id.{index}", f"{name} 缺灵子 ID", "在灵子名录里指定灵子。", "roster", STATUS_MISSING, "id", index))
        if soul.level is None:
            issues.append(Issue(f"soul.level.{index}", f"{name} 缺等级", "背包右侧面板可识别等级。", "roster", STATUS_WARN, "level", index))
    if rows and not info.get("complete"):
        issues.append(
            Issue(
                "roster.souls.incomplete",
                "灵子名录未确认完整",
                "背包库存含重复份数；请确认收齐后在名录页勾选「灵子名录已完整」。",
                "roster",
                STATUS_WARN,
                "complete",
            )
        )
    collected = int(info.get("known") or 0)
    expected = info.get("expected")
    detail = f"{collected} 种有 ID" + (f" / 库存 {expected}" if expected else "")
    return DomainHealth("souls", "灵子", _status_from(issues, bool(rows)), collected, expected, detail, issues)


def _exploration_domain(capture: Capture) -> DomainHealth:
    exploration = capture.exploration
    issues: list[Issue] = []
    if exploration.percent is None and not exploration.regions:
        issues.append(Issue("exploration.missing", "未采集探索度", "在大地图 → 探索度面板截图。", "exploration", STATUS_MISSING))
    elif not exploration.regions:
        issues.append(Issue("exploration.regions", "只有全局探索度", "区域明细需要探索度面板；缺失时可手动添加。", "exploration", STATUS_WARN))
    for index, region in enumerate(exploration.regions):
        if region.percent is None:
            issues.append(Issue(f"exploration.percent.{index}", f"{region.name or region.map_id} 缺百分比", "区域探索度应带 N%%。", "exploration", STATUS_WARN, "percent", index))
    collected = len(exploration.regions)
    detail = f"{collected} 个区域" + (f" · 全局 {exploration.percent}%" if exploration.percent is not None else "")
    return DomainHealth("exploration", "探索", _status_from(issues, bool(exploration.regions or exploration.percent is not None)), collected, None, detail, issues)


def _gacha_domain(capture: Capture) -> DomainHealth:
    records = capture.records
    issues: list[Issue] = []
    if not records:
        issues.append(Issue("gacha.missing", "未采集抽卡记录", "观测 → 概率说明 → 历史记录，每个卡池每页截一张。", "gacha", STATUS_MISSING))
    unknown_items = [record for record in records if not record.item_name or not record.item_id]
    unknown_pools = [record for record in records if not record.pool_id or record.pool_id == "unknown"]
    if unknown_items:
        issues.append(Issue("gacha.items", f"{len(unknown_items)} 条物品未识别", "在校对表里补名称/ID，或删除误识别行。", "gacha", STATUS_WARN))
    if unknown_pools:
        issues.append(Issue("gacha.pools", f"{len(unknown_pools)} 条卡池未识别", "选择卡池或删除该行。", "gacha", STATUS_WARN))
    pools = len({record.pool_id for record in records})
    detail = f"{len(records)} 条 · {pools} 个卡池"
    return DomainHealth("gacha", "抽卡记录", _status_from(issues, bool(records)), len(records), None, detail, issues)


def _score(domains: list[DomainHealth]) -> int:
    weights = {"player": 15, "characters": 25, "chibos": 12, "souls": 13, "exploration": 10, "gacha": 25}
    total = sum(weights.values())
    points = 0.0
    for domain in domains:
        weight = weights.get(domain.key, 10)
        if domain.status == STATUS_OK:
            points += weight
        elif domain.status == STATUS_WARN:
            points += weight * 0.6
    return int(round(points / total * 100)) if total else 0


def data_health(capture: Capture) -> DataHealth:
    status = collection_status(capture)
    domains = [
        _player_domain(capture),
        _character_domain(capture, status),
        _chibo_domain(capture, status),
        _soul_domain(capture, status),
        _exploration_domain(capture),
        _gacha_domain(capture),
    ]
    issues = [issue for domain in domains for issue in domain.issues]
    severity_order = {STATUS_MISSING: 0, STATUS_WARN: 1, STATUS_OK: 2}
    issues.sort(key=lambda item: (severity_order.get(item.severity, 9), item.key))
    return DataHealth(
        domains=domains,
        issues=issues,
        score=_score(domains),
        notices=roster_notices(capture),
    )


__all__ = [
    "STATUS_LABELS",
    "STATUS_MISSING",
    "STATUS_OK",
    "STATUS_WARN",
    "DataHealth",
    "DomainHealth",
    "Issue",
    "data_health",
]
