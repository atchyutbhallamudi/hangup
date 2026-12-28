"""Guardians: one or two family members who help when the app is not sure about a call.

They get an alert, a short summary and the script from then on, and they can turn the call red.
A call lives only in memory, and its words are wiped when it ends.
"""

import asyncio
import hmac
import logging
import secrets
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections import Counter
from collections.abc import AsyncIterator, Coroutine
from dataclasses import dataclass, field
from hashlib import sha256

from app.access import today_in_india
from app.family_voice import make_warning
from app.store import Guardian, Voice

MOST_GUARDIANS = 2
INVITE_SECONDS = 60 * 60
ANSWER_SECONDS = 60  # after this, the protected person is told to hang up and call back
CALL_OVER_SECONDS = 45  # no new clip for this long means that the call is over
FORGET_SECONDS = 10 * 60  # how long guardians can still see how a finished call ended
FIND_SECONDS = 1  # a slow database must not hold up a warning
HELP_SECONDS = 5  # after this, guardians get the English words instead of a translation
RETRY_SECONDS = 10  # some guardian pages ask often, so a failed translation waits a little
MOST_HELPERS = 4  # for one call at the same time, so that one family cannot hold up another
MOST_PAGES = 3  # open at the same time for one guardian. A newer one closes the oldest.
PAGE_SECONDS = 60 * 60  # then the page must connect again, so its key is checked again
MOST_HELPERS_IN_ALL = 12  # for all calls, so that guardians never slow down the scam check
VOICES_A_DAY = 10  # recordings of one family, because each one costs credits
VOICES_A_DAY_IN_ALL = 100  # because one access code can start several families
VOICE_SECONDS = 3  # to look up a family's voice. After this, the usual voice speaks.

logger = logging.getLogger("uvicorn.error")


class Refused(Exception):
    """The message is shown to the person."""


def fingerprint(key: str) -> str:
    """Saved instead of the key itself, so a leaked database opens nothing."""
    return sha256(key.encode()).hexdigest()[:32]


@dataclass
class Call:
    id: str
    people: asyncio.Task[list[Guardian]]
    asked: float | None = None  # when the guardians were first alerted
    level: str = "low"  # the highest so far
    reasons: list[str] = field(default_factory=list)
    match: dict | None = None  # the reported scam it looks like. "sure" is false for a guess.
    dodged: bool = False  # the caller avoided the question that the app suggested
    before: str = ""  # everything up to the first alert, for the summary
    lines: list[str] = field(default_factory=list)  # what was said from then on
    choices: dict[str, tuple[str, bool]] = field(default_factory=dict)  # id: (name, is it a scam)
    gone: set[str] = field(default_factory=set)  # guardians removed during this call
    helped: dict[tuple[str, str], str] = field(default_factory=dict)  # summaries and translations
    failed: dict[tuple[str, str], float] = field(default_factory=dict)  # and when to try again
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    helpers: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(MOST_HELPERS))
    timer: asyncio.TimerHandle | None = None
    over: bool = False
    hung_up: bool = False  # the phone said so. A call that only went quiet may still go on.

    def answer(self) -> dict | None:
        """What the protected person's phone should know. None means nobody was asked."""
        if self.asked is None:
            return None
        for wanted, word in ((True, "scam"), (False, "fine")):  # if they disagree, scam wins
            for name, scam in self.choices.values():
                if scam is wanted:
                    return {"answer": word, "name": name}
        waited = time.monotonic() - self.asked
        return {"answer": "asked" if waited < ANSWER_SECONDS else "nobody", "name": ""}

    def wipe(self) -> None:
        self.before = ""
        self.lines.clear()
        self.helped.clear()
        self.failed.clear()


@dataclass(eq=False)
class Page:
    """A guardian's open page, which waits to hear that something changed."""

    person: str
    news: asyncio.Event = field(default_factory=asyncio.Event)
    closed: bool = False

    def close(self) -> None:
        self.closed = True
        self.news.set()


