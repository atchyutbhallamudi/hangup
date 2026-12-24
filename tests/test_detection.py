"""Checks what we send to Saaras and Prism, without calling Sarvam."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.risk import SIGNALS
from app.sarvam import DetectionService


def test_saaras_translates_clips_to_english():
    service = DetectionService("test-key")
    transcribe = AsyncMock(return_value=SimpleNamespace(transcript=" Hello ", language_code=None))
    service._client = SimpleNamespace(speech_to_text=SimpleNamespace(transcribe=transcribe))

    assert asyncio.run(service.transcribe(b"a", "audio/webm", "")) == ("Hello", "unknown")
    sent = transcribe.await_args.kwargs
    assert sent["file"] == ("clip.webm", b"a", "audio/webm")
    assert (sent["model"], sent["mode"]) == ("saaras:v4", "translate")


def test_prism_is_asked_every_question():
    service = DetectionService("test-key")
    answers = {name: SimpleNamespace(noul=0.5) for name in SIGNALS}
    create = AsyncMock(return_value=SimpleNamespace(answers=answers))
    service._client = SimpleNamespace(decisions=SimpleNamespace(create=create))

    assert asyncio.run(service.detect_signals("hi")) == {name: 0.5 for name in SIGNALS}
    sent = create.await_args.kwargs
    assert sent["model"] == "sarvam-prism"
    assert sent["questions"].keys() == SIGNALS.keys()
    assert all(question["type"] == "noul" for question in sent["questions"].values())
