"""Turns Prism's yes/no probabilities into one risk score.

Prism only answers the questions. The maths below is ours, so every score can be explained.
"""

from dataclasses import dataclass
from math import prod


@dataclass(frozen=True)
class Signal:
    question: str
    reason: str
    weight: float  # how strongly this sign alone suggests a scam, from 0 to 1


# Without this, Prism guesses that a request for money or an OTP is coming before anyone makes one.
SPOKEN_ONLY = (
    "Answer only from words already spoken in this transcript. Do not guess what may be said next. "
)

# Tuned on the 20 scripts in tests/calls. After any change, run: python -m tests.accuracy
SIGNALS: dict[str, Signal] = {
    "authority": Signal(
        "Does someone on this call claim to be from the police, CBI, customs, a court, "
        "a bank, a telecom company or another authority?",
        "Claims to be from an authority",
        0.40,
    ),
    "threat": Signal(
        "Does someone on this call threaten the listener with arrest, legal action, "
        "or blocking of an account or phone number?",
        "Threatens arrest, legal action or blocking",
        0.50,
    ),
    "secrecy": Signal(
        "Does someone on this call tell the listener to keep the call secret, not to tell "
        "family, or not to hang up?",
        "Demands secrecy or says not to hang up",
        0.75,
    ),
    "payment": Signal(
        SPOKEN_ONLY
        + "Does someone on this call ask the listener to pay or transfer money during the call?",
        "Asks for money",
        0.50,
    ),
    "credentials": Signal(
        SPOKEN_ONLY
        + "Does someone on this call ask the listener to share an OTP, PIN, password or card "
        "number, or to install a screen-sharing app?",
        "Asks for an OTP, PIN, password or screen sharing",
        0.75,
    ),
}

MEDIUM = 0.5
HIGH = 0.82
REASON_THRESHOLD = 0.6


def score_risk(probabilities: dict[str, float]) -> dict:
    """Combine signals so that several weak signs together raise the risk."""
    score = 1 - prod(1 - s.weight * probabilities.get(name, 0.0) for name, s in SIGNALS.items())
    level = "high" if score >= HIGH else "medium" if score >= MEDIUM else "low"
    return {
        "score": round(score, 3),
        "level": level,
        "signals": {name: round(probabilities.get(name, 0.0), 3) for name in SIGNALS},
        "reasons": [
            s.reason
            for name, s in SIGNALS.items()
            if probabilities.get(name, 0.0) >= REASON_THRESHOLD
        ],
    }
