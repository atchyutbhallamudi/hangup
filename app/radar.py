"""Scam radar: compares a call with scams that have been reported in India.

Each pattern in patterns.json describes a scam from a police, RBI or news report. Adding a new scam
only needs a new entry there, with no retraining. Prism answers two kinds of question about them:

- one yes/no question for each scam, which shows how well the call fits and can turn it red
- one question that picks a single scam, which gives the name. The yes/no answers are too close
  together for that, because one call often fits several descriptions.
"""

import json
from pathlib import Path

PATTERNS: dict[str, dict] = {
    pattern["id"]: pattern
    for pattern in json.loads(Path(__file__).with_name("patterns.json").read_text("utf-8"))
}
KEY = "pattern:"  # tells pattern answers apart from the scam signs
PICK = "pick:"
UNCLEAR = "none"

# A fit this strong turns the call red by itself, because it covers a whole scam and not one sign.
# Prism must also be sure that the call is not genuine or still unclear. Without that, "customs is
# holding your parcel" was enough. Tuned on calls from ICFD-31k and our own scripts.
RED_MATCH = 0.96
MAX_UNCLEAR = 0.10
# The scam is named only when one is clearly ahead. An amber call must also fit it well.
CLEARLY_AHEAD = 0.70
AMBER_MATCH = 0.90


def fit_question(pattern: str) -> str:
    return (
        f"Is the caller running this scam? {pattern} "
        "Answer no for a genuine call about the same subject."
    )


def pattern_questions() -> dict[str, str]:
    return {KEY + name: fit_question(p["pattern"]) for name, p in PATTERNS.items()}


def pick_question() -> dict:
    options = {name: pattern["pattern"] for name, pattern in PATTERNS.items()}
    options[UNCLEAR] = "A genuine call, or it is not clear yet which scam this is."
    return {
        "type": "choice",
        "instructions": "Which reported scam is the caller running, judging by how they work and "
        "what they want?",
        "criteria": options,
    }


def fit(probabilities: dict[str, float]) -> float:
    """How well the call fits the reported scam that is closest to it."""
    return max((probabilities.get(KEY + name, 0.0) for name in PATTERNS), default=0.0)


def is_reported_scam(probabilities: dict[str, float]) -> bool:
    unclear = probabilities.get(PICK + UNCLEAR, 0.0)
    return fit(probabilities) >= RED_MATCH and unclear <= MAX_UNCLEAR


def name_match(probabilities: dict[str, float], level: str) -> dict | None:
    """What the screen needs to show the scam, or None when no single one is clearly ahead."""
    if level == "low" or (level == "medium" and fit(probabilities) < AMBER_MATCH):
        return None
    name = max(PATTERNS, key=lambda name: probabilities.get(PICK + name, 0.0))
    if probabilities.get(PICK + name, 0.0) < CLEARLY_AHEAD:
        return None
    return {key: PATTERNS[name][key] for key in ("id", "name", "publisher", "date", "url")}
