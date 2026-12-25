import pytest

from app.radar import KEY as PATTERN
from app.radar import PATTERNS, PICK
from app.risk import score_risk
from app.trap import DODGED, FOR_PATTERN, KEY, TRAPS

AMBER = {"trick": 0.95, "authority": 0.9}


def test_amber_suggests_one_question_and_red_suggests_none():
    amber = score_risk(AMBER)
    assert amber["level"] == "medium"
    assert amber["ask"]["id"] == "visit"
    assert score_risk(AMBER | {"secrecy": 0.95, "threat": 0.95})["ask"] is None
    assert score_risk({})["ask"] is None


def test_the_question_fits_the_call():
    assert score_risk({"trick": 0.9, "credentials": 0.7})["ask"]["id"] == "code"
    loan = {PATTERN + "loan-fee": 0.92, PICK + "loan-fee": 0.9}
    assert score_risk(AMBER | loan)["ask"]["id"] == "deduct"


@pytest.mark.parametrize("name", TRAPS)
def test_dodging_the_question_turns_the_call_red(name):
    risk = score_risk(AMBER | {KEY + name: DODGED})
    assert (risk["level"], risk["dodged"]) == ("high", True)


@pytest.mark.parametrize("name", TRAPS)
def test_a_polite_refusal_alone_changes_nothing(name):
    signs = {"authority": 0.98, "trick": 0.23}  # a real bank that will only talk to the customer
    assert score_risk(signs | {KEY + name: 1.0}) == score_risk(signs)


def test_a_good_answer_never_lowers_the_risk():
    assert score_risk(AMBER | {KEY + "visit": 0.0})["score"] == score_risk(AMBER)["score"]


def test_every_pattern_with_its_own_question_exists():
    assert FOR_PATTERN.keys() <= PATTERNS.keys()
    assert set(FOR_PATTERN.values()) <= TRAPS.keys()
