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
SITE = json.loads((STATIC / "site.json").read_text(encoding="utf-8"))


def test_page_has_every_warning_language():
    assert STRINGS.keys() == WARNINGS.keys()


def test_the_language_menu_has_every_language():
    script = (STATIC / "site.js").read_text(encoding="utf-8")
    assert set(re.findall(r'"(\w\w-IN)": \[', script)) == STRINGS.keys()


def test_pages_only_use_wording_that_exists():
    """A wrong key would show "undefined" on the page."""
    wording = {
        "index.html": ENGLISH,
        "call/index.html": ENGLISH,
        "guardian/index.html": GUARDIAN["en-IN"],
        "404.html": {},
    }
    for file, words in wording.items():
        page = (STATIC / file).read_text(encoding="utf-8")
        assert set(re.findall(r'data-text="(\w+)"', page)) <= words.keys(), file
        assert set(re.findall(r'data-site="(\w+)"', page)) <= SITE["en-IN"].keys(), file


def test_every_page_chooses_its_colours_before_it_is_drawn():
    """Without this, a dark page would flash white, or stay white."""
    pages = list(STATIC.rglob("*.html"))
    assert len(pages) == 5
    for page in pages:
        head = page.read_text(encoding="utf-8").split("</head>")[0]
        script = head.index("/theme.js")
        assert head.rfind('name="theme-color"') < script < head.index("stylesheet"), page


def test_the_shared_buttons_have_a_name_in_every_language():
    script = (STATIC / "site.js").read_text(encoding="utf-8")
    keys = set(re.findall(r'(?:addSwitch\(|dataset\.site = )"(\w+)"', script))
    assert keys == {"darkMode", "sounds", "skip"} <= SITE["en-IN"].keys()


def test_every_address_in_the_pages_exists():
    for page in STATIC.rglob("*.html"):
        for path in re.findall(r'(?:href|src)="(/?[\w./-]+)"', page.read_text(encoding="utf-8")):
            file = STATIC / path.lstrip("/") if path.startswith("/") else page.parent / path
            assert file.is_file() or (file / "index.html").is_file(), (page, path)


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


def test_the_other_pages_have_all_the_wording():
    """A missing sentence for guardians would silently stop an alert."""
    for wording in (GUARDIAN, SITE):
        assert wording.keys() == STRINGS.keys()
        for language, words in wording.items():
            assert words.keys() == wording["en-IN"].keys(), language
            assert all(words.values()), language


def test_names_stay_in_every_translation():
    for wording in (STRINGS, GUARDIAN, SITE):
        for language, words in wording.items():
            for key, english in wording["en-IN"].items():
                if isinstance(english, str):
                    names, kept = (re.findall(r"{\w+}", text) for text in (english, words[key]))
                    assert sorted(kept) == sorted(names), (language, key)


def test_every_reason_is_translated():
    """If this fails, add the new reason from app/risk.py to static/strings.json."""
    for language, words in STRINGS.items():
        assert words["reasons"].keys() == {signal.reason for signal in SIGNALS.values()}, language
