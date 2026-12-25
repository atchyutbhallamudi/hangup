"""Checks the accuracy test itself, with fake answers."""

import asyncio

import pytest
from sarvamai.core.api_error import ApiError

from app.sarvam import MockDetectionService
from tests import accuracy
from tests.accuracy import ask_prism, count_alarms, score_folder


class ForgetfulDetector:
    """Sees a scam only in the first two lines, like a call that turns ordinary later."""

    async def detect_signals(self, transcript):
        signs = {"threat": 1.0, "secrecy": 1.0, "trick": 1.0}
        return signs if len(transcript.splitlines()) <= 2 else {}


def test_counts_caught_scams_and_false_alarms(tmp_path):
    (tmp_path / "scam-01.txt").write_text("\n".join(MockDetectionService.LINES), "utf-8")
    (tmp_path / "scam-02.txt").write_text("Hello, how are you?", "utf-8")
    (tmp_path / "normal-01.txt").write_text("Hi Amma, did you have lunch?", "utf-8")

    results = asyncio.run(score_folder(MockDetectionService(), tmp_path))
    assert count_alarms(results, "scam") == (1, 2)
    assert count_alarms(results, "normal") == (0, 1)


def test_every_line_finds_an_alarm_partway_through(tmp_path):
    (tmp_path / "normal-01.txt").write_text("one\ntwo\n\nthree\n", "utf-8")

    whole = asyncio.run(score_folder(ForgetfulDetector(), tmp_path))
    each = asyncio.run(score_folder(ForgetfulDetector(), tmp_path, every_line=True))
    assert count_alarms(whole, "normal") == (0, 1)
    assert count_alarms(each, "normal") == (1, 1)


class FailingDetector:
    """Fails once with the given status, then answers."""

    def __init__(self, status):
        self.errors = [ApiError(status_code=status)]

    async def detect_signals(self, transcript):
        if self.errors:
            raise self.errors.pop()
        return {"threat": 1.0}


def test_waits_when_rate_limited_but_not_for_other_errors(monkeypatch):
    monkeypatch.setattr(accuracy, "RETRY_SECONDS", 0)
    assert asyncio.run(ask_prism(FailingDetector(429), "hi")) == {"threat": 1.0}
    with pytest.raises(ApiError):
        asyncio.run(ask_prism(FailingDetector(402), "hi"))
