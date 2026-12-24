"""Checks the accuracy test itself, with fake answers."""

import asyncio

from app.sarvam import MockDetectionService
from tests.accuracy import count_alarms, score_folder


class ForgetfulDetector:
    """Sees a scam only in the first two lines, like a call that turns ordinary later."""

    async def detect_signals(self, transcript):
        return {"threat": 1.0, "secrecy": 1.0} if len(transcript.splitlines()) <= 2 else {}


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
