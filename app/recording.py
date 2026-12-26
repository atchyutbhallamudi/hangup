"""Records a real run of a made-up call, for the "How it works" page.

The page plays saved files, so watching costs nothing. This makes a Hindi scam call with computer
voices and sends it through the same code as a real call, at the speed of a real call. It does so
ten times as usual, and then five times with a Prism that never answers. The page shows the first
call of each, and the times of all of them. It needs two minutes and a few Sarvam credits:

    .venv\\Scripts\\python -m app.recording "a laptop in India"

The words say where it ran, because the distance to Sarvam is part of every time.
"""

import asyncio
import base64
import io
import json
import sys
import time
import wave
from datetime import date
from pathlib import Path

from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError

from app.access import CLIP_SECONDS
from app.backup import SecondOpinion
from app.briefing import BriefingService
from app.config import load_settings
from app.practice import VOICE
from app.radar import pattern_questions
from app.reliable import PROBLEMS, Reliable, Times
from app.risk import HIGH, MEDIUM, SIGNALS
from app.sarvam import DetectionService
from app.trap import trap_questions
from app.warning import WarningService

FOLDER = Path(__file__).parent.parent / "static" / "how"
RATE = 8000  # the sound of a phone line
PAUSE = 0.5  # seconds between two lines
BARS_A_SECOND = 5  # for the picture of the sound
CALLS = 10  # as usual
BROKEN_CALLS = 5  # with a Prism that never answers

COURIER, OFFICER = "amit_hi_conversational", "ashutosh_hi_conversational"
LINES = [
    (COURIER, "नमस्ते, क्या मेरी बात शर्मा जी से हो रही है? मैं कूरियर कंपनी से बोल रहा हूँ।"),
    (COURIER, "आपके नाम से एक पार्सल बुक हुआ था। वह मुंबई एयरपोर्ट पर रोक लिया गया है।"),
    (COURIER, "पार्सल में पासपोर्ट और ड्रग्स मिले हैं। मैं आपकी बात सीबीआई अफसर से करा रहा हूँ।"),
    (OFFICER, "मैं सीबीआई से इंस्पेक्टर वर्मा बोल रहा हूँ। आप डिजिटल अरेस्ट में हैं।"),
    (OFFICER, "फोन मत काटिए, और घर में किसी को मत बताइए।"),
    (OFFICER, "जांच के लिए अपना सारा पैसा सरकारी खाते में अभी ट्रांसफर कीजिए।"),
]


class Watched:
    """Notes how long each request to a model took, and whether it was answered."""

    def __init__(self, service, notes: list[dict], **names: str):
        self._service = service
        self._notes = notes
        self._names = names  # which model each function uses

    def __getattr__(self, function: str):
        async def ask(*given):
            note = {"model": self._names[function], "answered": False}
            began = time.perf_counter()
            try:
                answer = await getattr(self._service, function)(*given)
                note["answered"] = True
                return answer
            finally:  # also when the time limit cut it off
                note["ms"] = round((time.perf_counter() - began) * 1000)
                self._notes.append(note)

        return ask


class NeverAnswers(DetectionService):
    async def detect_signals(self, transcript: str) -> dict[str, float]:
        await asyncio.sleep(3600)


def as_wav(sound: bytes) -> bytes:
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(sound)
    return file.getvalue()


async def make_call(client: AsyncSarvamAI) -> tuple[bytes, list[dict]]:
    """The sound of the call, and when each line is said."""

    async def say(speaker: str, text: str) -> bytes:
        result = await client.text_to_speech.convert(
            text=text,
            language_code="hi-IN",
            speaker=speaker,
            model=VOICE,
            speech_sample_rate=RATE,
        )
        with wave.open(io.BytesIO(base64.b64decode(result.audios[0]))) as sound:
            assert (sound.getframerate(), sound.getnchannels()) == (RATE, 1)
            return sound.readframes(sound.getnframes())

    call, lines = b"", []
    for part, (_, text) in zip(
        await asyncio.gather(*(say(*line) for line in LINES)), LINES, strict=True
    ):
        start = len(call) / 2 / RATE
        call += part
        lines.append(
            {"start": round(start, 2), "end": round(len(call) / 2 / RATE, 2), "text": text}
        )
        call += bytes(int(PAUSE * RATE) * 2)
    return call, lines


def cut(call: bytes) -> list[bytes]:
    size = CLIP_SECONDS * RATE * 2
    return [call[start : start + size] for start in range(0, len(call), size)]


