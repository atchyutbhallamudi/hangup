"""Checks what we send to Saaras and Prism, without calling Sarvam."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.radar import pattern_questions, pick_question
from app.risk import ASKS, SIGNALS
from app.sarvam import DetectionService
from app.trap import trap_questions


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
    asked = SIGNALS.keys() | pattern_questions().keys() | trap_questions().keys() | {ASKS}
    answers = {name: SimpleNamespace(noul=0.5) for name in asked}
    answers["pick"] = SimpleNamespace(probabilities={"prize": 0.9, "none": 0.1})
    create = AsyncMock(return_value=SimpleNamespace(answers=answers))
    service._client = SimpleNamespace(decisions=SimpleNamespace(create=create))

    assert asyncio.run(service.detect_signals("hi")) == {name: 0.5 for name in asked} | {
        "pick:prize": 0.9,
        "pick:none": 0.1,
    }
    sent = create.await_args.kwargs
    assert sent["model"] == "sarvam-prism"
    assert sent["questions"].pop("pick") == pick_question()
    assert sent["questions"].keys() == asked
    assert all(question["type"] == "noul" for question in sent["questions"].values())
