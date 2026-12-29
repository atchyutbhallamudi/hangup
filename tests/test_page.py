import json
import re
import wave
import zipfile
from pathlib import Path

from app.examples import STORY_LANGUAGE
from app.family_call import FEWEST_YELLOW, until_red
from app.family_call import LINES as FAMILY_LINES
from app.letter import QUESTIONS as LETTER_QUESTIONS
from app.letter import WORDS as LETTER_WORDS
from app.letter import score_letter, spoken_warning
from app.practice import LINES
from app.recording import LINES as RECORDED_LINES
from app.reliable import (
    DECISION_SECONDS,
    FAILURES,
    KEEP_SECONDS,
    REST_SECONDS,
    SECOND_SECONDS,
    SPEECH_SECONDS,
)
from app.risk import HIGH, MEDIUM, SIGNALS, score_risk
from app.story import NEEDED
from app.story import WORDS as STORY_WORDS
from app.warning import WARNINGS

STATIC = Path(__file__).parent.parent / "static"
STRINGS = json.loads((STATIC / "strings.json").read_text(encoding="utf-8"))
ENGLISH = STRINGS["en-IN"]
GUARDIAN = json.loads((STATIC / "guardian" / "strings.json").read_text(encoding="utf-8"))
FAMILY = json.loads((STATIC / "family" / "strings.json").read_text(encoding="utf-8"))
APP = json.loads((STATIC / "app" / "strings.json").read_text(encoding="utf-8"))
SITE = json.loads((STATIC / "site.json").read_text(encoding="utf-8"))
SCAMS = json.loads((STATIC / "scams.json").read_text(encoding="utf-8"))
SCREENS = {"letter": LETTER_WORDS, "story": STORY_WORDS}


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
        "family/index.html": FAMILY["en-IN"],
        "letter/index.html": ENGLISH,
        "story/index.html": ENGLISH,
        "app/index.html": APP["en-IN"],
        "code/index.html": APP["en-IN"],
        "how/index.html": {},
        "404.html": {},
    }
    for file, words in wording.items():
        page = (STATIC / file).read_text(encoding="utf-8")
        assert set(re.findall(r'data-text="(\w+)"', page)) <= words.keys(), file
        assert set(re.findall(r'data-site="(\w+)"', page)) <= SITE["en-IN"].keys(), file


def test_the_letter_and_story_pages_only_use_wording_that_exists():
    for page in STATIC.rglob("*.html"):
        for word in re.findall(r'data-word="([\w.]+)"', page.read_text(encoding="utf-8")):
            group, key = word.split(".")
            assert key in SCREENS[group], (page, word)
    # Some words are chosen while the page runs, for example by what was lost.
    levels = {"low", "medium", "high", "lowAdvice", "mediumAdvice", "highAdvice"}
    assert levels | {"title", "reading", "unreadable", "problem"} <= LETTER_WORDS.keys()
    script = (STATIC / "story" / "story.js").read_text(encoding="utf-8")
    missing = dict(re.findall(r'^  (\w+): "(missing\w+)",$', script, re.MULTILINE))
    assert missing.keys() == {name for names in NEEDED.values() for name in names}
    lost = set(re.findall(r'(\w+): "(?:low|medium|high)"', script))
    assert lost == NEEDED.keys()
    used = {"title", "yourWords", "writing", "notHeard", "notAStory", "problem", "stop", "record"}
    assert used | lost | set(missing.values()) <= STORY_WORDS.keys()


def test_the_letter_and_story_words_are_right_in_every_language():
    """The pages split them into sentences, and always show the first one of "unclear"."""
    for group, english in SCREENS.items():
        assert SCAMS[group].keys() == english.keys()
        for key, text in english.items():
            words = SCAMS[group][key]
            assert words.keys() == WARNINGS.keys() and words["en-IN"] == text, (group, key)
            is_label = text[-1] not in ".?!"
            for language, said in words.items():
                for name in ("1930", "cybercrime.gov.in", "sancharsaathi.gov.in"):
                    assert (name in said) == (name in text), (language, key, name)
                assert "|" not in said and not (is_label and said[-1] in ".।"), (language, key)
    for said in SCAMS["story"]["unclear"].values():
        assert "1930" in re.split(r"(?<=[.!?।])\s+", said)[0]


def test_people_see_the_privacy_line_and_1930_first():
    letter = (STATIC / "letter" / "index.html").read_text(encoding="utf-8")
    assert letter.index("letter.privacy") < letter.index('id="choose"')
    story = (STATIC / "story" / "index.html").read_text(encoding="utf-8")
    assert story.index("story.privacy") < story.index('id="record"')
    assert story.index('href="tel:1930"') < story.index('id="complaint"')


def test_every_page_chooses_its_colours_before_it_is_drawn():
    """Without this, a dark page would flash white, or stay white."""
    pages = list(STATIC.rglob("*.html"))
    assert len(pages) == 11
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


