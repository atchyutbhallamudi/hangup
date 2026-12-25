"""Scam radar: compares a call with scams that have been reported in India.

Each pattern in patterns.json comes from a police, RBI or news report. Adding a new scam only needs
a new entry there, with no retraining.
"""

import json
from pathlib import Path

PATTERNS: dict[str, dict] = {
    pattern["id"]: pattern
    for pattern in json.loads(Path(__file__).with_name("patterns.json").read_text("utf-8"))
}
KEY = "pattern:"  # tells pattern answers apart from the scam signs

# A match this strong turns the call red by itself. It covers a whole scam, not a single sign.
# Tuned on calls from ICFD-31k and our own scripts. Lower values flagged too many normal calls.
RED_MATCH = 0.96
SHOWN_MATCH = 0.90  # strong enough to name the scam once the call is already amber or red


def pattern_questions() -> dict[str, str]:
    return {
        KEY + name: f"Is the caller running this scam? {pattern['pattern']} "
        "Answer no for a genuine call about the same subject."
        for name, pattern in PATTERNS.items()
    }


def best_match(probabilities: dict[str, float]) -> tuple[str | None, float]:
    """The reported scam that fits the call best, and how well it fits."""
    matches = {name: probabilities.get(KEY + name, 0.0) for name in PATTERNS}
    name = max(matches, key=matches.__getitem__, default=None)
    return name, matches.get(name, 0.0)


def describe(name: str) -> dict:
    """What the screen needs to show a match."""
    return {key: PATTERNS[name][key] for key in ("id", "name", "publisher", "date", "url")}
