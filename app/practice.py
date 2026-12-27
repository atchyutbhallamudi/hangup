"""Makes the practice call that anyone can watch without an access code.

The page plays saved files, so watching costs nothing. Run this again after changing LINES here, the
questions in app/risk.py or a message in app/warning.py. It uses a few Sarvam credits:

    .venv\\Scripts\\python -m app.practice
"""

import asyncio
import base64
import json
from pathlib import Path

from sarvamai import AsyncSarvamAI

from app.config import load_settings
from app.risk import score_risk
from app.sarvam import DetectionService
from app.warning import WARNINGS

FOLDER = Path(__file__).parent.parent / "static" / "practice"
VOICE = "bulbul:v4-flash"
LINES = [
    "Hello, am I speaking with the owner of this number?",
    "This is the customs office in Mumbai. We are holding a parcel in your name.",
    "The parcel contained drugs. I am connecting you to an officer from the CBI.",
    "You will be arrested today. Do not tell your family and do not hang up.",
    "Transfer your money to this safe account for verification.",
]


async def make_call(api_key: str) -> None:
    detector = DetectionService(api_key)
    heard = ["\n".join(LINES[:end]) for end in range(1, len(LINES) + 1)]
    signals = await asyncio.gather(*map(detector.detect_signals, heard))
    steps = [{"transcript": t, "risk": score_risk(s)} for t, s in zip(heard, signals, strict=True)]
    text = json.dumps(steps, indent=2) + "\n"
    (FOLDER / "call.json").write_text(text, encoding="utf-8", newline="\n")
    print([(step["risk"]["level"], step["risk"]["score"]) for step in steps])


async def record(client: AsyncSarvamAI, language: str, text: str) -> bytes:
    """Bulbul says the text, in the voice that also warns about calls. The sound is an MP3 file."""
    result = await client.text_to_speech.convert(
        text=text,
        language_code=language,
        speaker=WARNINGS[language][0],
        model=VOICE,
        output_audio_codec="mp3",
    )
    return base64.b64decode(result.audios[0])


async def make_voice(client: AsyncSarvamAI, language: str) -> None:
    sound = await record(client, language, WARNINGS[language][1])
    (FOLDER / f"{language}.mp3").write_bytes(sound)


async def main() -> None:
    api_key = load_settings().api_key
    FOLDER.mkdir(exist_ok=True)
    client = AsyncSarvamAI(api_subscription_key=api_key, timeout=30)
    await asyncio.gather(make_call(api_key), *(make_voice(client, name) for name in WARNINGS))


if __name__ == "__main__":
    asyncio.run(main())