def test_the_example_letter_is_up_to_date():
    """If this fails, run: python -m app.examples"""
    letter = json.loads((STATIC / "examples" / "letter.json").read_text(encoding="utf-8"))
    risk = letter["risk"]
    assert "MADE-UP EXAMPLE" in letter["text"]
    assert risk["signals"].keys() == LETTER_QUESTIONS.keys()
    now = score_letter(risk["signals"])
    assert (now["level"], now["reasons"]) == (risk["level"], risk["reasons"])
    assert risk["level"] == "high"
    assert letter["summary"].keys() == WARNINGS.keys() and all(letter["summary"].values())
    assert letter["spoken"] == {language: spoken_warning(language) for language in WARNINGS}
    assert (STATIC / "examples" / "letter.jpg").is_file()
    sounds = {file.stem for file in (STATIC / "examples").glob("*.mp3")}
    assert sounds == WARNINGS.keys() | {"story"}


def test_the_example_story_is_up_to_date():
    """If this fails, run: python -m app.examples"""
    story = json.loads((STATIC / "examples" / "story.json").read_text(encoding="utf-8"))
    assert story["language"] == STORY_LANGUAGE
    assert story["lost"] == "money"
    assert story["complaint"].endswith(story["text"])
    assert set(story["missing"]) <= set(NEEDED[story["lost"]])
    assert story["translation"].keys() == WARNINGS.keys() - {"en-IN"}
    assert all("54" in text for text in story["translation"].values())


def test_the_recorded_run_is_up_to_date():
    """If this fails, run: python -m app.recording "where you are" """
    run = json.loads((STATIC / "how" / "run.json").read_text(encoding="utf-8"))
    assert run["weights"] == {name: signal.weight for name, signal in SIGNALS.items()}
    assert run["levels"] == {"medium": MEDIUM, "high": HIGH}
    assert [line["text"] for line in run["lines"]] == [text for _, text in RECORDED_LINES]
    with wave.open(str(STATIC / "how" / "call.wav")) as sound:
        assert round(sound.getnframes() / sound.getframerate(), 2) == run["seconds"]
    readme = (STATIC.parent / "README.md").read_text(encoding="utf-8")
    for part in ("p50", "p95"):
        assert f"{run['times']['clip'][part] / 1000:.2f} seconds" in readme
    for name, steps in run["runs"].items():
        for step in steps:
            if step["checked_by"] == "prism":  # the page works the sum out again
                again = score_risk(step["risk"]["signals"])["score"]
                assert again <= step["risk"]["score"] + 0.002  # the saved signs are rounded
            else:
                assert step["risk"]["level"] != "high", name


def test_the_steps_of_the_demo_videos_are_in_order():
    """If a video changes, look up in which second each step starts."""
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for name, seconds, most in (("story", 25, 8), ("phone", 59, 8), ("full", 237, 45)):
        slide = page.split(f'<video id="{name}"')[1].split("</article>")[0]
        steps = [
            float(second)
            for second in re.findall(r'<li><button type="button" value="([\d.]+)"', slide)
        ]
        assert len(steps) == 4 and steps == sorted(steps) and steps[-1] < seconds, name
        video = STATIC / "demo" / f"{name}.mp4"
        assert video.stat().st_size < most * 1_000_000, name  # people watch it on mobile data
        assert video.read_bytes()[:4096].count(b"moov") == 1, (
            name
        )  # so it plays before it is loaded


def test_the_tour_has_its_words_and_things_to_point_at():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    steps = re.findall(
        r'^  \["([#.])([\w-]+)", "(\w+)"\],$',
        (STATIC / "tour.js").read_text(encoding="utf-8"),
        re.M,
    )
    assert len(steps) == 7
    for kind, name, words in steps:
        assert re.search(rf'id="{name}"' if kind == "#" else rf'class="[^"]*\b{name}\b', page), name
        assert {words, f"{words}Text"} <= SITE["en-IN"].keys()
    assert {"next", "back", "done"} <= SITE["en-IN"].keys()


