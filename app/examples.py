"""Makes the example letter and the example story that anyone can open without an access code.

The pages show saved answers, so opening an example costs nothing. Run this again after changing
static/examples/letter.jpg, STORY here, or the questions, instructions or spoken warning in
app/letter.py and app/story.py. It uses a few Sarvam credits:

    .venv\\Scripts\\python -m app.examples
"""

import asyncio
import json
from pathlib import Path

from sarvamai import AsyncSarvamAI

from app.config import load_settings
from app.letter import LetterService, check_letter, spoken_warning
from app.practice import record
from app.story import StoryService, draft
from app.warning import WARNINGS

FOLDER = Path(__file__).parent.parent / "static" / "examples"
STORY_LANGUAGE = "hi-IN"
# She corrects herself ("forty-five, no, fifty-four thousand"), because people do. There is no phone
# number, because it could belong to somebody, and no word that tells if a man or a woman speaks,
# because the translations always use a man's words.
STORY = (
    "कल शाम करीब पाँच बजे एक आदमी का फ़ोन आया। उसने कहा कि वो मेरे बैंक से बोल रहा है, और मेरा खाता आज ही "
    "बंद हो जाएगा। मैंने उसे यूपीआई से पैंतालीस हज़ार, नहीं नहीं, चौवन हज़ार रुपये भेज दिए। "
    "उसके बाद उसने फ़ोन उठाना बंद कर दिया।"
)


def save(name: str, answers: dict) -> None:
    text = json.dumps(answers, indent=2, ensure_ascii=False) + "\n"
    (FOLDER / name).write_text(text, encoding="utf-8", newline="\n")
    print(text)


async def make_letter(client: AsyncSarvamAI, api_key: str) -> None:
    service = LetterService(api_key)
    photo = (FOLDER / "letter.jpg").read_bytes()
    answer = await check_letter(service, photo, "image/jpeg", "en-IN")
    if answer["risk"]["level"] != "high":
        raise SystemExit(f"The example letter must be red: {answer}")
    others = [language for language in WARNINGS if language != "en-IN"]
    summaries = await asyncio.gather(*(service.explain(answer["text"], name) for name in others))
    answer["summary"] = {"en-IN": answer["summary"]} | dict(zip(others, summaries, strict=True))
    if not all(answer["summary"].values()):
        raise SystemExit("A summary is missing. Run this again.")
    spoken = {language: spoken_warning(language) for language in WARNINGS}
    sounds = await asyncio.gather(*(record(client, *warning) for warning in spoken.items()))
    for language, sound in zip(spoken, sounds, strict=True):
        (FOLDER / f"{language}.mp3").write_bytes(sound)
    save("letter.json", answer | {"spoken": spoken})


async def make_story(client: AsyncSarvamAI, api_key: str) -> None:
    service = StoryService(api_key)
    sound = await record(client, STORY_LANGUAGE, STORY)
    heard = await service.listen(sound, "audio/mp3")
    answer = await draft(service, heard, "en-IN")
    if answer["lost"] != "money":
        raise SystemExit(f"In the example story, money must be lost: {answer}")
    complaint = answer["complaint"].split("\n\nIn my own words:")[0]
    others = [language for language in WARNINGS if language != "en-IN"]
    texts = await asyncio.gather(*(service.translate(complaint, name) for name in others))
    answer["translation"] = dict(zip(others, texts, strict=True))
    lines = complaint.count("\n")
    if uneven := [name for name in others if answer["translation"][name].count("\n") != lines]:
        raise SystemExit(f"These translations lost or gained a line. Run this again: {uneven}")
    (FOLDER / "story.mp3").write_bytes(sound)
    save("story.json", {"text": heard, "language": STORY_LANGUAGE} | answer)


async def main() -> None:
    api_key = load_settings().api_key
    client = AsyncSarvamAI(api_subscription_key=api_key, timeout=30)
    await asyncio.gather(make_letter(client, api_key), make_story(client, api_key))


if __name__ == "__main__":
    asyncio.run(main())
