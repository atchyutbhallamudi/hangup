"""Puts scam names, trap questions and the newer screens into every language the app speaks.

The screens look words up by id in static/scams.json. Run this after adding a scam to patterns.json,
a question to trap.py, or words to letter.py or story.py. Sarvam Translate only does what is
missing, so corrections made by hand are kept:

    .venv\\Scripts\\python -m app.wording
"""

import asyncio
import json
from pathlib import Path

from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError

from app.config import load_settings
from app.letter import WORDS as LETTER_WORDS
from app.radar import PATTERNS
from app.story import WORDS as STORY_WORDS
from app.trap import TRAPS
from app.warning import WARNINGS

FILE = Path(__file__).parent.parent / "static" / "scams.json"
ENGLISH = "en-IN"
MODEL = "sarvam-translate:v1"
ATTEMPTS = 20


def english() -> dict[str, dict[str, str]]:
    return {
        "names": {name: pattern["name"] for name, pattern in PATTERNS.items()},
        "questions": {name: say for name, (say, _) in TRAPS.items()},
        "letter": LETTER_WORDS,
        "story": STORY_WORDS,
    }


async def translate(client: AsyncSarvamAI, text: str, language: str) -> str:
    """Wait and try again when Sarvam says we are sending too many requests a minute."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            answer = await client.text.translate(
                input=text, source_language_code=ENGLISH, target_language_code=language, model=MODEL
            )
            return answer.translated_text.strip()
        except ApiError as error:
            if error.status_code != 429 or attempt == ATTEMPTS:
                raise
            await asyncio.sleep(3)


async def translate_all(client: AsyncSarvamAI, texts: list[str], language: str) -> list[str]:
    """One request for all lines. If the lines come back merged, translate them one by one."""
    lines = [x.strip() for x in (await translate(client, "\n".join(texts), language)).splitlines()]
    lines = [line for line in lines if line]
    if len(lines) == len(texts):
        return lines
    return [await translate(client, text, language) for text in texts]


async def fill(api_key: str) -> int:
    client = AsyncSarvamAI(api_subscription_key=api_key, timeout=60)
    old = json.loads(FILE.read_text("utf-8")) if FILE.exists() else {}
    new = {
        group: {name: {ENGLISH: text} for name, text in entries.items()}
        for group, entries in english().items()
    }
    added = 0
    for language in WARNINGS:
        missing = []
        for group, entries in new.items():
            for name, words in entries.items():
                known = old.get(group, {}).get(name, {})
                if language in known and known.get(ENGLISH) == words[ENGLISH]:
                    words[language] = known[language]
                elif language != ENGLISH:
                    missing.append(words)
        if missing:
            texts = [words[ENGLISH] for words in missing]
            results = await translate_all(client, texts, language)
            for words, result in zip(missing, results, strict=True):
                words[language] = result
            added += len(missing)
    text = json.dumps(new, ensure_ascii=False, indent=2) + "\n"
    FILE.write_text(text, encoding="utf-8", newline="\n")
    return added


if __name__ == "__main__":
    print("translated", asyncio.run(fill(load_settings().api_key)), "new entries")
