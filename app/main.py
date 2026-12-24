"""Web server: receives short audio clips and returns a running scam risk."""

import logging
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from httpx import HTTPError
from pydantic import BaseModel, Field
from sarvamai.core.api_error import ApiError

from app.config import load_settings
from app.risk import score_risk
from app.sarvam import DetectionService, MockDetectionService
from app.warning import WARNINGS, MockWarningService, WarningService

MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_TRANSCRIPT_CHARS = 12_000

logger = logging.getLogger("uvicorn.error")
settings = load_settings()
app = FastAPI(title="Scam Call Shield")

if settings.mock:
    detection, voice = MockDetectionService(), MockWarningService()
elif settings.api_key:
    detection = DetectionService(settings.api_key)
    voice = WarningService(settings.api_key, settings.tts_model)
else:
    detection = voice = None


class ScriptIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TRANSCRIPT_CHARS)


class WarningIn(BaseModel):
    language: Literal["hi-IN", "te-IN", "en-IN"] = "hi-IN"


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


@app.get("/api/health")
async def health() -> dict:
    mode = "mock" if settings.mock else "live" if settings.api_key else "missing_key"
    return {"status": "ok", "mode": mode}


@app.post("/api/analyze")
async def analyze(
    file: Annotated[UploadFile, File()],
    history: Annotated[str, Form()] = "",
) -> dict:
    """Score one clip (30 seconds or less) together with everything said before it."""
    detector = ready(detection)
    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if not audio:
        raise HTTPException(400, "The audio clip is empty.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "The audio clip is too large.")

    # Browsers send "audio/webm;codecs=opus"; Sarvam expects plain "audio/webm".
    content_type = (file.content_type or "audio/webm").split(";")[0]
    text, language = await detector.transcribe(audio, content_type, history)
    transcript = "\n".join(part for part in (history.strip(), text) if part)
    transcript = transcript[-MAX_TRANSCRIPT_CHARS:]
    signals = await detector.detect_signals(transcript) if transcript else {}
    return {
        "text": text,
        "language": language,
        "transcript": transcript,
        "risk": score_risk(signals),
    }


@app.post("/api/analyze-text")
async def analyze_text(script: ScriptIn) -> dict:
    """Score a written call script. Useful for testing without a microphone."""
    return {"risk": score_risk(await ready(detection).detect_signals(script.text))}


@app.post("/api/warning")
async def warning(body: WarningIn) -> dict:
    """Return the warning text and its audio (base64 WAV, or null in mock mode)."""
    audio = await ready(voice).speak(body.language)
    return {"text": WARNINGS[body.language][1], "audio": audio}


app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "static", html=True))
