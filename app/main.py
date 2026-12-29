"""Web server: receives short audio clips and returns a running scam risk."""

import asyncio
import hmac
import json
import logging
import mimetypes
import secrets
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import HTTPError
from pydantic import BaseModel, Field
from sarvamai.core.api_error import ApiError

from app.access import OPEN_CODE, Usage, Visitor, make_code, read_code, read_open_code
from app.backup import SecondOpinion
from app.briefing import BriefingService, MockBriefingService
from app.code_requests import AdminIn
from app.code_requests import make_router as make_code_router
from app.config import Settings, load_settings
from app.family_voice import MESSAGES, FamilyVoiceService, MockFamilyVoiceService
from app.guardian_api import Family, make_router
from app.guardians import Guardians
from app.letter import LetterService, MockLetterService
from app.letter_api import make_router as make_letter_router
from app.push import Push
from app.radar import PATTERNS
from app.reliable import Reliable, Times, Unavailable, Unscored
from app.risk import score_risk
from app.sarvam import DetectionService, MockDetectionService
from app.store import MemoryStore, PostgresStore
from app.story import MockStoryService, StoryService
from app.story_api import make_router as make_story_router
from app.warning import WARNINGS, MockWarningService, WarningService

STATIC = Path(__file__).parent.parent / "static"
MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_TRANSCRIPT_CHARS = 12_000
WRONG_PASSWORD_SECONDS = 1
STEPS = ("speech", "decision", "second")  # as they are called in app/reliable.py
NO_MINUTES = "This access code has no minutes left today."

logger = logging.getLogger("uvicorn.error")
settings = load_settings()
app = FastAPI(title="HangUp")
usage = Usage()
unscored = Unscored()
clip_times = Times()  # a whole clip, from the moment it has arrived until the answer is ready
started = datetime.now(UTC)
password_check = asyncio.Lock()  # one password at a time, so guessing is slow

if settings.mock:
    detection, voice = Reliable(MockDetectionService()), MockWarningService()
    letters, stories = MockLetterService(), MockStoryService()
elif settings.api_key:
    detection = Reliable(DetectionService(settings.api_key), SecondOpinion(settings.api_key))
    voice = WarningService(settings.api_key, settings.tts_model)
    letters = LetterService(settings.api_key, settings.tts_model)
    stories = StoryService(settings.api_key)
else:
    detection = voice = letters = stories = None


def start_guardians(settings: Settings) -> Guardians | None:
    """None switches guardians off. A public server needs a database, or it would forget them."""
    if settings.database_url and not settings.mock:
        store = PostgresStore(settings.database_url)
    elif not settings.needs_code:
        store = MemoryStore()
    else:
        return None
    secret = settings.code_secret or secrets.token_urlsafe(32)
    briefing = MockBriefingService() if settings.mock else BriefingService(settings.api_key)
    wording = json.loads((STATIC / "guardian" / "strings.json").read_text("utf-8"))
    voices = MockFamilyVoiceService() if settings.mock else FamilyVoiceService(settings.api_key)
    return Guardians(store, Push(secret), briefing, secret, wording, voices)


guardians = start_guardians(settings)


class ScriptIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TRANSCRIPT_CHARS)


class WarningIn(BaseModel):
    language: Literal[*WARNINGS] = "hi-IN"


class CodeIn(AdminIn):
    name: str = Field(min_length=1, max_length=40)
    minutes: int = Field(60, ge=1, le=1440)


def visitor(x_access_code: Annotated[str, Header()] = "") -> Visitor | None:
    """Who is asking. None means this server does not ask for codes."""
    if not settings.needs_code:
        return None
    if not settings.code_secret:
        raise HTTPException(
            503,
            "CODE_SECRET is missing. On your own computer, you can set OPEN_ACCESS=true instead.",
        )
    person = read_open_code(x_access_code) or read_code(settings.code_secret, x_access_code)
    if person is None or person.name in settings.blocked:
        raise HTTPException(401, "This access code does not work.")
    return person


def open_code() -> str:
    """The code that the pages show to every visitor, or nothing if it would not work."""
    person = read_open_code(OPEN_CODE)
    works = (
        settings.needs_code
        and settings.code_secret
        and person
        and person.name not in settings.blocked
    )
    return OPEN_CODE if works else ""


