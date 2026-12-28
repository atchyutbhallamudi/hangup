"""Access codes: who may check calls, and for how long each day.

A code looks like AMMA-60-7K2P9QXD: a name, its minutes a day, and a signature from CODE_SECRET.
The server recognises its own signatures, so it keeps no list and codes still work after a restart.
"""

import hmac
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # without 0, O, 1, I and L, which are easy to mix up
SIGNATURE_LENGTH = 8  # about 850 billion possibilities, too many to guess over the internet
MAX_NAME_LENGTH = 12
CLIP_SECONDS = 8  # what the page and the Android app send each time
INDIA = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class Visitor:
    name: str
    minutes: int  # allowed each day


def short_name(name: str) -> str:
    """The name as it is written in a code. "Judge 1" becomes JUDGE1."""
    return re.sub(r"[^A-Z0-9]", "", name.upper())[:MAX_NAME_LENGTH]


def make_code(secret: str, name: str, minutes: int) -> str:
    """The same name and minutes always give the same code."""
    name = short_name(name)
    if not name:
        raise ValueError("Use English letters or numbers in the name.")
    start = f"{name}-{minutes}"
    number = int(hmac.new(secret.encode(), start.encode(), "sha256").hexdigest(), 16)
    signature = ""
    for _ in range(SIGNATURE_LENGTH):
        number, letter = divmod(number, len(LETTERS))
        signature += LETTERS[letter]
    return f"{start}-{signature}"


def read_code(secret: str, typed: str) -> Visitor | None:
    """Return None unless this server made the code. Spaces and small letters are fine."""
    code = re.sub(r"\s", "", typed.upper())
    parts = re.fullmatch(r"([A-Z0-9]{1,12})-([1-9][0-9]{0,3})-[A-Z0-9]+", code, re.ASCII)
    if not parts:
        return None
    visitor = Visitor(parts[1], int(parts[2]))
    real = make_code(secret, visitor.name, visitor.minutes)
    return visitor if hmac.compare_digest(real.encode(), code.encode()) else None


def today_in_india() -> date:
    return datetime.now(INDIA).date()


class Usage:
    """Time used today. It starts again at midnight in India, or when the server restarts."""

    def __init__(self):
        self._day = None
        self._seconds: Counter[Visitor] = Counter()

    def today(self) -> Counter[Visitor]:
        day = today_in_india()
        if day != self._day:
            self._day = day
            self._seconds.clear()
        return self._seconds

    def has_time(self, visitor: Visitor) -> bool:
        return self.today()[visitor] + CLIP_SECONDS <= visitor.minutes * 60

    def take_clip(self, visitor: Visitor) -> bool:
        """Check and count in one step, so clips sent together cannot all use the last minute."""
        if not self.has_time(visitor):
            return False
        self.today()[visitor] += CLIP_SECONDS
        return True
