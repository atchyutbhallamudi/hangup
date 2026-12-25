from datetime import date

from app.radar import KEY, PATTERNS, RED_MATCH, SHOWN_MATCH
from app.risk import HIGH, SIGNALS, score_risk

SCAM = "digital-arrest"


def test_a_strong_match_turns_the_call_red_and_names_the_scam():
    risk = score_risk({KEY + SCAM: RED_MATCH})
    assert risk["level"] == "high"
    assert risk["match"]["id"] == SCAM


def test_a_weaker_match_changes_nothing_on_its_own():
    risk = score_risk({KEY + SCAM: RED_MATCH - 0.01})
    assert risk == score_risk({})
    assert risk["match"] is None


def test_a_weaker_match_is_named_once_the_signs_are_there():
    signs = {name: 0.95 for name in SIGNALS}
    assert score_risk(signs | {KEY + SCAM: SHOWN_MATCH})["match"]["id"] == SCAM
    assert score_risk(signs)["match"] is None


def test_a_match_never_lowers_the_score():
    signs = {name: 1.0 for name in SIGNALS}
    assert score_risk(signs)["score"] >= HIGH
    assert score_risk(signs | {KEY + SCAM: RED_MATCH})["score"] >= score_risk(signs)["score"]


def test_every_source_is_complete_or_left_out():
    for pattern in PATTERNS.values():
        source = [pattern["publisher"], pattern["date"], pattern["url"]]
        assert all(source) or not any(source), pattern["id"]
        if pattern["url"]:
            assert pattern["url"].startswith("https://")
            assert date.fromisoformat(pattern["date"]) <= date.today()