def test_the_android_app_on_the_site_is_the_one_the_page_describes():
    """If this fails, see "Put a new version on the website" in android/README.md."""
    file = STATIC / "app" / "HangUp.apk"
    with zipfile.ZipFile(file) as app:
        assert app.testzip() is None
        assert {"AndroidManifest.xml", "classes.dex"} <= set(app.namelist())
        built = app.read("AndroidManifest.xml")
    manifest = (STATIC.parent / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
    version = re.search(r'versionName="([\d.]+)"', manifest).group(1)
    assert any(version.encode(code) in built for code in ("utf-8", "utf-16-le"))
    page = (STATIC / "app" / "index.html").read_text(encoding="utf-8")
    assert f"HangUp {version}, {file.stat().st_size / 1000:.0f} KB" in page


def test_the_install_steps_name_the_buttons_of_the_app():
    """The app is in English, so the names in quotation marks stay in English in every language."""
    source = STATIC.parent / "android" / "src" / "in" / "scamshield" / "app" / "MainActivity.java"
    java = source.read_text(encoding="utf-8")
    phone = {"Download anyway", "Install", "Downloaded apps", "Restricted setting"}
    phone |= {"Allow restricted settings"}  # these belong to Android and the browser
    for key, english in APP["en-IN"].items():
        names = re.findall(r"“([^”]+)”", english)
        for language, words in APP.items():
            assert sorted(re.findall(r"“([^”]+)”", words[key])) == sorted(names), (language, key)
        for name in set(names) - phone:
            assert f'"{name}"' in java, name
    # Nobody should learn to switch off a protection because of us.
    assert "leave this protection on" in APP["en-IN"]["playText"]


def test_the_call_for_visitors_is_up_to_date():
    """If this fails, run: python -m app.family_call"""
    folder = STATIC / "family"
    run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert [line["text"] for line in run["lines"]] == [text for _, text in FAMILY_LINES]
    assert {line["who"] for line in run["lines"]} == {"caller", "mother"}
    steps = run["steps"]
    assert until_red(steps) == steps and steps[run["asked"]]["risk"]["level"] == "medium"
    for step in steps:  # with today's weights and limits it would look the same
        again = score_risk(step["risk"]["signals"])["score"]
        assert again <= step["risk"]["score"] + 0.002  # the saved signs are rounded
        assert (
            step["risk"]["level"]
            == ("low", "medium", "high")[
                (step["risk"]["score"] >= MEDIUM) + (step["risk"]["score"] >= HIGH)
            ]
        )
        assert set(step["risk"]["reasons"]) <= ENGLISH["reasons"].keys()
    assert all(step["risk"]["ask"]["id"] in SCAMS["questions"] for step in steps[run["asked"] : -1])
    assert run["guardian"].keys() == STRINGS.keys()
    for language, given in run["guardian"].items():
        assert given["summary"] and len(given["lines"]) == len(steps) - run["asked"], language
    assert {file.stem for file in folder.glob("*.mp3")} == STRINGS.keys() | {"asha"}
    with wave.open(str(folder / "call.wav")) as sound:
        assert round(sound.getnframes() / sound.getframerate(), 2) == run["seconds"]


def test_a_visitor_gets_time_to_decide():
    def call(*levels):
        return [{"risk": {"level": level}} for level in levels]

    yellow = ["medium"] * FEWEST_YELLOW
    assert until_red(call("low", *yellow, "high", "high")) == call("low", *yellow, "high")
    for levels in (
        ["low", *yellow],  # never red
        [*yellow, "high"],  # never calm
        ["low", *yellow[1:], "high"],
        ["low", *yellow, "low", "high"],
    ):
        assert until_red(call(*levels)) is None, levels


def test_the_how_page_knows_every_sign_and_the_real_time_limits():
    script = (STATIC / "how" / "how.js").read_text(encoding="utf-8")
    page = (STATIC / "how" / "index.html").read_text(encoding="utf-8")
    assert all(f"  {name}: " in script for name in SIGNALS)
    assert f"Saaras takes more than {SPEECH_SECONDS} seconds" in page
    assert f"Prism takes more than {DECISION_SECONDS} seconds" in page
    assert f"It gets {SECOND_SECONDS} seconds" in page
    assert f"fails {FAILURES} times in a row" in page
    assert f"rest for {REST_SECONDS:.0f} seconds" in page
    assert f"after {KEEP_SECONDS:.0f} seconds" in page
    readme = (STATIC.parent / "README.md").read_text(encoding="utf-8")
    assert f"Saaras takes more than {SPEECH_SECONDS} seconds" in readme
    assert f"Prism takes more than {DECISION_SECONDS} seconds" in readme
    assert f"a limit of {SECOND_SECONDS} seconds" in readme


def test_every_language_has_all_the_wording():
    for language, words in STRINGS.items():
        assert words.keys() == ENGLISH.keys(), language
        for key, text in words.items():
            assert text, (language, key)
            if isinstance(text, list):
                assert len(text) == len(ENGLISH[key]), (language, key)


def test_the_other_pages_have_all_the_wording():
    """A missing sentence for guardians would silently stop an alert."""
    for wording in (GUARDIAN, FAMILY, APP, SITE):
        assert wording.keys() == STRINGS.keys()
        for language, words in wording.items():
            assert words.keys() == wording["en-IN"].keys(), language
            assert all(words.values()), language


def test_names_stay_in_every_translation():
    for wording in (STRINGS, GUARDIAN, FAMILY, APP, SITE):
        for language, words in wording.items():
            for key, english in wording["en-IN"].items():
                if isinstance(english, str):
                    names, kept = (re.findall(r"{\w+}", text) for text in (english, words[key]))
                    assert sorted(kept) == sorted(names), (language, key)


def test_every_reason_is_translated():
    """If this fails, add the new reason from app/risk.py to static/strings.json."""
    for language, words in STRINGS.items():
        assert words["reasons"].keys() == {signal.reason for signal in SIGNALS.values()}, language
