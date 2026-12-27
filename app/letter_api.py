"""Web addresses for checking a letter."""

from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from app.access import Visitor
from app.briefing import LANGUAGES
from app.letter import Unreadable, check_letter, spoken_warning

MAX_LETTER_BYTES = 10 * 1024 * 1024  # photos from a phone are often 3 to 6 MB
Language = Literal[*LANGUAGES]
# We look at the first bytes, because the name and type of a file can be wrong.
KINDS = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n": "image/png", b"%PDF-": "application/pdf"}


class LetterWarningIn(BaseModel):
    language: Language = "hi-IN"


def kind_of(data: bytes) -> str | None:
    return next((kind for start, kind in KINDS.items() if data.startswith(start)), None)


def make_router(ready: Callable, visitor: Callable, count: Callable) -> APIRouter:
    """ready() gives the letter service, or the usual error if this server has no API key."""
    router = APIRouter(prefix="/api/letter")
    AnyVisitor = Annotated[Visitor | None, Depends(visitor)]

    @router.post("")
    async def letter(
        person: AnyVisitor,
        file: Annotated[UploadFile, File()],
        language: Annotated[Language, Form()] = "en-IN",
    ) -> dict:
        """Read a photo or PDF of a letter, say what it wants, and score it for scam signs."""
        service = ready()
        data = await file.read(MAX_LETTER_BYTES + 1)
        if not data:
            raise HTTPException(400, "The file is empty.")
        if len(data) > MAX_LETTER_BYTES:
            raise HTTPException(413, "The file is too large. The limit is 10 MB.")
        kind = kind_of(data)
        if not kind:
            raise HTTPException(415, "Send a photo (JPG or PNG) or a PDF.")
        count(person)
        try:
            return await check_letter(service, data, kind, language)
        except Unreadable as error:
            raise HTTPException(422, str(error)) from error

    @router.post("/warning")
    async def warning(_: AnyVisitor, body: LetterWarningIn) -> dict:
        """The spoken warning for a red letter: its text and base64 WAV, or null in mock mode."""
        audio = await ready().speak(body.language)
        return {"text": spoken_warning(body.language), "audio": audio}

    return router
