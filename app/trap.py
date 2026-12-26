"""One safe question to ask the caller when the call is amber, and a check of how they answer.

A genuine caller usually accepts these. A scammer pushes back, and that turns an amber call red. On
a call that is not amber it changes nothing, because genuine callers also refuse politely, for
example for privacy. A good answer never lowers the risk, because a scammer can also be polite.
"""

KEY = "dodge:"  # tells these answers apart from the scam signs

# What to say, and what a scammer does next.
TRAPS: dict[str, tuple[str, str]] = {
    "family": (
        "My son is here. I will put him on the call.",
        "refuse to speak to the family member, or say they must not be involved",
    ),
    "visit": (
        "I will come to your office or branch tomorrow and do it there.",
        "say it cannot wait, that visiting will not help, or that it must be done on this call",
    ),
    "code": (
        "The message says not to share this code. Why do you need it?",
        "keep asking for a bank, card or payment code, or claim the code is needed to cancel, "
        "refund, verify, update or unblock something",
    ),
    "deduct": (
        "Take the fee out of the money you are giving me.",
        "say that this is not possible and that the money must be paid first",
    ),
    "relative": (
        "What did we eat together last time we met?",
        "fail to answer, make an excuse, or change the subject",
    ),
}
DODGED = 0.8

# Reported scams that have a better question than the usual one.
FOR_PATTERN = {
    "relative-trouble": "relative",
    "loan-fee": "deduct",
    "prize": "deduct",
    "insurance-bonus": "deduct",
}
SEEN = 0.6


def trap_questions() -> dict[str, str]:
    return {
        KEY + name: "Answer only from words already spoken in this transcript. "
        f'Did the listener say something like "{say}", and did the caller then {dodge}? '
        "Answer no if the listener did not say this, if the caller accepted it, or if it is about "
        "the code of a delivery, taxi or gas cylinder that is being handed over."
        for name, (say, dodge) in TRAPS.items()
    }


def dodged(probabilities: dict[str, float]) -> bool:
    return any(probabilities.get(KEY + name, 0.0) >= DODGED for name in TRAPS)


def choose(probabilities: dict[str, float], pattern: str | None) -> dict:
    """The question that fits what the caller has done so far."""
    if pattern in FOR_PATTERN:
        name = FOR_PATTERN[pattern]
    elif probabilities.get("credentials", 0.0) >= SEEN:
        name = "code"
    elif probabilities.get("secrecy", 0.0) >= SEEN:
        name = "family"
    elif probabilities.get("authority", 0.0) >= SEEN:
        name = "visit"
    else:
        name = "family"
    return {"id": name, "text": TRAPS[name][0]}
