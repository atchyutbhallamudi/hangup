import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from app import main
from app.risk import SIGNALS
from app.sarvam import MockSarvamService, SarvamService

client = TestClient(main.app)
CLIP = {"file": ("clip", b"fake audio", "audio/webm;codecs=opus")}


def test_health_reports_mock_mode():
    assert client.get("/api/health").json() == {"status": "ok", "mode": "mock"}


def test_risk_rises_during_a_scam_call():
    history, scores = "", []
    for _ in MockSarvamService.LINES:
        result = client.post("/api/analyze", files=CLIP, data={"history": history}).json()
        history = result["transcript"]
        scores.append(result["risk"]["score"])
    assert scores == sorted(scores)
    assert result["risk"]["level"] == "high"


def test_ordinary_script_is_low():
    response = client.post("/api/analyze-text", json={"text": "Hi Amma, did you have lunch?"})
    assert response.json()["risk"]["level"] == "low"


def test_empty_and_oversized_clips_are_rejected(monkeypatch):
    assert client.post("/api/analyze", files={"file": ("c", b"")}).status_code == 400
    monkeypatch.setattr(main, "MAX_AUDIO_BYTES", 4)
    assert client.post("/api/analyze", files=CLIP).status_code == 413


def test_warning_rejects_unknown_language():
    assert client.post("/api/warning", json={"language": "hi-IN"}).json()["text"]
    assert client.post("/api/warning", json={"language": "xx"}).status_code == 422


def test_missing_key_gives_a_clear_message(monkeypatch):
    monkeypatch.setattr(main, "service", None)
    response = client.post("/api/analyze-text", json={"text": "hello"})
    assert response.status_code == 503
    assert "SARVAM_API_KEY" in response.json()["detail"]


@pytest.mark.parametrize(("status", "words"), [(402, "credits"), (403, "key"), (500, "process")])
def test_sarvam_errors_are_explained(monkeypatch, status, words):
    async def fail(_):
        raise ApiError(status_code=status, body={"secret": "call text"})

    monkeypatch.setattr(main.service, "detect_signals", fail)
    response = client.post("/api/analyze-text", json={"text": "hello"})
    assert response.status_code == 502
    assert words in response.json()["detail"]
    assert "call text" not in response.text


def test_real_service_sends_the_documented_requests():
    """Checks what we send to the SDK, without calling Sarvam."""
    sent = {}

    def record(name, reply):
        async def call(**kwargs):
            sent[name] = kwargs
            return reply

        return call

    answers = {name: SimpleNamespace(noul=0.5) for name in SIGNALS}
    service = SarvamService("test-key", "bulbul:v4-flash")
    service._client = SimpleNamespace(
        speech_to_text=SimpleNamespace(
            transcribe=record("stt", SimpleNamespace(transcript=" Hello ", language_code=None))
        ),
        decisions=SimpleNamespace(create=record("prism", SimpleNamespace(answers=answers))),
        text_to_speech=SimpleNamespace(convert=record("tts", SimpleNamespace(audios=["UklGRg=="]))),
    )

    assert asyncio.run(service.transcribe(b"a", "audio/webm", "")) == ("Hello", "unknown")
    assert asyncio.run(service.detect_signals("hi")) == {name: 0.5 for name in SIGNALS}
    assert asyncio.run(service.speak_warning("hi-IN")) == "UklGRg=="
    assert sent["stt"]["file"] == ("clip.webm", b"a", "audio/webm")
    assert (sent["stt"]["model"], sent["stt"]["mode"]) == ("saaras:v4", "translate")
    assert sent["prism"]["model"] == "sarvam-prism"
    assert all(q["type"] == "noul" for q in sent["prism"]["questions"].values())
    assert sent["tts"]["model"] == "bulbul:v4-flash"
