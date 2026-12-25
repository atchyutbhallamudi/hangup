from app.risk import SIGNALS, score_risk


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


def test_no_single_sign_reaches_high():
    assert all(score_risk({name: 1.0})["level"] != "high" for name in SIGNALS)


def test_more_evidence_never_lowers_the_score():
    before = score_risk({"authority": 0.9})["score"]
    after = score_risk({"authority": 0.9, "payment": 0.4})["score"]
    assert after > before