AnyVisitor = Annotated[Visitor | None, Depends(visitor)]


def count_clip(person: Visitor | None) -> None:
    """Call this just before using Sarvam."""
    if person and not usage.take_clip(person):
        raise HTTPException(429, NO_MINUTES)


async def check_admin(password: str) -> None:
    if not (settings.admin_password and settings.code_secret):
        raise HTTPException(
            503, "Set ADMIN_PASSWORD (12 or more characters) and CODE_SECRET (32 or more) first."
        )
    async with password_check:
        if not hmac.compare_digest(password.encode(), settings.admin_password.encode()):
            await asyncio.sleep(WRONG_PASSWORD_SECONDS)
            raise HTTPException(401, "Wrong admin password.")


def ready[T](service: T | None) -> T:
    if service is None:
        raise HTTPException(
            503, "SARVAM_API_KEY is missing. Add it to .env, or set MOCK_SARVAM=true."
        )
    return service


@app.exception_handler(ApiError)
async def sarvam_error(_: Request, error: ApiError) -> JSONResponse:
    messages = {
        401: "Sarvam rejected the API key. Check SARVAM_API_KEY.",
        402: "Sarvam credits have run out.",
        403: "Sarvam rejected the API key. Check SARVAM_API_KEY.",
        429: "Too many requests to Sarvam. Wait a moment and try again.",
    }
    # Log the status only: the error body could repeat parts of the call.
    logger.error("Sarvam API error, status %s", error.status_code)
    detail = messages.get(error.status_code, "Sarvam could not process this request.")
    return JSONResponse({"detail": detail}, status_code=502)


@app.exception_handler(HTTPError)
async def network_error(_: Request, error: HTTPError) -> JSONResponse:
    logger.error("Could not reach Sarvam: %s", type(error).__name__)
    return JSONResponse({"detail": "Could not reach Sarvam. Check your internet."}, status_code=502)


@app.exception_handler(Unavailable)
async def sarvam_too_slow(_: Request, error: Unavailable) -> JSONResponse:
    logger.error("Sarvam: %s", error)
    return JSONResponse({"detail": str(error)}, status_code=502)


@app.get("/api/health")
async def health() -> dict:
    mode = "mock" if settings.mock else "live" if settings.api_key else "missing_key"
    return {
        "status": "ok",
        "mode": mode,
        "needs_code": settings.needs_code,
        "open_code": open_code(),
        "guardians": guardians is not None,
    }


@app.get("/api/scams")
async def scams() -> list[dict]:
    """The scams that the app knows and the news report about each, for the home page."""
    shown = ("id", "name", "publisher", "date", "url")
    return [{key: pattern[key] for key in shown} for pattern in PATTERNS.values()]


@app.get("/api/timings")
async def timings() -> dict:
    """How fast the checks are since this server started. Only numbers, never words or names."""
    steps = {name: getattr(detection, name) for name in STEPS} if detection else {}
    return {
        "since": started.isoformat(timespec="seconds"),
        "steps": {name: step.report() for name, step in steps.items()},
        "clip": clip_times.report(),
    }


@app.get("/api/code")
async def code(person: AnyVisitor) -> dict:
    """Check an access code before a call. It uses no minutes and no credits."""
    if person and not usage.has_time(person):
        raise HTTPException(429, NO_MINUTES)
    return {"name": person.name if person else ""}


@app.post("/api/admin/code")
async def new_code(body: CodeIn) -> dict:
    await check_admin(body.password)
    try:
        return {"code": make_code(settings.code_secret, body.name, body.minutes)}
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@app.post("/api/admin/usage")
async def usage_today(body: AdminIn) -> dict:
    await check_admin(body.password)
    people = [
        {"name": person.name, "minutes": person.minutes, "used": round(seconds / 60, 1)}
        for person, seconds in usage.today().most_common()
    ]
    return {"people": people, "blocked": sorted(settings.blocked)}


async def ask_guardians(family: str, call: str, heard: str, transcript: str, risk: dict):
    """Whatever goes wrong here, the person on the call must still get the app's own warning."""
    if not (guardians and family and call):
        return None
    try:
        return await guardians.hear(family, call, heard, transcript, risk)
    except Exception as error:
        logger.error("Guardians: %s", type(error).__name__)
        return None


