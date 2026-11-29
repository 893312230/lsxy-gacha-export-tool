"""实体词典：从星原工坊仓库 / 解包产物生成，供 OCR 名称纠错。

词典文件（data/dictionaries/*.json）结构统一为::

    {"generatedAt": "...", "source": "...", "entries": [ {...}, ... ]}

名称匹配顺序（与既有 OCR 导入工具一致）：
1. 精确匹配；
2. 唯一前缀（OCR 丢字，如 "禁" -> "禁呪"）；
3. 同长度且首字相同且唯一（中间字误识）；
4. rapidfuzz 相似度兜底（默认阈值 70）。
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

KINDS = ("characters", "chibos", "souls", "equipments")

_EXPORT_NAMES = {
    "characters": "CHARACTERS",
    "chibos": "CHIBOS",
    "souls": "SOULS",
    "equipments": "EQUIPMENTS",
}

_FIELDS = {
    "characters": ("id", "bid", "name", "rarity"),
    "chibos": ("id", "name", "element", "stage"),
    "souls": ("id", "name", "rarity"),
    "equipments": ("id", "name", "type"),
}


def default_dict_dir() -> Path:
    env = os.environ.get("LSXY_DICT_DIR")
    if env:
        return Path(env)
    if getattr(sys, "frozen", False):  # PyInstaller: 数据在 _MEIPASS/data/dictionaries
        return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "data" / "dictionaries"
    # src/lsxy_capture/dictionaries.py -> <repo>/data/dictionaries
    return Path(__file__).resolve().parents[2] / "data" / "dictionaries"


@dataclass
class Match:
    entry: dict[str, Any] | None
    name: str
    score: float
    corrected: bool = False

    @property
    def id(self) -> str:
        if not self.entry:
            return ""
        return str(self.entry.get("bid") or self.entry.get("id") or "")


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _iter_objects(body: str) -> list[str]:
    """把 `[ {...}, {...} ]` 的正文按顶层花括号切开（字符串内的花括号不计数）。"""
    objects: list[str] = []
    depth = 0
    start = -1
    quote: str | None = None
    escape = False
    for i, ch in enumerate(body):
        if quote:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            continue
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                objects.append(body[start : i + 1])
                start = -1
    return objects


def _string_field(obj: str, name: str) -> str | None:
    pattern = re.compile(
        r"""(?:^|[,{\s])['"]?""" + re.escape(name) + r"""['"]?\s*:\s*(['"])(.*?)\1""",
        re.S,
    )
    match = pattern.search(obj)
    return match.group(2) if match else None


def _int_field(obj: str, name: str) -> int | None:
    pattern = re.compile(
        r"""(?:^|[,{\s])['"]?""" + re.escape(name) + r"""['"]?\s*:\s*(-?\d+)""",
        re.S,
    )
    match = pattern.search(obj)
    return int(match.group(1)) if match else None


def parse_config_js(text: str, kind: str) -> list[dict[str, Any]]:
    """解析 `export const X = [ ... ]` 形式的配置（不执行 JS）。"""
    export = _EXPORT_NAMES[kind]
    match = re.search(r"export\s+const\s+" + export + r"\s*=\s*\[", text)
    if not match:
        return []
    body_start = match.end()
    # 找到与之配对的数组结尾
    depth = 1
    quote: str | None = None
    escape = False
    end = body_start
    for i in range(body_start, len(text)):
        ch = text[i]
        if quote:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == quote:
                quote = None
            continue
        if ch in ("'", '"', "`"):
            quote = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                end = i
                break
    body = text[body_start:end]

    entries: list[dict[str, Any]] = []
    for obj in _iter_objects(body):
        item: dict[str, Any] = {}
        for field_name in _FIELDS[kind]:
            if field_name == "rarity":
                value = _int_field(obj, field_name)
            else:
                value = _string_field(obj, field_name)
            if value is not None:
                item[field_name] = value
        if item.get("id") and item.get("name"):
            entries.append(item)
    return entries


def _repo_text(repo: Path, relative: str) -> str | None:
    path = repo / relative
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8", errors="ignore")


def build_from_repo(repo: Path, wiki_site: Path | None = None) -> dict[str, Any]:
    """从星原工坊仓库（以及可选的解包站点 JSON）生成词典集合。"""
    repo = Path(repo)
    result: dict[str, Any] = {}
    for kind, relative in (
        ("characters", "src/config/characters.js"),
        ("chibos", "src/config/chibos.js"),
        ("souls", "src/config/souls.js"),
        ("equipments", "src/config/equipments.js"),
    ):
        text = _repo_text(repo, relative)
        entries = parse_config_js(text, kind) if text else []
        result[kind] = {
            "generatedAt": _now_iso(),
            "source": str(repo / relative),
            "entries": entries,
        }

    anchors: dict[str, str] = {}
    if wiki_site:
        anchor_path = Path(wiki_site) / "static_text_keys.json"
        if anchor_path.exists():
            anchors = json.loads(anchor_path.read_text(encoding="utf-8"))
    result["anchors"] = {
        "generatedAt": _now_iso(),
        "source": str(Path(wiki_site) / "static_text_keys.json") if wiki_site else "",
        "entries": anchors,
    }
    return result


def write_dictionaries(data: dict[str, Any], out_dir: Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for name, payload in data.items():
        path = out_dir / f"{name}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        written[name] = path
    return written


class DictionarySet:
    """加载后的词典集合，提供名称纠错。"""

    def __init__(self, directory: Path | None = None) -> None:
        self.dir = Path(directory) if directory else default_dict_dir()
        self.tables: dict[str, list[dict[str, Any]]] = {}
        self.anchors: dict[str, str] = {}
        for kind in KINDS:
            self.tables[kind] = self._load(kind)
        anchor_path = self.dir / "anchors.json"
        if anchor_path.exists():
            payload = json.loads(anchor_path.read_text(encoding="utf-8"))
            self.anchors = payload.get("entries") or {}
        self._by_name: dict[str, dict[str, dict[str, Any]]] = {
            kind: {str(entry.get("name")): entry for entry in entries}
            for kind, entries in self.tables.items()
        }

    def _load(self, kind: str) -> list[dict[str, Any]]:
        path = self.dir / f"{kind}.json"
        if not path.exists():
            return []
        payload = json.loads(path.read_text(encoding="utf-8"))
        return list(payload.get("entries") or [])

    def __len__(self) -> int:
        return sum(len(entries) for entries in self.tables.values())

    def count(self, kind: str) -> int:
        return len(self.tables.get(kind, []))

    def find_anchor(self, keyword: str) -> bool:
        """静态文本里是否存在包含该关键词的 UI 文案（用于锚点可用性检查）。"""
        return any(keyword in text for text in self.anchors.values())

    def match(self, kind: str, raw: str, threshold: float = 70.0) -> Match:
        raw = (raw or "").strip()
        entries = self._by_name.get(kind, {})
        if not raw or not entries:
            return Match(None, raw, 0.0)
        if raw in entries:
            return Match(entries[raw], raw, 100.0)

        names = list(entries)
        prefix_hits = [name for name in names if name.startswith(raw)]
        if len(prefix_hits) == 1:
            return Match(entries[prefix_hits[0]], prefix_hits[0], 100.0, corrected=True)

        same_shape = [name for name in names if len(name) == len(raw) and name[:1] == raw[:1]]
        if len(same_shape) == 1:
            return Match(entries[same_shape[0]], same_shape[0], 90.0, corrected=True)

        try:
            from rapidfuzz import fuzz, process

            best = process.extractOne(raw, names, scorer=fuzz.ratio)
        except Exception:  # pragma: no cover - rapidfuzz 缺失时退化为精确匹配
            best = None
        if best and best[1] >= threshold:
            return Match(entries[best[0]], best[0], float(best[1]), corrected=True)
        return Match(None, raw, float(best[1]) if best else 0.0)