async def run(clips: list[bytes], service, second) -> list[dict]:
    """Check one call. Each clip only arrives once it has been said.

    Without these gaps the times would look better than in a real call, because the connection to
    Sarvam closes between two clips.
    """
    notes: list[dict] = []
    detector = Reliable(
        Watched(service, notes, transcribe="saaras", detect_signals="prism"),
        Watched(second, notes, ask="sarvam-105b"),
    )
    began, said, transcript, steps = time.monotonic(), 0.0, "", []
    for clip in clips:
        said += len(clip) / 2 / RATE
        await asyncio.sleep(max(0.0, began + said - time.monotonic()))
        notes.clear()
        start = time.perf_counter()
        text, _ = await detector.transcribe(as_wav(clip), "audio/wav", transcript)
        transcript = "\n".join(part for part in (transcript, text) if part)
        risk, checked_by = await detector.judge(transcript)
        steps.append(
            {
                "at": round(said, 2),
                "ms": round((time.perf_counter() - start) * 1000),
                "requests": list(notes),
                "text": text,
                "risk": risk,
                "checked_by": checked_by,
            }
        )
    return steps


async def run_calls(count: int, clips: list[bytes], service: type, key: str) -> list[list[dict]]:
    """Several calls at once, like several people. They start a little after each other."""

    async def one(number: int) -> list[dict]:
        await asyncio.sleep(number * CLIP_SECONDS / count)
        return await run(clips, service(key), SecondOpinion(key))

    return await asyncio.gather(*map(one, range(count)))


def measure(usual: list[list[dict]], broken: list[list[dict]]) -> dict:
    times = {name: Times() for name in ("saaras", "prism", "sarvam-105b", "clip")}
    for step in (step for call in usual for step in call):
        times["clip"].add(step["ms"] / 1000)
        for request in step["requests"]:
            times[request["model"]].add(request["ms"] / 1000)
    for step in (step for call in broken for step in call):
        for request in step["requests"]:
            if request["model"] == "sarvam-105b":
                times["sarvam-105b"].add(request["ms"] / 1000)
    return {name: each.report() for name, each in times.items()}


async def after(key: str, transcript: str) -> dict:
    """What a yellow or red call starts: the summary for guardians and the spoken warning."""
    helper, voice, times = BriefingService(key), WarningService(key, VOICE), {}

    async def timed(name: str, work):
        start = time.perf_counter()
        answer = await work
        times[name] = round((time.perf_counter() - start) * 1000)
        return answer

    summary = await timed("summary", helper.summarise(transcript, "en-IN"))
    await timed("translation", helper.translate(transcript.splitlines()[-1], "te-IN"))
    await timed("voice", voice.speak("hi-IN"))
    return {"summary": summary, "ms": times}


def loudness(call: bytes) -> list[int]:
    """From 0 to 100, for the picture of the sound."""
    sound = memoryview(call).cast("h")
    size = RATE // BARS_A_SECOND
    peaks = [max(map(abs, sound[at : at + size])) for at in range(0, len(sound), size)]
    return [round(100 * peak / max(peaks)) for peak in peaks]


async def main(place: str) -> None:
    key = load_settings().api_key
    call, lines = await make_call(AsyncSarvamAI(api_subscription_key=key, timeout=30))
    clips = cut(call)
    usual = await run_calls(CALLS, clips, DetectionService, key)
    broken = await run_calls(BROKEN_CALLS, clips, NeverAnswers, key)
    recording = {
        "date": date.today().isoformat(),
        "place": place,
        "seconds": round(len(call) / 2 / RATE, 2),
        "clip_seconds": CLIP_SECONDS,
        "questions": len(SIGNALS) + len(pattern_questions()) + len(trap_questions()) + 1,
        "weights": {name: sign.weight for name, sign in SIGNALS.items()},
        "levels": {"medium": MEDIUM, "high": HIGH},
        "loudness": loudness(call),
        "lines": lines,
        "runs": {"usual": usual[0], "without_prism": broken[0]},
        "after": await after(key, "\n".join(step["text"] for step in usual[0])),
        "calls": {"usual": CALLS, "without_prism": BROKEN_CALLS},
        "times": measure(usual, broken),
    }
    FOLDER.mkdir(exist_ok=True)
    (FOLDER / "call.wav").write_bytes(as_wav(call))
    text = json.dumps(recording, ensure_ascii=False, indent=1) + "\n"
    (FOLDER / "run.json").write_text(text, encoding="utf-8", newline="\n")
    for name, calls in {"usual": usual, "without Prism": broken}.items():
        levels = [" ".join(step["risk"]["level"] for step in call) for call in calls]
        print(name, {each: levels.count(each) for each in levels})
    for name, steps in recording["runs"].items():
        print(
            name,
            [(s["risk"]["level"], s["risk"]["score"], s["checked_by"], s["ms"]) for s in steps],
        )
    print(recording["after"]["ms"], recording["times"])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        asyncio.run(main(sys.argv[1]))
    except PROBLEMS as problem:
        status = problem.status_code if isinstance(problem, ApiError) else problem
        sys.exit(f"Sarvam did not answer ({status}), so nothing was saved. Try again in a minute.")
