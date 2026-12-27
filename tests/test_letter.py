import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from app import letter, main
from app.letter import LETTER, QUESTIONS, LetterService, MockLetterService, Unreadable, score_letter
from app.radar import PICK
from app.reliable import Unavailable
from app.risk import SIGNALS

client = TestClient(main.app)
PHOTO = b"\xff\xd8\xff fake photo"


def send(data=PHOTO, **fields):
    return client.post("/api/letter", files={"file": ("letter", data)}, data=fields)


def signs(**found):
    return dict.fromkeys(QUESTIONS, 0.03) | {LETTER: 0.9} | found


def use(monkeypatch, **methods):
    """The mock service, with some of its methods replaced."""
    service = MockLetterService()
    for name, result in methods.items():

        async def answer(*_, result=result):
            if isinstance(result, Exception):
                raise result
            return result

        setattr(service, name, answer)
    monkeypatch.setattr(main, "letters", service)


def test_the_questions_have_the_names_that_the_score_knows():
    assert QUESTIONS.keys() == SIGNALS.keys()


def test_a_trick_that_wants_one_thing_is_red():
    for want in ("threat", "secrecy", "payment", "credentials"):
        assert score_letter(signs(trick=0.97, **{want: 0.7}))["level"] == "high"


def test_a_trick_that_wants_nothing_yet_is_yellow():
    assert score_letter(signs(trick=0.93))["level"] == "medium"


def test_a_strict_letter_from_a_real_office_is_calm():
    # What Prism answers for a court summons or a police notice to appear.
    assert score_letter(signs(authority=0.97, threat=0.3))["level"] == "low"


def test_a_scam_is_only_named_when_the_letter_is_red():
    named = {PICK + "digital-arrest": 0.95}
    red = score_letter(signs(trick=0.97, secrecy=0.9) | named)
    assert red["match"]["id"] == "digital-arrest"
    assert score_letter(signs(trick=0.93) | named)["match"] is None


def test_a_letter_is_read_explained_and_scored():
    answer = send(language="hi-IN").json()
    assert answer["text"] == MockLetterService.TEXT
    assert answer["summary"]
    assert answer["risk"]["level"] == "high"
    assert "Demands secrecy or says not to hang up" in answer["risk"]["reasons"]


@pytest.mark.parametrize(
    "data, status", [(b"", 400), (b"GIF89a", 415), (b"<html>", 415), (b"%PDF-1.7", 200)]
)
def test_only_photos_and_pdfs_are_accepted(data, status):
    assert send(data).status_code == status


def test_a_huge_file_is_rejected(monkeypatch):
    monkeypatch.setattr("app.letter_api.MAX_LETTER_BYTES", 8)
    assert send().status_code == 413


def test_an_unknown_language_is_rejected():
    assert send(language="fr-FR").status_code == 422


@pytest.mark.parametrize("pages", [[], [""], ["  \n "], ["x" * (letter.MAX_LETTER_CHARS + 1)]])
def test_words_that_nobody_checked_never_look_calm(monkeypatch, pages):
    use(monkeypatch, read=pages, find_signs=signs())
    answer = send()
    assert answer.status_code == 422
    assert "risk" not in answer.json()


def test_ordinary_pages_cannot_hide_a_page_with_a_scam(monkeypatch):
    async def find_signs(text):
        return signs(trick=0.97, payment=0.9) if text == "Pay to get your prize" else signs()

    use(monkeypatch, read=["Electricity bill", "Pay to get your prize", ""])
    main.letters.find_signs = find_signs
    assert send().json()["risk"]["level"] == "high"


def test_a_picture_without_a_letter_never_looks_calm(monkeypatch):
    use(monkeypatch, find_signs=signs(letter=0.1))
    assert send().status_code == 422


def test_a_scam_in_an_odd_layout_still_warns(monkeypatch):
    use(monkeypatch, find_signs=signs(letter=0.1, trick=0.97, payment=0.9))
    assert send().json()["risk"]["level"] == "high"


def test_the_result_arrives_even_without_the_summary(monkeypatch):
    use(monkeypatch, explain=Unavailable("busy"))
    answer = send().json()
    assert answer["summary"] == ""
    assert answer["risk"]["level"] == "high"


def test_a_failed_check_is_an_error_and_not_a_calm_answer(monkeypatch):
    for problem in (Unavailable("busy"), ApiError(status_code=500, body="")):
        use(monkeypatch, find_signs=problem)
        assert send().status_code == 502


def test_a_slow_check_ends(monkeypatch):
    async def forever(*_):
        await asyncio.sleep(60)

    use(monkeypatch)
    main.letters.find_signs = forever
    monkeypatch.setattr(letter, "CHECK_SECONDS", 0.05)
    assert send().status_code == 502


def test_a_letter_needs_an_access_code_and_counts_as_used_time(monkeypatch):
    counted = []
    monkeypatch.setattr(main.usage, "take_clip", lambda person: counted.append(person))
    monkeypatch.setattr(
        main,
        "settings",
        SimpleNamespace(needs_code=True, code_secret="s" * 32, blocked=frozenset()),
    )
    assert send().status_code == 401
    assert not counted
    code = main.make_code("s" * 32, "Amma", 5)
    answer = client.post(
        "/api/letter", files={"file": ("a", PHOTO)}, headers={"X-Access-Code": code}
    )
    assert answer.status_code == 429  # take_clip said there is no time left
    assert counted[0].name == "AMMA"


def test_the_spoken_warning_is_in_the_chosen_language():
    answer = client.post("/api/letter/warning", json={"language": "ta-IN"}).json()
    assert answer["text"] == letter.spoken_warning("ta-IN")
    assert answer["audio"] is None


class FakeReader:
    """Stands in for Document AI."""

    def __init__(self, *statuses, error=None):
        self.statuses, self.error = list(statuses), error

    async def parse(self, **_):
        if self.error:
            raise self.error
        return SimpleNamespace(job_id="1")

    async def get_status(self, job_id):
        return SimpleNamespace(status=self.statuses.pop(0))

    async def get_results(self, job_id):
        blocks = [SimpleNamespace(text=text) for text in ("NOTICE ", None, "Pay today")]
        page = SimpleNamespace(blocks=blocks)
        return SimpleNamespace(documents=[SimpleNamespace(pages=[page])])


def read_with(monkeypatch, reader):
    monkeypatch.setattr(letter, "POLL_SECONDS", 0)
    service = LetterService("no key")
    service._client = SimpleNamespace(doc_ai=reader)
    return asyncio.run(service.read(PHOTO, "image/jpeg"))


def test_reading_waits_until_the_letter_is_ready(monkeypatch):
    reader = FakeReader("pending", "running", "completed")
    assert read_with(monkeypatch, reader) == ["NOTICE\nPay today"]


def test_a_file_that_cannot_be_read_says_so(monkeypatch):
    for reader in (
        FakeReader("failed"),
        FakeReader("rejected"),
        FakeReader("partially_completed"),
        FakeReader(error=ApiError(status_code=400, body="")),
    ):
        with pytest.raises(Unreadable):
            read_with(monkeypatch, reader)


def test_a_wrong_key_is_not_blamed_on_the_photo(monkeypatch):
    with pytest.raises(ApiError):
        read_with(monkeypatch, FakeReader(error=ApiError(status_code=401, body="")))


def test_reading_gives_up_after_a_while(monkeypatch):
    monkeypatch.setattr(letter, "READ_SECONDS", 0.05)
    with pytest.raises(Unavailable):
        read_with(monkeypatch, FakeReader(*["running"] * 1_000_000))
