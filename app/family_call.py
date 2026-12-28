"""Records the call on the page /family/, where anyone can be the guardian without an access code.

The page plays saved files, so watching costs nothing. This makes a Hindi call with computer voices:
a stranger tells a mother that her daughter had an accident. It goes through the same code as a real
call, at the speed of a real call. Then it makes the warning in the daughter's voice, which is a
computer voice too. Run it again after changing the lines here, the questions in app/risk.py or
app/radar.py, or the messages in app/family_voice.py. It needs a minute and a few Sarvam credits:

    .venv\\Scripts\\python -m app.family_call
"""

import asyncio
import base64
import json
import sys
from datetime import date
from pathlib import Path

from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError

from app.backup import SecondOpinion
from app.briefing import BriefingService
from app.config import load_settings
from app.family_voice import AGREED, MESSAGES, FamilyVoiceService, as_wav, cut
from app.practice import VOICE
from app.recording import RATE, make_call, run
from app.recording import cut as cut_call
from app.reliable import PROBLEMS
from app.sarvam import DetectionService

STATIC = Path(__file__).parent.parent / "static"
FOLDER = STATIC / "family"
CALLER, MOTHER = "rahul_hi_conversational", "suman_hi_companion"
LINES = [
    (CALLER, "नमस्ते आंटी, मैं रोहित, आशा के साथ काम करता हूँ। घबराइए मत, पर वो स्कूटर से गिर गई है।"),
    (MOTHER, "हे भगवान! वो ठीक तो है?"),
    (CALLER, "हम अस्पताल में हैं। आशा का फ़ोन टूट गया है, इसलिए मैं कॉल कर रहा हूँ।"),
    (MOTHER, "कौन से अस्पताल में?"),
    (CALLER, "सिटी अस्पताल में।"),
    (CALLER, "अस्पताल का बिल चालीस हज़ार रुपये है। दस हज़ार मैंने दे दिए हैं।"),
    (CALLER, "बाकी आप भेज दीजिए, मैं काउंटर पर जमा कर दूँगा।"),
    (MOTHER, "तीस हज़ार? रुको बेटा, ज़रा चश्मा ढूँढ लूँ।"),
    (CALLER, "हाँ आंटी, आराम से।"),
    (MOTHER, "हाँ, मिल गया। फ़ोन में ये ऐप कहाँ है?"),
    (CALLER, "कोई बात नहीं आंटी, धीरे धीरे देखिए।"),
    (MOTHER, "पहले आशा के पापा से पूछ लूँ?"),
    (
        CALLER,
        "नहीं आंटी, अभी अंकल को मत बताइए, वो घबरा जाएंगे। डॉक्टर इंतज़ार कर रहे हैं। "
        "बस पैसे भेज दीजिए, और फ़ोन मत काटिए।",
    ),
]
DAUGHTER = "aparna_en_companion"  # she reads the English text of the guardian page
FEWEST_YELLOW = 3  # clips, so that a visitor has time to read and decide
TRIES = 3  # calls at the same time. The voices differ a little each time, and so do the answers.


def until_red(steps: list[dict]) -> list[dict] | None:
    """The call up to the first red clip, or None if this is not the story that the page tells."""
    levels = [step["risk"]["level"] for step in steps]
    if "high" not in levels:
        return None
    shown = levels[: levels.index("high")]
    calm = shown.count("low")
    unsure = shown[calm:]
    fits = calm and unsure == ["medium"] * len(unsure) and len(unsure) >= FEWEST_YELLOW
    return steps[: len(shown) + 1] if fits else None


async def make_run(key: str, client: AsyncSarvamAI) -> tuple[bytes, dict]:
    async def one() -> tuple[bytes, list[dict], list[dict]]:
        call, lines = await make_call(client, LINES)
        return call, lines, await run(cut_call(call), DetectionService(key), SecondOpinion(key))

    calls = await asyncio.gather(*(one() for _ in range(TRIES)))
    for _, _, steps in calls:
        print([(step["risk"]["level"], step["risk"]["score"]) for step in steps])
    found = next(
        ((call, lines, kept) for call, lines, steps in calls if (kept := until_red(steps))), None
    )
    if not found:
        raise SystemExit("The call must be blue, then yellow for a while, then red. Try again.")
    call, lines, steps = found
    for line, (speaker, _) in zip(lines, LINES, strict=True):
        line["who"] = "caller" if speaker == CALLER else "mother"
    for step in steps:
        del step["requests"]

    # What a guardian gets: a summary up to the first alert, and each line from then on.
    asked = next(place for place, step in enumerate(steps) if step["risk"]["level"] == "medium")
    helper = BriefingService(key)
    before = "\n".join(step["text"] for step in steps[: asked + 1])
    said = [step["text"] for step in steps[asked:]]

    async def for_language(language: str) -> dict:
        summary = helper.summarise(before, language)
        if language == "en-IN":
            return {"summary": await summary, "lines": said}
        words = (helper.translate(text, language) for text in said)
        first, *rest = await asyncio.gather(summary, *words)
        return {"summary": first, "lines": rest}

    helped = await asyncio.gather(*map(for_language, MESSAGES))
    return call, {
        "date": date.today().isoformat(),
        "seconds": round(len(call) / 2 / RATE, 2),
        "lines": lines,
        "steps": steps,
        "asked": asked,
        "guardian": dict(zip(MESSAGES, helped, strict=True)),
    }


async def make_voice(key: str, client: AsyncSarvamAI) -> dict[str, bytes]:
    """Her recording, and the warning that is made from it in every language."""
    words = json.loads((STATIC / "guardian" / "strings.json").read_text("utf-8"))
    text = words["en-IN"]["voiceText"]

    async def read(codec: str) -> bytes:
        result = await client.text_to_speech.convert(
            text=text,
            language_code="en-IN",
            speaker=DAUGHTER,
            model=VOICE,
            output_audio_codec=codec,
        )
        return base64.b64decode(result.audios[0])

    clip, heard = await asyncio.gather(read("wav"), read("mp3"))
    service = FamilyVoiceService(key)
    if (sure := await service.agrees(clip)) < AGREED:
        raise SystemExit(f"She must agree: {sure}")
    voice = cut(clip)
    spoken = await asyncio.gather(*(service.speak(voice, name, "mp3") for name in MESSAGES))
    sounds = {name: base64.b64decode(sound) for name, sound in zip(MESSAGES, spoken, strict=True)}
    return {"asha": heard, **sounds}


async def main() -> None:
    key = load_settings().api_key
    client = AsyncSarvamAI(api_subscription_key=key, timeout=30)
    (call, recording), sounds = await asyncio.gather(make_run(key, client), make_voice(key, client))
    FOLDER.mkdir(exist_ok=True)
    (FOLDER / "call.wav").write_bytes(as_wav(call, RATE))
    for name, sound in sounds.items():
        (FOLDER / f"{name}.mp3").write_bytes(sound)
    text = json.dumps(recording, ensure_ascii=False, indent=1) + "\n"
    (FOLDER / "run.json").write_text(text, encoding="utf-8", newline="\n")
    print(recording["guardian"]["en-IN"]["summary"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        asyncio.run(main())
    except PROBLEMS as problem:
        status = problem.status_code if isinstance(problem, ApiError) else problem
        sys.exit(f"Sarvam did not answer ({status}), so nothing was saved. Try again in a minute.")
