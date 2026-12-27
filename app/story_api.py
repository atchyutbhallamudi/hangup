"""Web addresses for telling what happened after a scam."""

from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, StringConstraints

from app.access import Visitor
from app.briefing import LANGUAGES
from app.story import MAX_STORY_CHARS, NotAStory, NotHeard, draft

MAX_CLIP_BYTES = 10_000_000  # Dictate takes 30 seconds and 10 MB at most


class StoryIn(BaseModel):
    text: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_STORY_CHARS),
    ]
    language: Literal[*LANGUAGES] = "en-IN"


def make_router(ready: Callable, visitor: Callable, count: Callable) -> APIRouter:
    """ready() gives the story service, or the usual error if this server has no API key."""
    router = APIRouter(prefix="/api/story")
    AnyVisitor = Annotated[Visitor | None, Depends(visitor)]

    @router.post("/listen")
    async def listen(person: AnyVisitor, file: Annotated[UploadFile, File()]) -> dict:
        """Write down one clip of 30 seconds or less, without pauses and corrected mistakes."""
        service = ready()
        audio = await file.read(MAX_CLIP_BYTES + 1)
        if not audio:
            raise HTTPException(400, "The audio clip is empty.")
        if len(audio) > MAX_CLIP_BYTES:
            raise HTTPException(413, "The audio clip is too large.")
        count(person)
        # Browsers send "audio/webm;codecs=opus".
        kind = (file.content_type or "audio/webm").split(";")[0]
        try:
            return {"text": await service.listen(audio, kind)}
        except NotHeard as error:
            raise HTTPException(422, str(error)) from error

    @router.post("/complaint")
    async def complaint(person: AnyVisitor, story: StoryIn) -> dict:
        """Draft a complaint from the text, after the person has corrected it. Nothing is sent."""
        service = ready()
        count(person)
        try:
            return await draft(service, story.text, story.language)
        except NotAStory as error:
            raise HTTPException(422, str(error)) from error

    return router
