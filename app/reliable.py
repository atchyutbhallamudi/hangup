"""Keeps a call moving when Sarvam is slow or broken.

Every request has a time limit, and all of them together fit in one clip. So the check never falls
behind the call. A model that keeps failing gets a short rest, so that nobody waits for it in vain.
If Prism does not answer, the backups in app/backup.py take over.
"""

import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable
from math import ceil

from httpx import HTTPError
from sarvamai.core.api_error import ApiError

from app.access import CLIP_SECONDS
from app.backup import check_words
from app.guardians import FIND_SECONDS
from app.risk import score_risk

SPEECH_SECONDS = 2  # Saaras usually needs half a second. Nothing can replace it, so we ask twice.
SPEECH_TRIES = 2
DECISION_SECONDS = 1.5  # Prism usually needs a third of a second
SECOND_SECONDS = 1.25  # so does Sarvam 105B, which stands in for Prism
FAILURES = 3  # this many in a row, and the model rests
# Shorter than a clip, so a single call still gets a new try with every clip.
REST_SECONDS = 5.0
KEEP_SECONDS = 45.0  # how long words can wait for the next clip
KEEP_TIMES = 500


class Unavailable(Exception):
    """Sarvam did not answer in time, or it is resting. The message is shown to the person."""


PROBLEMS = (Unavailable, ApiError, HTTPError)


class Times:
    """How long something took, most recently. Only numbers, never what was said."""

    def __init__(self):
        self._seconds: deque[float] = deque(maxlen=KEEP_TIMES)

    def add(self, seconds: float) -> None:
        self._seconds.append(seconds)

    def percentile(self, percent: int) -> int | None:
        """In milliseconds. 95 means that 95 of 100 were at least this fast."""
        if not self._seconds:
            return None
        ranked = sorted(self._seconds)
        return round(ranked[ceil(len(ranked) * percent / 100) - 1] * 1000)

    def report(self) -> dict:
        return {
            "count": len(self._seconds),
            "p50": self.percentile(50),
            "p95": self.percentile(95),
        }


class Step:
    """One model: its time limit, its rest after several failures (a circuit breaker), its times."""

    def __init__(self, name: str, seconds: float, tries: int = 1, clock=time.monotonic):
        self.times = Times()  # with the failed tries, so that slow ones are not hidden
        self.failed = 0
        self.refused = 0  # answered at once, because the model was resting
        self._name = name
        self._seconds = seconds
        self._tries = tries
        self._clock = clock
        self._in_a_row = 0
        self._rests_until = 0.0
        self._checking = False  # one request is finding out if the model works again

    @property
    def resting(self) -> bool:
        return self._in_a_row >= FAILURES

    async def run[T](self, ask: Callable[[], Awaitable[T]]) -> T:
        checking = self.resting
        if checking:
            if self._checking or self._clock() < self._rests_until:
                self.refused += 1
                raise Unavailable(f"{self._name} is not answering at the moment.")
            self._checking = True
        try:
            answer = await self._ask(ask)
        except (TimeoutError, HTTPError) as error:
            self._count_failure()
            raise Unavailable(f"{self._name} did not answer in time.") from error
        except ApiError as error:
            # "Wrong key" or "no credits" is an answer too, and a rest would not change it.
            if is_broken(error.status_code):
                self._count_failure()
            else:
                self._in_a_row = 0
            raise
        else:
            self._in_a_row = 0
            return answer
        finally:  # also when the phone hung up and this request was cancelled
            if checking:
                self._checking = False

    async def _ask[T](self, ask: Callable[[], Awaitable[T]]) -> T:
        """Ask as often as allowed, and note how long each try took."""
        for tries_left in reversed(range(self._tries)):
            began = self._clock()
            try:
                async with asyncio.timeout(self._seconds):
                    answer = await ask()
            except (TimeoutError, HTTPError):
                self.failed += 1
                self.times.add(self._clock() - began)
                if not tries_left:
                    raise
            except ApiError as error:
                self.failed += is_broken(error.status_code)
                self.times.add(self._clock() - began)
                raise
            else:
                self.times.add(self._clock() - began)
                return answer
        raise AssertionError("a step needs at least one try")

    def _count_failure(self) -> None:
        """Once for each clip, or two clips of one caller could start a rest for everyone."""
        self._in_a_row += 1
        if self.resting:
            self._rests_until = self._clock() + REST_SECONDS

    def report(self) -> dict:
        return {
            **self.times.report(),
            "failed": self.failed,
            "refused": self.refused,
            "resting": self.resting,
        }


def is_broken(status: int | None) -> bool:
    """True for errors that go away by themselves, such as an overload."""
    return status is None or status in (408, 429) or status >= 500


class Reliable:
    """A detection service with time limits and backups. "second" is a SecondOpinion or None."""

    def __init__(self, service, second=None, clock=time.monotonic):
        self._service = service
        self._second = second
        self.speech = Step("Speech recognition", SPEECH_SECONDS, SPEECH_TRIES, clock)
        self.decision = Step("The scam check", DECISION_SECONDS, clock=clock)
        self.second = Step("The second scam check", SECOND_SECONDS, clock=clock)

    async def transcribe(self, audio: bytes, content_type: str, history: str) -> tuple[str, str]:
        return await self.speech.run(lambda: self._service.transcribe(audio, content_type, history))

    async def detect_signals(self, transcript: str) -> dict[str, float]:
        return await self.decision.run(lambda: self._service.detect_signals(transcript))

    async def judge(self, transcript: str) -> tuple[dict, str]:
        """The risk and who found it: "prism", "sarvam-105b" or "words".

        If nobody can tell, this raises the error from Prism. The phone must not look calm about
        words that nobody has checked.
        """
        if not transcript:
            return score_risk({}), "prism"
        try:
            return score_risk(await self.detect_signals(transcript)), "prism"
        except PROBLEMS as problem:
            if self._second:
                try:
                    risk = await self.second.run(lambda: self._second.ask(transcript))
                except PROBLEMS:
                    risk = None
                if risk:
                    return risk, "sarvam-105b"
            if risk := check_words(transcript):
                return risk, "words"
            raise problem


class Unscored:
    """Words that we heard but could not check. The next clip of the same call brings them back.

    The phone only learns the words of a clip that was checked, so without this they would be lost.
    """

    def __init__(self):
        self._words: dict[str, tuple[str, asyncio.TimerHandle]] = {}

    def of(self, call: str) -> str:
        return self._words[call][0] if call in self._words else ""

    def keep(self, call: str, words: str) -> None:
        self.forget(call)
        if call and words:
            timer = asyncio.get_running_loop().call_later(KEEP_SECONDS, self.forget, call)
            self._words[call] = (words, timer)

    def forget(self, call: str) -> None:
        if call in self._words:
            self._words.pop(call)[1].cancel()


# The guardians are looked up after the check, so that has to fit in too.
SLOWEST = SPEECH_SECONDS * SPEECH_TRIES + DECISION_SECONDS + SECOND_SECONDS + FIND_SECONDS
assert SLOWEST < CLIP_SECONDS
