from app.radar import KEY, PICK
from app.risk import ASKS, SIGNALS, score_risk


def test_no_signs_is_low():
    risk = score_risk({name: 0.02 for name in SIGNALS})
    assert risk["level"] == "low"
    assert risk["reasons"] == []


def test_digital_arrest_pattern_is_high():
    risk = score_risk({"authority": 0.95, "threat": 0.95, "secrecy": 0.95})
    assert risk["level"] == "high"
    assert len(risk["reasons"]) == 3


def test_authority_alone_is_not_an_alarm():
    assert score_risk({"authority": 1.0})["level"] == "low"


def test_bank_caller_asking_for_an_otp_is_high():
    risk = score_risk({"authority": 0.95, "credentials": 0.95, "trick": 0.95})
    assert risk["level"] == "high"


def test_only_the_question_about_the_whole_call_turns_red_by_itself():
    red = {name for name in SIGNALS if score_risk({name: 1.0})["level"] == "high"}
    assert red == {"trick"}


def test_a_lottery_win_is_never_calm():
    # What Prism answered for "Congratulations, you won 15 lakh rupees in our lottery."
    opening = {"authority": 0.04, "threat": 0.03, "secrecy": 0.12, "trick": 0.96}
    risk = score_risk(opening)
    assert risk["level"] == "medium"
    assert risk["ask"]  # the screen gets a question that tests the caller


def test_a_trick_that_asks_for_something_is_red():
    sure = {PICK + "none": 0.02}
    for want in ("threat", "secrecy", "payment", "credentials"):
        assert score_risk({"trick": 0.95, want: 0.6} | sure)["level"] == "high"
        assert score_risk({"trick": 0.6, want: 0.6} | sure)["level"] != "high"


def test_a_constable_who_comes_to_verify_a_passport_is_not_red():
    # What Prism answered for one.
    call = {"trick": 0.951, "authority": 0.94, "threat": 0.61, ASKS: 0.03, PICK + "none": 0.08}
    assert score_risk(call | {KEY + "sim-block": 0.7})["level"] == "medium"


def test_an_unsure_answer_about_a_trick_does_not_warn():
    # What Prism answered for a clinic: "your sugar report has come, doctor wants you to visit".
    assert score_risk({"trick": 0.93, PICK + "none": 0.3})["level"] == "low"


def test_other_wishes_count_only_together_with_a_trick():
    sure = {PICK + "none": 0.02}
    assert score_risk({"trick": 0.92, ASKS: 0.9} | sure)["level"] == "high"
    assert score_risk({"trick": 0.92, ASKS: 0.9})["level"] == "low"  # Prism did not say it is sure
    assert score_risk({"trick": 0.10, ASKS: 0.99} | sure)["level"] == "low"  # a son asks for money


def test_the_opening_of_a_known_scam_is_yellow():
    opening = {"trick": 0.91, KEY + "prize": 0.9, PICK + "none": 0.01}
    assert score_risk(opening)["level"] == "medium"
    assert score_risk(opening | {PICK + "none": 0.2})["level"] == "low"


def test_more_evidence_never_lowers_the_score():
    before = score_risk({"authority": 0.9})["score"]
    after = score_risk({"authority": 0.9, "payment": 0.4})["score"]
    assert after > before
