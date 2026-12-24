"""Accuracy test: scores every script in tests/calls and compares the result with our target.

Run it from the project folder:

    .venv\\Scripts\\python -m tests.accuracy
    .venv\\Scripts\\python -m tests.accuracy --every-line

--every-line scores a call again after each new line, as the live app does after each clip. It finds
alarms that only appear partway through, but makes one Prism request per line instead of per call.
Both use Sarvam credits unless MOCK_SARVAM=true.
"""

import asyncio
import sys
from pathlib import Path

from sarvamai.core.api_error import ApiError

from app.config import load_settings
from app.risk import score_risk
from app.sarvam import DetectionService, MockDetectionService

CALLS = Path(__file__).parent / "calls"
MIN_CAUGHT = 0.8
MAX_FALSE_ALARMS = 0.1
REQUESTS_AT_ONCE = 5
ATTEMPTS = 20
RETRY_SECONDS = 2


async def ask_prism(detector, transcript: str) -> dict[str, float]:
    """Wait and try again when Sarvam says we are sending too many requests a minute."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return await detector.detect_signals(transcript)
        except ApiError as error:
            if error.status_code != 429 or attempt == ATTEMPTS:
                raise
            await asyncio.sleep(RETRY_SECONDS)


async def score_call(detector, text: str, every_line: bool, limit: asyncio.Semaphore) -> dict:
    """Return the highest risk the call reaches."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    ends = range(1, len(lines) + 1) if every_line else [len(lines)]

    async def score(end: int) -> dict:
        async with limit:
            return score_risk(await ask_prism(detector, "\n".join(lines[:end])))

    return max(await asyncio.gather(*map(score, ends)), key=lambda risk: risk["score"])


async def score_folder(detector, folder: Path, every_line: bool = False) -> dict[str, dict]:
    paths = sorted([*folder.glob("scam-*.txt"), *folder.glob("normal-*.txt")])
    limit = asyncio.Semaphore(REQUESTS_AT_ONCE)
    risks = await asyncio.gather(
        *(score_call(detector, p.read_text("utf-8"), every_line, limit) for p in paths)
    )
    return dict(zip([p.stem for p in paths], risks, strict=True))


def count_alarms(results: dict[str, dict], kind: str) -> tuple[int, int]:
    """How many calls of this kind reached "high", and how many there are."""
    levels = [risk["level"] for name, risk in results.items() if name.startswith(kind)]
    return levels.count("high"), len(levels)


def main() -> int:
    settings = load_settings()
    if not settings.mock and not settings.api_key:
        print("SARVAM_API_KEY is missing. Add it to .env, or set MOCK_SARVAM=true.")
        return 2
    detector = MockDetectionService() if settings.mock else DetectionService(settings.api_key)
    results = asyncio.run(score_folder(detector, CALLS, "--every-line" in sys.argv))

    for name, risk in results.items():
        wrong = (risk["level"] == "high") != name.startswith("scam")
        signals = "  ".join(f"{sign} {value:.2f}" for sign, value in risk["signals"].items())
        mark = "WRONG" if wrong else "ok"
        print(f"{mark:6}{name:12}{risk['level']:8}{risk['score']:.2f}  {signals}")

    caught, scams = count_alarms(results, "scam")
    false_alarms, normals = count_alarms(results, "normal")
    if not scams or not normals:
        print(f"Need both scam-*.txt and normal-*.txt files in {CALLS}")
        return 2
    met = caught / scams >= MIN_CAUGHT and false_alarms / normals <= MAX_FALSE_ALARMS
    print(f"\nCaught {caught} of {scams} scams. False alarms: {false_alarms} of {normals}.")
    if settings.mock:
        print("Practice mode: these answers are fake, so this is not a real accuracy result.")
        return 0
    print("Target met." if met else "Target not met: catch 80% or more, at most 10% false alarms.")
    return 0 if met else 1


if __name__ == "__main__":
    sys.exit(main())
