from __future__ import annotations


def test_dictionary_counts(dicts):
    assert dicts.count("characters") >= 20
    assert dicts.count("chibos") >= 100
    assert dicts.count("souls") >= 70
    assert dicts.count("equipments") >= 100


def test_anchor_availability(dicts):
    for word in ("创号日期", "装备评分", "探索度", "探索等级", "探索记录"):
        assert dicts.find_anchor(word), word


def test_exact_match(dicts):
    match = dicts.match("characters", "枫糖")
    assert match.entry is not None
    assert match.id == "199008"
    assert not match.corrected


def test_same_shape_correction(dicts):
    # OCR 常见：禁呪 -> 禁呢（中间字误识）
    match = dicts.match("souls", "禁呢")
    assert match.entry is not None
    assert match.name == "禁呪"
    assert match.corrected


def test_prefix_correction(dicts):
    # OCR 丢字："焰境之灵" -> "焰境之"
    match = dicts.match("souls", "焰境之")
    assert match.entry is not None
    assert match.name.startswith("焰境之")


def test_unknown_returns_none(dicts):
    match = dicts.match("characters", "完全不存在的名字")
    assert match.entry is None
    assert match.id == ""
