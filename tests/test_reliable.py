"""What happens when Sarvam is slow or broken. Nothing here calls Sarvam."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from httpx import ConnectError
from sarvamai.core.api_error import ApiError

from app import main, reliable
from app.access import CLIP_SECONDS
from app.reliable import FAILURES, REST_SECONDS, Reliable, Step, Times, Unavailable

client = TestClient(main.app)
CLIP = {"file": ("clip", b"fake audio", "audio/webm")}
CALL = "a" * 32
SCAM = "This is the CBI. You are under digital arrest. Transfer your money to a safe account."


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


class Sarvam:
    """Answers, fails or hangs, as the test wants."""

    def __init__(self, text: str = "Hello"):
        self.text = text
        self.problem: Exception | str | None = None
        self.deaf: Exception | str | None = None
        self.asked = 0

    async def _act(self, problem):
        if problem == "hang":
            await asyncio.sleep(60)
        if problem:
            raise problem

    async def transcribe(self, audio, content_type, history):
        self.asked += 1
        await self._act(self.deaf)
        return self.text, "hi-IN"

    async def detect_signals(self, transcript):
        self.asked += 1
        await self._act(self.problem)
        return {}

    async def ask(self, transcript):
        return await self.detect_signals(transcript) or {"level": "low", "score": 0}


async def fails(step: Step, error: Exception) -> None:
    async def ask():
        raise error

    with pytest.raises(type(error) if isinstance(error, ApiError) else Unavailable):
        await step.run(ask)


async def works() -> str:
    return "answer"


@pytest.fixture
def quick(monkeypatch):
    """Short time limits, so that the tests do not wait."""
    for name in ("SPEECH_SECONDS", "DECISION_SECONDS", "SECOND_SECONDS"):
        monkeypatch.setattr(reliable, name, 0.02)


@pytest.fixture
def server(quick, monkeypatch):
    """The web server with a Sarvam that the test controls, and no second model."""
    sarvam = Sarvam(SCAM)
    monkeypatch.setattr(main, "detection", Reliable(sarvam))
    monkeypatch.setattr(main, "unscored", reliable.Unscored())
    monkeypatch.setattr(main, "clip_times", Times())
    return sarvam


def send(history: str = "", call: str = CALL, phone: str = "p" * 43):
    data = {"history": history, "call": call}
    return client.post("/api/analyze", files=CLIP, data=data, headers={"X-Phone-Key": phone})


def test_a_clip_is_always_answered_before_the_next_one_arrives():
    assert reliable.SLOWEST < CLIP_SECONDS
    assert REST_SECONDS < CLIP_SECONDS  # so every clip of a single call gets a new try


# One model


def test_a_slow_answer_is_cut_off_and_asked_for_again():
    asked = 0

    async def slow_then_quick():
        nonlocal asked
        asked += 1
        await asyncio.sleep(60 if asked == 1 else 0)
        return "answer"

    step = Step("Speech", 0.02, tries=2)
    assert asyncio.run(step.run(slow_then_quick)) == "answer"
    assert (asked, step.failed) == (2, 1)
    assert step.times.report()["count"] == 2  # the slow try is not hidden


def test_a_model_that_keeps_failing_gets_a_rest():
    async def story():
        clock = Clock()
        step = Step("Check", 1, clock=clock)
        for _ in range(FAILURES):
            await fails(step, ConnectError("no network"))
        assert step.resting

        with pytest.raises(Unavailable):  # nobody waits, and Sarvam is not asked
            await step.run(works)
        assert step.refused == 1

        clock.now += REST_SECONDS
        assert await step.run(works) == "answer"
        assert not step.resting

    asyncio.run(story())


def test_two_tries_for_one_clip_count_as_one_failure():
    async def story():
        step = Step("Speech", 1, tries=2)
        for _ in range(FAILURES - 1):
            await fails(step, ConnectError("no network"))
        assert (step.failed, step.resting) == (2 * (FAILURES - 1), False)
        await fails(step, ConnectError("no network"))
        assert step.resting

    asyncio.run(story())


def test_a_failed_check_after_the_rest_means_another_rest():
    async def story():
        clock = Clock()
        step = Step("Check", 1, clock=clock)
        for _ in range(FAILURES):
            await fails(step, ApiError(status_code=503))
        clock.now += REST_SECONDS
        await fails(step, ApiError(status_code=503))
        with pytest.raises(Unavailable):
            await step.run(works)

    asyncio.run(story())


def test_after_the_rest_only_one_request_finds_out_if_it_works():
    async def story():
        clock = Clock()
        step = Step("Check", 1, clock=clock)
        for _ in range(FAILURES):
            await fails(step, ApiError(status_code=500))
        clock.now += REST_SECONDS
        gate = asyncio.Event()

        async def waits():
            await gate.wait()
            return "answer"

        first = asyncio.create_task(step.run(waits))
        await asyncio.sleep(0)
        with pytest.raises(Unavailable):
            await step.run(works)
        # The phone hangs up. The next request must be able to try again.
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert await step.run(works) == "answer"

    asyncio.run(story())


def test_success_starts_the_count_again():
    async def story():
        step = Step("Check", 1)
        for _ in range(FAILURES * 2):
            await fails(step, ConnectError("no network"))
            await step.run(works)
        assert not step.resting

    asyncio.run(story())


@pytest.mark.parametrize("status", [400, 402, 403])
def test_a_rest_does_not_help_against_a_wrong_key(status):
    async def story():
        step = Step("Check", 1)
        for _ in range(FAILURES * 2):
            await fails(step, ApiError(status_code=status))
        assert not step.resting

    asyncio.run(story())


def test_percentiles():
    times = Times()
    assert times.report() == {"count": 0, "p50": None, "p95": None}
    for milliseconds in range(1, 101):
        times.add(milliseconds / 1000)
    assert times.report() == {"count": 100, "p50": 50, "p95": 95}


# A whole clip


def test_the_second_model_answers_when_prism_does_not(quick):
    prism, second = Sarvam(), Sarvam()
    prism.problem = "hang"
    risk, checked_by = asyncio.run(Reliable(prism, second).judge("Hello"))
    assert (risk["level"], checked_by) == ("low", "sarvam-105b")


def test_a_strange_answer_from_the_second_model_is_not_a_check(quick):
    class Strange(Sarvam):
        async def ask(self, transcript):
            return None

    prism = Sarvam()
    prism.problem = "hang"
    detector = Reliable(prism, Strange())
    assert asyncio.run(detector.judge(SCAM))[1] == "words"
    with pytest.raises(Unavailable):
        asyncio.run(detector.judge("Hello"))


@pytest.mark.parametrize("problem", ["hang", ConnectError("x"), ApiError(status_code=500)])
def test_the_words_still_warn_when_no_model_answers(server, problem):
    server.problem = problem
    result = send().json()
    assert (result["risk"]["level"], result["checked_by"]) == ("medium", "words")
    assert result["risk"]["ask"]


def test_an_unchecked_clip_is_never_shown_as_calm(server):
    server.text = "Hello, how are you?"
    server.problem = "hang"
    assert send().status_code == 502


def test_words_that_nobody_checked_come_back_with_the_next_clip(server):
    server.problem = "hang"
    for server.text in ("Hello.", "This is Ravi."):
        assert send().status_code == 502
    server.problem, server.text = None, "From the courier."
    result = send().json()
    assert result["transcript"] == "Hello.\nThis is Ravi.\nFrom the courier."
    assert result["text"] == "From the courier."
    # The phone knows them now, so they must not come twice.
    server.text = "Bye."
    assert send(result["transcript"]).json()["transcript"].count("Ravi") == 1


def test_unchecked_words_stay_in_their_own_call(server):
    server.problem, server.text = "hang", "Hello."
    send()
    send(call="")  # without a call id we cannot know where they belong
    server.problem, server.text = None, "Good morning."
    assert send(call="b" * 32).json()["transcript"] == "Good morning."
    assert send(call="").json()["transcript"] == "Good morning."
    assert send(phone="q" * 43).json()["transcript"] == "Good morning."
    assert send().json()["transcript"] == "Hello.\nGood morning."


def test_unchecked_words_are_wiped_after_a_while(monkeypatch):
    monkeypatch.setattr(reliable, "KEEP_SECONDS", 0.01)

    async def story():
        unscored = reliable.Unscored()
        unscored.keep(CALL, "Hello.")
        assert unscored.of(CALL) == "Hello."
        await asyncio.sleep(0.05)
        assert unscored.of(CALL) == ""

    asyncio.run(story())


def test_without_speech_the_phone_hears_quickly_that_nothing_was_checked(server):
    server.deaf = "hang"
    response = send()
    assert response.status_code == 502
    assert "did not answer in time" in response.json()["detail"]
    assert client.get("/api/timings").json()["clip"]["count"] == 1  # failures count too


def test_the_timings_have_numbers_and_no_words(server):
    header = send().headers["server-timing"]
    assert [part.split(";")[0] for part in header.split(", ")] == [
        "speech",
        "decision",
        "guardians",
        "clip",
    ]
    report = client.get("/api/timings")
    assert report.json()["steps"].keys() == {"speech", "decision", "second"}
    assert report.json()["steps"]["speech"]["count"] == 1
    assert report.json()["clip"]["count"] == 1
    assert "CBI" not in report.text
