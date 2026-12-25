"""Access codes, the daily limit and the admin page's requests."""

import asyncio
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import access, main
from app.access import INDIA, Usage, Visitor, make_code, read_code
from app.warning import WarningService

SECRET = "a-test-secret-that-is-long-enough-0001"
PASSWORD = "test-admin-password"
CLIP = {"file": ("clip", b"fake audio", "audio/webm")}
CLIPS_IN_A_MINUTE = 60 // access.CLIP_SECONDS
client = TestClient(main.app)


@pytest.fixture
def locked(monkeypatch):
    """A server that asks for codes, with fake Sarvam answers."""

    def use(**changes):
        # Every value is set here, so that nobody's own .env can change the result.
        usual = {
            "mock": False,
            "open_access": False,
            "code_secret": SECRET,
            "admin_password": PASSWORD,
            "blocked": frozenset(),
        }
        monkeypatch.setattr(main, "settings", replace(main.settings, **usual | changes))

    monkeypatch.setattr(main, "usage", Usage())
    monkeypatch.setattr(main, "WRONG_PASSWORD_SECONDS", 0)
    use()
    return use


def header(name="Amma", minutes=60, secret=SECRET):
    return {"X-Access-Code": make_code(secret, name, minutes)}


def test_codes_are_recognised_without_a_list():
    code = make_code(SECRET, "Judge 1", 180)
    assert code.startswith("JUDGE1-180-")
    assert read_code(SECRET, code) == Visitor("JUDGE1", 180)
    assert read_code(SECRET, f" {code.lower()} ") == Visitor("JUDGE1", 180)


@pytest.mark.parametrize("change", ["JUDGE2-180-", "JUDGE1-999-"])
def test_changing_a_name_or_limit_breaks_the_code(change):
    signature = make_code(SECRET, "Judge 1", 180).split("-")[2]
    assert read_code(SECRET, change + signature) is None


@pytest.mark.parametrize(
    "typed", ["", "AMMA", "AMMA-60-", "AMMA-60-22222222", "अम्मा-60-X", "A-0-X"]
)
def test_made_up_codes_are_refused(typed):
    assert read_code(SECRET, typed) is None


def test_another_secret_cancels_every_code():
    assert read_code("another-secret", make_code(SECRET, "Amma", 60)) is None


def test_nothing_reaches_sarvam_without_a_code(locked, monkeypatch):
    for name in ("detect_signals", "transcribe"):
        monkeypatch.setattr(main.detection, name, AsyncMock(side_effect=AssertionError))
    monkeypatch.setattr(main.voice, "speak", AsyncMock(side_effect=AssertionError))
    for headers in ({}, {"X-Access-Code": "AMMA-60-22222222"}, header(secret="x" * 40)):
        assert client.get("/api/code", headers=headers).status_code == 401
        assert client.post("/api/analyze", files=CLIP, headers=headers).status_code == 401
        text = client.post("/api/analyze-text", json={"text": "hello"}, headers=headers)
        assert text.status_code == 401
        assert client.post("/api/warning", json={}, headers=headers).status_code == 401
    assert client.get("/api/health").json()["needs_code"] is True


def test_a_good_code_works(locked):
    assert client.get("/api/code", headers=header()).json() == {"name": "AMMA"}
    assert client.post("/api/analyze", files=CLIP, headers=header()).status_code == 200


def test_a_real_key_without_a_secret_stays_closed(locked):
    locked(code_secret="")
    response = client.post("/api/analyze", files=CLIP, headers=header())
    assert response.status_code == 503
    assert "CODE_SECRET" in response.json()["detail"]


def test_open_access_needs_no_code(locked):
    locked(open_access=True)
    assert client.post("/api/analyze", files=CLIP).status_code == 200


def test_a_blocked_name_stops_working(locked):
    locked(blocked=frozenset({"AMMA"}))
    assert client.get("/api/code", headers=header()).status_code == 401
    assert client.get("/api/code", headers=header("Judge 1")).status_code == 200


def test_minutes_run_out_but_the_warning_still_speaks(locked):
    amma = header(minutes=1)
    for _ in range(CLIPS_IN_A_MINUTE):
        assert client.post("/api/analyze", files=CLIP, headers=amma).status_code == 200
    assert client.post("/api/analyze", files=CLIP, headers=amma).status_code == 429
    assert client.get("/api/code", headers=amma).status_code == 429
    assert client.post("/api/warning", json={}, headers=amma).status_code == 200
    assert client.post("/api/analyze", files=CLIP, headers=header("Judge 1")).status_code == 200


def test_minutes_come_back_at_midnight_in_india(monkeypatch):
    now = SimpleNamespace(value=datetime(2026, 12, 26, 23, 59, tzinfo=INDIA))
    monkeypatch.setattr(access, "datetime", SimpleNamespace(now=lambda zone: now.value))
    usage, amma = Usage(), Visitor("AMMA", 1)
    for _ in range(CLIPS_IN_A_MINUTE):
        usage.add_clip(amma)
    assert not usage.has_time(amma)
    now.value = datetime(2026, 12, 27, 0, 0, tzinfo=INDIA)
    assert usage.has_time(amma)


def test_admin_makes_codes_and_sees_use(locked):
    body = {"password": PASSWORD, "name": "Judge 1", "minutes": 180}
    code = client.post("/api/admin/code", json=body).json()["code"]
    client.post("/api/analyze", files=CLIP, headers={"X-Access-Code": code})
    assert client.post("/api/admin/usage", json={"password": PASSWORD}).json() == {
        "people": [{"name": "JUDGE1", "minutes": 180, "used": 0.1}],
        "blocked": [],
    }
    assert client.post("/api/admin/code", json=body | {"name": "अम्मा"}).status_code == 400


def test_admin_needs_the_password(locked):
    for path, body in (("code", {"name": "Amma"}), ("usage", {})):
        response = client.post(f"/api/admin/{path}", json=body | {"password": "wrong"})
        assert response.status_code == 401
        assert "code" not in response.json()
    locked(admin_password="")
    response = client.post("/api/admin/code", json={"password": "", "name": "Amma"})
    assert response.status_code == 503


def test_short_secrets_count_as_missing(monkeypatch):
    monkeypatch.setenv("CODE_SECRET", "short")
    monkeypatch.setenv("ADMIN_PASSWORD", "short")
    monkeypatch.setenv("BLOCKED_CODES", "amma, Judge1")
    settings = main.load_settings()
    assert (settings.code_secret, settings.admin_password) == ("", "")
    assert settings.blocked == {"AMMA", "JUDGE1"}


def test_each_spoken_warning_is_made_once():
    service = WarningService("test-key", "bulbul:v4-flash")
    convert = AsyncMock(return_value=SimpleNamespace(audios=["UklGRg=="]))
    service._client = SimpleNamespace(text_to_speech=SimpleNamespace(convert=convert))

    async def twice():
        return [await service.speak("hi-IN"), await service.speak("hi-IN")]

    assert asyncio.run(twice()) == ["UklGRg=="] * 2
    convert.assert_awaited_once()
