import json
from pathlib import Path

from app.risk import SIGNALS
from app.warning import WARNINGS

STRINGS_FILE = Path(__file__).parent.parent / "static" / "strings.json"
STRINGS = json.loads(STRINGS_FILE.read_text(encoding="utf-8"))
ENGLISH = STRINGS["en-IN"]


def test_page_has_every_warning_language():
    assert STRINGS.keys() == WARNINGS.keys()


def test_every_language_has_all_the_wording():
    for language, words in STRINGS.items():
        assert words.keys() == ENGLISH.keys(), language
        for key, text in words.items():
            assert text, (language, key)
            if isinstance(text, list):
                assert len(text) == len(ENGLISH[key]), (language, key)


def test_every_reason_is_translated():
    """If this fails, add the new reason from app/risk.py to static/strings.json."""
    for language, words in STRINGS.items():
        assert words["reasons"].keys() == {signal.reason for signal in SIGNALS.values()}, language