@contextmanager
def lap(laps: dict[str, float], name: str, times: Times | None = None):
    """Note how long a part took, also when it fails."""
    began = time.perf_counter()
    try:
        yield
    finally:
        laps[name] = time.perf_counter() - began
        if times:
            times.add(laps[name])


@app.post("/api/analyze")
async def analyze(
    response: Response,
    person: AnyVisitor,
    family: Family,
    file: Annotated[UploadFile, File()],
    history: Annotated[str, Form()] = "",
    call: Annotated[str, Form(pattern=r"^([A-Za-z0-9-]{16,64})?$")] = "",
) -> dict:
    """Score one clip (30 seconds or less) together with everything said before it.

    With an X-Phone-Key header and a call id, the phone's guardians can help if it is yellow or red.
    """
    detector = ready(detection)
    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if not audio:
        raise HTTPException(400, "The audio clip is empty.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "The audio clip is too large.")
    count_clip(person)

    # Browsers send "audio/webm;codecs=opus"; Sarvam expects plain "audio/webm".
    content_type = (file.content_type or "audio/webm").split(";")[0]
    laps = {}
    # Another phone must not get these words, even if it knew the id of this call.
    own_call = f"{family} {call}" if call else ""
    with lap(laps, "clip", clip_times):
        with lap(laps, "speech"):
            text, language = await detector.transcribe(audio, content_type, history)
        missed = unscored.of(own_call)
        heard = "\n".join(part for part in (missed, text) if part)
        transcript = "\n".join(part for part in (history.strip(), heard) if part)
        transcript = transcript[-MAX_TRANSCRIPT_CHARS:]
        try:
            with lap(laps, "decision"):
                risk, checked_by = await detector.judge(transcript)
        except Exception:
            unscored.keep(own_call, heard[-MAX_TRANSCRIPT_CHARS:])
            raise
        unscored.forget(own_call)
        with lap(laps, "guardians"):
            answer = await ask_guardians(family, call, heard, transcript, risk)
    # Browsers show these in their developer tools, next to the request.
    response.headers["Server-Timing"] = ", ".join(
        f"{name};dur={seconds * 1000:.0f}" for name, seconds in laps.items()
    )
    return {
        "text": text,
        "language": language,
        "transcript": transcript,
        "risk": risk,
        "checked_by": checked_by,
        "guardians": answer,
    }


@app.post("/api/analyze-text")
async def analyze_text(person: AnyVisitor, script: ScriptIn) -> dict:
    """Score a written call script. Useful for testing without a microphone."""
    detector = ready(detection)
    count_clip(person)
    return {"risk": score_risk(await detector.detect_signals(script.text))}


async def family_warning(family: str, language: str) -> dict | None:
    """Whatever goes wrong here, the phone must still get the usual warning."""
    if not (guardians and family):
        return None
    try:
        found = await guardians.voice(family, language)
    except Exception as error:
        logger.error("Family voice: %s", type(error).__name__)
        return None
    if not found:
        return None
    return {"text": MESSAGES[language], "audio": found.sound, "name": found.name}


@app.post("/api/warning")
async def warning(_: AnyVisitor, family: Family, body: WarningIn) -> dict:
    """Return the warning text and its audio (base64 WAV, or null in mock mode).

    With an X-Phone-Key header, a guardian of this phone may have recorded it in their own voice.
    A valid code is enough here, because a call can turn red on the day's last minute.
    """
    service = ready(voice)
    if own := await family_warning(family, body.language):
        return own
    return {"text": WARNINGS[body.language][1], "audio": await service.speak(body.language)}


app.include_router(make_router(guardians, visitor))
app.include_router(make_code_router(guardians, lambda: settings.code_secret, check_admin))
app.include_router(make_letter_router(lambda: ready(letters), visitor, count_clip))
app.include_router(make_story_router(lambda: ready(stories), visitor, count_clip))


# Without this, a server that does not know Android apps sends the download as text.
mimetypes.add_type("application/vnd.android.package-archive", ".apk")


class Pages(StaticFiles):
    """The web pages. An address that does not exist gets 404.html."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        # Browsers must ask whether a file changed, or an update could mix old and new files.
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response


app.mount("/", Pages(directory=STATIC, html=True))
