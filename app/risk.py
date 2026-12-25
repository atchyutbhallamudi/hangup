"""Turns Prism's yes/no probabilities into one risk score.

Prism only answers the questions. The maths below is ours, so every score can be explained.
"""

from dataclasses import dataclass
from math import prod

from app.radar import RED_MATCH, SHOWN_MATCH, best_match, describe
from app.trap import choose, dodged


@dataclass(frozen=True)
class Signal:
    question: str
    reason: str
    weight: float  # how strongly this sign alone suggests a scam, from 0 to 1


# Without this, Prism guesses that a request for money or an OTP is coming before anyone makes one.
SPOKEN_ONLY = (
    "Answer only from words already spoken in this transcript. Do not guess what may be said next. "
)

# Tuned on the scripts in tests/calls and on ICFD-31k calls. A training run on ICFD-31k alone set
# authority, threat and secrecy to zero. We kept them, because digital arrest scams depend on them.
# After any change, run: python -m tests.accuracy
SIGNALS: dict[str, Signal] = {
    "authority": Signal(
        "Does the caller claim to be from the police, CBI, customs, a court, a bank, "
        "a telecom company or another authority? "
        "Answer no if they are only talking about such people.",
        "Claims to be from an authority",
        0.35,
    ),
    "threat": Signal(
        "Does the caller frighten the listener with arrest, a criminal case, or sudden blocking "
        "of an account or phone number? Answer no for an ordinary reminder about a late payment, "
        "an expiry date or missing documents.",
        "Threatens arrest, legal action or blocking",
        0.60,
    ),
    "secrecy": Signal(
        "Does the caller tell the listener not to talk to family, bank staff or anyone else about "
        "this call, or to stay on the call and not hang up while being questioned?",
        "Demands secrecy or says not to hang up",
        0.65,
    ),
    "payment": Signal(
        SPOKEN_ONLY
        + "Does the caller ask the listener to pay a fee, bail or deposit, or to move savings to "
        "another account, to solve a problem that the caller has just told them about?",
        "Asks for money",
        0.45,
    ),
    "credentials": Signal(
        SPOKEN_ONLY
        + "Does the caller ask the listener for a bank or card secret, such as an OTP for a "
        "payment, PIN, password, card number or CVV, or to install a screen-sharing app? "
        "Answer no if only the listener mentions these, or if the caller says not to share them.",
        "Asks for an OTP, PIN, password or screen sharing",
        0.75,
    ),
    "trick": Signal(
        "Is the caller trying to trick the listener into giving money, codes or personal details? "
        "Answer no for a genuine company, office, friend or family member, even if they are "
        "strict, urgent or trying to sell something.",
        "Seems to be tricking you for money or details",
        0.70,
    ),
}

MEDIUM = 0.75
HIGH = 0.89
REASON_THRESHOLD = 0.6


def score_risk(probabilities: dict[str, float]) -> dict:
    """Combine signals so that several weak signs together raise the risk."""
    score = 1 - prod(1 - s.weight * probabilities.get(name, 0.0) for name, s in SIGNALS.items())
    match, strength = best_match(probabilities)
    if strength >= RED_MATCH:
        score = max(score, strength)
    caught = dodged(probabilities)
    if caught:
        score = max(score, HIGH)
    level = "high" if score >= HIGH else "medium" if score >= MEDIUM else "low"
    shown = level != "low" and strength >= SHOWN_MATCH
    return {
        "score": round(score, 3),
        "level": level,
        "signals": {name: round(probabilities.get(name, 0.0), 3) for name in SIGNALS},
        "reasons": [
            s.reason
            for name, s in SIGNALS.items()
            if probabilities.get(name, 0.0) >= REASON_THRESHOLD
        ],
        "match": describe(match) if shown else None,
        "ask": choose(probabilities, match if shown else None) if level == "medium" else None,
        "dodged": caught,
    }
