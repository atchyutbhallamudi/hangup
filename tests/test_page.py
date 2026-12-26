import json
import re
from pathlib import Path

from app.practice import LINES
from app.risk import SIGNALS
from app.warning import WARNINGS

STATIC = Path(__file__).parent.parent / "static"
STRINGS = json.loads((STATIC / "strings.json").read_text(encoding="utf-8"))
ENGLISH = STRINGS["en-IN"]
GUARDIAN = json.loads((STATIC / "guardian" / "strings.json").read_text(encoding="utf-8"))


def test_page_has_every_warning_language():
    assert STRINGS.keys() == WARNINGS.keys()


def test_page_has_a_button_for_every_language():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert set(re.findall(r'name="language" value="([^"]+)"', page)) == STRINGS.keys()


def test_practice_call_is_up_to_date():
    """If this fails, run: python -m app.practice"""
    steps = json.loads((STATIC / "practice" / "call.json").read_text(encoding="utf-8"))
    assert steps[-1]["transcript"].splitlines() == LINES
    assert [step["risk"]["level"] for step in steps][-1] == "high"
    reasons = {reason for step in steps for reason in step["risk"]["reasons"]}
    assert reasons <= {signal.reason for signal in SIGNALS.values()}
    assert {file.stem for file in (STATIC / "practice").glob("*.mp3")} == WARNINGS.keys()


def test_every_language_has_all_the_wording():
    for language, words in STRINGS.items():
        assert words.keys() == ENGLISH.keys(), language
        for key, text in words.items():
            assert text, (language, key)
            if isinstance(text, list):
                assert len(text) == len(ENGLISH[key]), (language, key)


def test_the_guardian_page_has_all_the_wording():
    """A missing sentence here would silently stop an alert."""
    assert GUARDIAN.keys() == STRINGS.keys()
    for language, words in GUARDIAN.items():
        assert words.keys() == GUARDIAN["en-IN"].keys(), language
        assert all(words.values()), language


def test_names_stay_in_every_translation():
    for wording in (STRINGS, GUARDIAN):
        for language, words in wording.items():
            for key, english in wording["en-IN"].items():
                if isinstance(english, str):
                    names, kept = (re.findall(r"{\w+}", text) for text in (english, words[key]))
                    assert sorted(kept) == sorted(names), (language, key)


def test_every_reason_is_translated():
    """If this fails, add the new reason from app/risk.py to static/strings.json."""
    for language, words in STRINGS.items():
        assert words["reasons"].keys() == {signal.reason for signal in SIGNALS.values()}, language
