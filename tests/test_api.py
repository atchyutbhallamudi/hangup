import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from app import main
from app.radar import PATTERNS
from app.sarvam import MockDetectionService

client = TestClient(main.app)
CLIP = {"file": ("clip", b"fake audio", "audio/webm;codecs=opus")}


def test_health_reports_mock_mode():
    assert client.get("/api/health").json() == {
        "status": "ok",
        "mode": "mock",
        "needs_code": False,
        "open_code": "",
        "guardians": True,
    }


def test_the_home_page_can_list_the_known_scams():
    scams = client.get("/api/scams").json()
    assert {scam["id"] for scam in scams} == PATTERNS.keys()
    # The way we recognise a scam stays on the server.
    assert all(scam.keys() == {"id", "name", "publisher", "date", "url"} for scam in scams)


def test_browsers_check_for_a_newer_page():
    page = client.get("/style.css")
    assert page.headers["cache-control"] == "no-cache"
    again = client.get("/style.css", headers={"If-None-Match": page.headers["etag"]})
    assert again.status_code == 304


def test_phones_get_the_android_app_as_an_app():
    """Sent as another type, some phones save it as a text or a zip file."""
    app = client.get("/app/HangUp.apk")
    assert app.headers["content-type"] == "application/vnd.android.package-archive"
    assert app.content.startswith(b"PK")


def test_a_wrong_address_gets_a_page_people_can_read():
    page = client.get("/no/such/page")
    assert page.status_code == 404
    assert page.text.startswith("<!doctype html>")
    assert page.headers["x-content-type-options"] == "nosniff"


def test_risk_rises_during_a_scam_call():
    history, scores = "", []
    for _ in MockDetectionService.LINES:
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
    monkeypatch.setattr(main, "detection", None)
    response = client.post("/api/analyze-text", json={"text": "hello"})
    assert response.status_code == 503
    assert "SARVAM_API_KEY" in response.json()["detail"]


@pytest.mark.parametrize(("status", "words"), [(402, "credits"), (403, "key"), (500, "process")])
def test_sarvam_errors_are_explained(monkeypatch, status, words):
    async def fail(_):
        raise ApiError(status_code=status, body={"secret": "call text"})

    monkeypatch.setattr(main.detection, "detect_signals", fail)
    response = client.post("/api/analyze-text", json={"text": "hello"})
    assert response.status_code == 502
    assert words in response.json()["detail"]
    assert "call text" not in response.text
