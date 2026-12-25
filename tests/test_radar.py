import json
from datetime import date
from pathlib import Path

from app.radar import AMBER_MATCH, CLEARLY_AHEAD, KEY, MAX_UNCLEAR, PATTERNS, PICK, RED_MATCH
from app.risk import HIGH, SIGNALS, score_risk
from app.trap import TRAPS
from app.warning import WARNINGS

SCAM, OTHER = "digital-arrest", "tax-benefit"
FITS = {KEY + SCAM: RED_MATCH}
NAMED = {PICK + SCAM: CLEARLY_AHEAD, PICK + "none": 0.01}
AMBER = {"trick": 0.95, "authority": 0.9}


def test_a_strong_match_turns_the_call_red_and_names_the_scam():
    risk = score_risk(FITS | NAMED)
    assert risk["level"] == "high"
    assert risk["match"]["id"] == SCAM


def test_a_match_does_not_count_while_the_call_is_still_unclear():
    early = FITS | {PICK + "none": MAX_UNCLEAR + 0.01}
    assert score_risk(early) == score_risk({})


def test_a_weaker_match_changes_nothing_on_its_own():
    assert score_risk({KEY + SCAM: RED_MATCH - 0.01} | NAMED) == score_risk({})


def test_no_name_when_two_scams_are_close():
    close = {PICK + SCAM: 0.5, PICK + OTHER: 0.45}
    assert score_risk(FITS | close)["match"] is None


def test_the_name_comes_from_the_pick_and_not_the_best_fit():
    fits_other = {KEY + OTHER: 0.99, KEY + SCAM: 0.97}
    assert score_risk(fits_other | NAMED)["match"]["id"] == SCAM


def test_an_amber_call_is_named_only_when_it_fits_well():
    assert score_risk(AMBER | NAMED | {KEY + SCAM: AMBER_MATCH})["match"]["id"] == SCAM
    assert score_risk(AMBER | NAMED | {KEY + SCAM: AMBER_MATCH - 0.01})["match"] is None


def test_a_match_never_lowers_the_score():
    signs = {name: 1.0 for name in SIGNALS}
    assert score_risk(signs)["score"] >= HIGH
    assert score_risk(signs | FITS | NAMED)["score"] >= score_risk(signs)["score"]


def test_every_source_is_complete_or_left_out():
    for pattern in PATTERNS.values():
        source = [pattern["publisher"], pattern["date"], pattern["url"]]
        assert all(source) or not any(source), pattern["id"]
        if pattern["url"]:
            assert pattern["url"].startswith("https://")
            assert date.fromisoformat(pattern["date"]) <= date.today()


def test_every_scam_and_question_is_in_every_language():
    """If this fails, run: python -m app.wording"""
    file = Path(__file__).parent.parent / "static" / "scams.json"
    words = json.loads(file.read_text("utf-8"))
    assert words["names"].keys() == PATTERNS.keys()
    assert words["questions"].keys() == TRAPS.keys()
    for group in words.values():
        for name, languages in group.items():
            assert languages.keys() == WARNINGS.keys(), name
            assert all(languages.values()), name
    assert all(words["names"][name]["en-IN"] == p["name"] for name, p in PATTERNS.items())
    assert all(words["questions"][name]["en-IN"] == say for name, (say, _) in TRAPS.items())
