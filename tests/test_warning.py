"""Checks what we send to Bulbul, without calling Sarvam."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.warning import WARNINGS, WarningService


@pytest.mark.parametrize("language", WARNINGS)
def test_bulbul_speaks_the_warning_in_each_language(language):
    service = WarningService("test-key", "bulbul:v4-flash")
    convert = AsyncMock(return_value=SimpleNamespace(audios=["UklGRg=="]))
    service._client = SimpleNamespace(text_to_speech=SimpleNamespace(convert=convert))

    assert asyncio.run(service.speak(language)) == "UklGRg=="
    speaker, text = WARNINGS[language]
    convert.assert_awaited_once_with(
        text=text, language_code=language, speaker=speaker, model="bulbul:v4-flash"
    )
