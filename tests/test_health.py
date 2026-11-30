from __future__ import annotations

from lsxy_capture.health import STATUS_MISSING, STATUS_OK, STATUS_WARN, data_health
from lsxy_capture.model import Capture, Character, Chibo, Counts, GachaRecord, Player, Soul


def test_empty_capture_health():
    health = data_health(Capture())
    assert health.score == 0
    assert health.domain("player").status == STATUS_MISSING
    assert health.domain("characters").status == STATUS_MISSING
    assert health.issues


def test_complete_character_domain():
    capture = Capture(
        player=Player(uid="14598113254", nickname="非酋的眼泪", created_at="2026-11-26"),
        counts=Counts(characters=2, chibos=1, souls=1),
        characters=[
            Character(bid="108001", name="忒拉拉", level=12, weapon=0, armor=0, skill_levels={"1": 1}),
            Character(bid="199001", name="星临者", level=7, weapon=0, armor=0, skill_levels={"1": 1}),
        ],
        chibos=[Chibo(config_id="500023", name="苗鸡", level=7)],
        souls=[Soul(id="soul-1", name="暗中观察", level=1)],
        collections_complete={"characters": True, "chibos": True, "souls": True},
    )
    health = data_health(capture)
    assert health.domain("characters").status == STATUS_OK
    assert health.domain("chibos").status == STATUS_OK
    assert health.domain("souls").status == STATUS_OK
    assert health.domain("player").status == STATUS_OK
    assert not [issue for issue in health.issues if issue.key.startswith("character.")]


def test_partial_roster_is_warn():
    capture = Capture(
        player=Player(uid="14598113254", nickname="非酋的眼泪"),
        counts=Counts(characters=8),
        characters=[Character(bid="108001", name="忒拉拉", level=12, weapon=0, armor=0, skill_levels={"1": 1})],
    )
    domain = data_health(capture).domain("characters")
    assert domain.status == STATUS_WARN
    assert any(issue.key == "roster.characters.incomplete" for issue in domain.issues)


def test_unknown_character_and_gacha_issues():
    capture = Capture(
        player=Player(uid="14598113254", nickname="非酋的眼泪"),
        characters=[Character(bid="", name="诺诺", level=1)],
        records=[GachaRecord(gacha_time="2026-11-26T12:53+08:00", pool_id="unknown", item_type=9, item_id="", rarity=3, item_name="")],
    )
    health = data_health(capture)
    keys = {issue.key for issue in health.issues}
    assert "character.identity.0" in keys
    assert "gacha.items" in keys
    assert "gacha.pools" in keys
    assert health.domain("gacha").status == STATUS_WARN


def test_health_serializable():
    data = data_health(Capture()).to_dict()
    assert isinstance(data["score"], int)
    assert isinstance(data["domains"], list)
    assert data["domains"][0]["key"]
