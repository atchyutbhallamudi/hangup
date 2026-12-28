"""The warning in a guardian's own voice, without calling Sarvam."""

import asyncio
import io
import wave
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sarvamai.core.api_error import ApiError

from app.family_voice import (
    AGREED,
    CALL_ME,
    CLONED_SECONDS,
    MESSAGES,
    FamilyVoiceService,
    MockFamilyVoiceService,
    Unusable,
    as_wav,
    cut,
    make_warning,
)
from app.warning import WARNINGS

RATE = 16_000


def recording(seconds: float, rate: int = RATE) -> bytes:
    return as_wav(bytes(int(seconds * rate) * 2), rate)


def seconds_of(clip: bytes) -> float:
    with wave.open(io.BytesIO(clip)) as sound:
        return sound.getnframes() / sound.getframerate()


def fake(agrees=1.0, speak="UklGRg=="):
    speaks = {"side_effect": speak} if isinstance(speak, Exception) else {"return_value": speak}
    return SimpleNamespace(agrees=AsyncMock(return_value=agrees), speak=AsyncMock(**speaks))


def test_the_message_only_differs_in_whom_to_call():
    assert MESSAGES.keys() == CALL_ME.keys() == WARNINGS.keys()
    for language, (family, me) in CALL_ME.items():
        assert WARNINGS[language][1].endswith(family), language
        assert MESSAGES[language] == WARNINGS[language][1].removesuffix(family) + me, language


def test_only_the_beginning_is_used_for_the_voice():
    assert seconds_of(cut(recording(9))) == 9
    assert seconds_of(cut(recording(25))) == CLONED_SECONDS


@pytest.mark.parametrize(
    "clip",
    [
        b"",
        b"not a sound",
        recording(4),  # too short to copy a voice
        recording(31),
        recording(9, rate=8_000),  # a phone line does not sound like the person
        recording(9)[:2_000],  # the header claims more than there is
    ],
)
def test_a_recording_that_cannot_be_used_costs_nothing(clip):
    service = fake()
    with pytest.raises(Unusable, match="voiceShort"):
        asyncio.run(make_warning(service, clip, "hi-IN"))
    service.agrees.assert_not_awaited()


def test_without_consent_no_voice_is_copied():
    service = fake(agrees=AGREED - 0.01)
    with pytest.raises(Unusable, match="voiceDisagree"):
        asyncio.run(make_warning(service, recording(9), "hi-IN"))
    service.speak.assert_not_awaited()


def test_consent_must_be_in_the_part_that_is_copied():
    service = fake()
    asyncio.run(make_warning(service, recording(25), "hi-IN"))
    [checked], [copied, _] = service.agrees.await_args.args, service.speak.await_args.args
    assert checked == copied and seconds_of(copied) == CLONED_SECONDS


def test_a_recording_that_sarvam_refuses():
    for status, expected in ((422, Unusable), (429, ApiError), (500, ApiError)):
        service = fake(speak=ApiError(status_code=status, body={}))
        with pytest.raises(expected):
            asyncio.run(make_warning(service, recording(9), "hi-IN"))


def test_silence_is_not_consent():
    service = FamilyVoiceService("test-key")
    transcribe = AsyncMock(return_value=SimpleNamespace(transcript="  "))
    create = AsyncMock()
    service._client = SimpleNamespace(
        speech_to_text=SimpleNamespace(transcribe=transcribe),
        decisions=SimpleNamespace(create=create),
    )
    assert asyncio.run(service.agrees(recording(9))) == 0
    create.assert_not_awaited()


def test_the_voice_only_says_our_message_and_is_not_saved_at_sarvam():
    service = FamilyVoiceService("test-key")
    convert = AsyncMock(return_value=SimpleNamespace(audio_b64="UklGRg==", audio=None))
    cloning = SimpleNamespace(convert=convert)  # without create_voice, so using it would fail
    service._client = SimpleNamespace(voice_cloning=cloning)
    assert asyncio.run(service.speak(b"clip", "te-IN")) == "UklGRg=="
    sent = convert.await_args.kwargs
    assert (sent["text"], sent["language_code"]) == (MESSAGES["te-IN"], "te-IN")
    assert "voice_id" not in sent


def test_the_mock_works_without_a_key():
    assert asyncio.run(make_warning(MockFamilyVoiceService(), recording(9), "hi-IN"))