class Guardians:
    def __init__(self, store, push, briefing, secret: str, wording: dict[str, dict], voices=None):
        self.store = store
        self.push = push
        self._briefing = briefing
        self._secret = secret.encode()
        self._wording = wording
        self._voices = voices  # makes a warning from a recording
        self._recorded: Counter[tuple] = Counter()  # (day, family): recordings
        self._calls: dict[str, Call] = {}  # the latest call of each family
        self._pages: dict[str, list[Page]] = {}  # open guardian pages of each family
        self._joining = asyncio.Lock()
        self._helpers = asyncio.Semaphore(MOST_HELPERS_IN_ALL)
        self._background: set[asyncio.Task] = set()

    # Linking

    def _sign(self, text: str) -> str:
        digest = hmac.digest(self._secret, b"invite:" + text.encode(), "sha256")
        return urlsafe_b64encode(digest[:18]).decode()

    def invite(self, family: str, ward: str) -> str:
        """A signed invitation. It works once, for an hour, and even if the server restarts."""
        name = urlsafe_b64encode(ward.encode()).decode().rstrip("=")
        text = f"{family}.{int(time.time()) + INVITE_SECONDS}.{secrets.token_urlsafe(9)}.{name}"
        return f"{text}.{self._sign(text)}"

    async def join(self, invite: str, name: str, language: str) -> tuple[str, str]:
        """Return the new guardian's secret key and the name of the person they guard."""
        text, _, signature = invite.rpartition(".")
        if not hmac.compare_digest(self._sign(text).encode(), signature.encode()):
            raise Refused("inviteWrong")
        family, ends, _, ward = text.split(".")
        if int(ends) < time.time():
            raise Refused("inviteOld")
        key = secrets.token_urlsafe(32)
        guardian = Guardian(
            id=secrets.token_hex(8),
            family=family,
            ward=urlsafe_b64decode(ward + "=" * (-len(ward) % 4)).decode(),
            name=name,
            language=language,
            key=fingerprint(key),
            invite=fingerprint(text),
        )
        async with self._joining:  # one at a time, so two people cannot take the last place
            if len(await self.store.family(family)) >= MOST_GUARDIANS:
                raise Refused("inviteFull")
            if not await self.store.add(guardian):
                raise Refused("inviteUsed")
        return key, guardian.ward

    async def remove(self, family: str, guardian_id: str) -> None:
        """It counts at once, also in a call that is going on."""
        await self.store.remove(family, guardian_id)
        if call := self._calls.get(family):
            call.gone.add(guardian_id)
            call.choices.pop(guardian_id, None)
        for page in self._pages.get(family, []):
            if page.person == guardian_id:
                page.close()
        self._tell(family)

    # A warning in a guardian's own voice

    async def record(self, person: Guardian, clip: bytes, language: str) -> str:
        """Make the warning from a recording, and keep only the warning. Return its sound."""
        today = today_in_india()
        for day, family in list(self._recorded):
            if day != today:
                del self._recorded[day, family]
        of_family, in_all = self._recorded[today, person.family], self._recorded.total()
        if of_family >= VOICES_A_DAY or in_all >= VOICES_A_DAY_IN_ALL:
            raise Refused("voiceMany")
        self._recorded[today, person.family] += 1
        sound = await make_warning(self._voices, clip, language)
        await self.store.set_voice(person, language, sound)
        return sound

    async def voice(self, family: str, language: str) -> Voice | None:
        async with asyncio.timeout(VOICE_SECONDS):
            return await self.store.family_voice(family, language)

    # During a call

    async def hear(self, family: str, call_id: str, heard: str, transcript: str, risk: dict):
        """Take in one scored clip. Return the guardians' answer so far, or None."""
        call = self._calls.get(family)
        if call is None or call.id != call_id:
            if call:
                self._forget(family, call)
            call = self._calls[family] = Call(call_id, self._find(family))
        if call.hung_up:  # this clip was still on its way
            return call.answer()
        if call.timer:
            call.timer.cancel()
        call.timer = asyncio.get_running_loop().call_later(
            CALL_OVER_SECONDS, self._finish, family, call
        )
        if call.asked is None:
            if risk["level"] == "low":
                return None
            if call.people.done() and call.people.exception():
                call.people = self._find(family)
            people = await asyncio.wait_for(asyncio.shield(call.people), FIND_SECONDS)
            if all(person.id in call.gone for person in people):
                return None
            call.asked = time.monotonic()
        if not call.before:  # the first alert, or the call went on after a long silence
            call.over = False
            call.before = transcript
        if heard:
            call.lines.append(heard)
        call.reasons = risk["reasons"] or call.reasons
        call.dodged = call.dodged or risk["dodged"]
        sure = risk["level"] == "high"
        if risk["match"] and (sure or not (call.match and call.match["sure"])):
            call.match = {**risk["match"], "sure": sure}
        if risk["level"] != "low" and call.level != "high" and risk["level"] != call.level:
            call.level = risk["level"]
            self._alert(call)
        self._tell(family)
        return call.answer()

    def _find(self, family: str) -> asyncio.Task[list[Guardian]]:
        """Look them up at the start of a call, so that they are known before they are needed."""
        return self._start(self.store.family(family))

    def _start(self, work: Coroutine) -> asyncio.Task:
        def done(task: asyncio.Task) -> None:
            self._background.discard(task)
            if not task.cancelled() and task.exception():
                logger.error("Guardians: %s", type(task.exception()).__name__)

        task = asyncio.create_task(work)
        self._background.add(task)
        task.add_done_callback(done)
        return task

    def _alert(self, call: Call) -> None:
        for person in call.people.result():
            if person.id not in call.gone:
                self._start(self._send(person, "alertRed" if call.level == "high" else "alertAsk"))

    async def _send(self, person: Guardian, kind: str) -> bool:
        if not person.push:
            return False
        words = self._wording[person.language]
        message = {
            "title": words[f"{kind}Title"].replace("{ward}", person.ward),
            "body": words[f"{kind}Body"].replace("{ward}", person.ward),
        }
        if await self.push.send(person.push, message):
            return True
        await self.store.stop_alerts(person)
        return False

    async def send_test(self, person: Guardian) -> bool:
        return await self._send(person, "alertTest")

    def answer(self, family: str, call_id: str) -> dict | None:
        call = self._calls.get(family)
        return call.answer() if call and call.id == call_id else None

    def end(self, family: str, call_id: str) -> None:
        call = self._calls.get(family)
        if call and call.id == call_id:
            call.hung_up = True
            self._finish(family, call)

    def _finish(self, family: str, call: Call) -> None:
        call.over = True
        call.wipe()
        self._tell_if_asked(family, call)
        if call.timer:
            call.timer.cancel()
        call.timer = asyncio.get_running_loop().call_later(
            FORGET_SECONDS, self._forget, family, call
        )

    def _forget(self, family: str, call: Call) -> None:
        call.wipe()
        if call.timer:
            call.timer.cancel()
        if self._calls.get(family) is call:
            del self._calls[family]
            self._tell_if_asked(family, call)

    # What a guardian sees and does

    async def read(self, person: Guardian, language: str) -> dict | None:
        call = self._calls.get(person.family)
        if call is None or call.asked is None:
            return None
        async with call.lock:  # two guardians must not pay for the same translation twice
            summary, *lines = await asyncio.gather(
                self._help(call, "summarise", call.before, language),
                *(self._help(call, "translate", line, language) for line in call.lines),
            )
        return {
            "id": call.id,
            "level": call.level,
            "reasons": call.reasons,
            "match": call.match,
            "dodged": call.dodged,
            "summary": summary,
            "lines": lines,
            "over": call.over,
            "choices": [
                {"name": name, "scam": scam, "you": guardian_id == person.id}
                for guardian_id, (name, scam) in call.choices.items()
            ],
        }

    async def _help(self, call: Call, job: str, text: str, language: str) -> str:
        """Ask Sarvam once for each text. If that fails, guardians still get the English words."""
        if not text or (job == "translate" and language == "en-IN"):
            return text
        known = (language, f"{job}:{text}")
        if known not in call.helped:
            instead = "" if job == "summarise" else text
            if time.monotonic() < call.failed.get(known, 0):
                return instead
            asked = False
            try:
                async with asyncio.timeout(HELP_SECONDS), call.helpers, self._helpers:
                    asked = True
                    answer = await getattr(self._briefing, job)(text, language)
            except Exception as error:  # a guardian must be able to decide without this
                logger.error("Guardians could not %s: %s", job, type(error).__name__)
                # A text that only waited for its turn may try again at once. After the call, its
                # words are already wiped.
                if asked and not call.over:
                    call.failed[known] = time.monotonic() + RETRY_SECONDS
                return instead
            if call.over:
                return ""
            call.helped[known] = answer
        return call.helped[known]

    def decide(self, person: Guardian, call_id: str, scam: bool) -> None:
        call = self._calls.get(person.family)
        if call is None or call.id != call_id or call.asked is None or call.over:
            raise Refused("callOver")
        if person.id in call.gone:  # removed while this answer was on its way
            raise Refused("callOver")
        call.choices[person.id] = (person.name, scam)
        self._tell(person.family)

    # Telling open pages at once

    def _tell(self, family: str) -> None:
        """Only that something changed. Each page then asks for the call itself."""
        for page in self._pages.get(family, []):
            page.news.set()

    def _tell_if_asked(self, family: str, call: Call) -> None:
        """Guardians must not learn about a call that they were never asked about."""
        if call.asked is not None:
            self._tell(family)

    async def news(self, person: Guardian) -> AsyncIterator[None]:
        """Yield once now, and then whenever this guardian's page should look again."""
        page = Page(person.id)
        pages = self._pages.setdefault(person.family, [])
        own = [other for other in pages if other.person == person.id and not other.closed]
        for other in own[: max(0, len(own) + 1 - MOST_PAGES)]:
            other.close()
        pages.append(page)
        page.news.set()  # it may have missed something while it was connecting
        ends = asyncio.get_running_loop().time() + PAGE_SECONDS
        try:
            while True:
                try:
                    async with asyncio.timeout_at(ends):
                        await page.news.wait()
                except TimeoutError:
                    return
                if page.closed:
                    return
                page.news.clear()  # several changes at once become one
                yield
        finally:
            pages.remove(page)
            if not pages and self._pages.get(person.family) is pages:
                del self._pages[person.family]
