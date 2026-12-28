"""Guardians: linking, alerts, the live script, and what the protected phone is told."""

import asyncio
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import FastAPI
from fastapi.testclient import TestClient
from py_vapid import b64urlencode
from pywebpush import WebPushException
from requests import TooManyRedirects

from app import guardians as rules
from app import main, push, reliable
from app.briefing import MockBriefingService
from app.family_voice import MESSAGES, MockFamilyVoiceService, as_wav
from app.guardian_api import make_router
from app.guardians import Guardians, Refused, fingerprint
from app.push import Push, is_push_service
from app.store import COLUMNS, Guardian, MemoryStore, PostgresStore, Voice

SECRET = "a-test-secret-that-is-long-enough-0001"
PHONE = {"X-Phone-Key": "p" * 64}
OTHER_PHONE = {"X-Phone-Key": "q" * 64}
CALL = "call-0123456789abcdef"
CLIP = {"file": ("clip", b"fake audio", "audio/webm")}
SUBSCRIPTION = {
    "endpoint": "https://fcm.googleapis.com/fcm/send/abc",
    "keys": {"p256dh": "key", "auth": "auth"},
}
NOTHING = {"reasons": [], "match": None, "dodged": False}
LOW = {**NOTHING, "level": "low"}
MEDIUM = {**NOTHING, "level": "medium", "reasons": ["Claims to be from an authority"]}
HIGH = {**NOTHING, "level": "high", "reasons": ["Asks for money"]}
SCAM = {"id": "sim-block", "name": "Fake call saying your phone number will be blocked"}
OTHER_SCAM = {"id": "kyc-update", "name": "Fake bank call asking you to update KYC"}


class FakePush:
    public_key = "public"

    def __init__(self):
        self.sent = []
        self.works = True

    async def send(self, subscription, message):
        self.sent.append(message)
        return self.works


@pytest.fixture
def server(monkeypatch):
    """The real app with an empty store, fake alerts, and one event loop for the whole test."""
    service = Guardians(
        MemoryStore(),
        FakePush(),
        MockBriefingService(),
        SECRET,
        main.guardians._wording,
        MockFamilyVoiceService(),
    )
    api = FastAPI()
    api.include_router(make_router(service, main.visitor))
    api.add_api_route("/api/analyze", main.analyze, methods=["POST"])
    api.add_api_route("/api/warning", main.warning, methods=["POST"])
    monkeypatch.setattr(main, "guardians", service)
    with TestClient(api) as client:
        yield SimpleNamespace(client=client, service=service, push=service.push)


def invite(client, ward="Amma", phone=PHONE):
    answer = client.post("/api/guardians/invite", json={"name": ward}, headers=phone).json()
    return answer["link"].split("join=")[1]


def join(client, name="Ravi", phone=PHONE, alerts=True):
    body = {"invite": invite(client, phone=phone), "name": name, "language": "en-IN"}
    key = {"X-Guardian-Key": client.post("/api/guardian/join", json=body).json()["key"]}
    if alerts:
        body = {"language": "en-IN", "subscription": SUBSCRIPTION}
        assert client.put("/api/guardian/alerts", json=body, headers=key).json() == {"alerts": True}
    return key


@pytest.fixture
def say(server, monkeypatch):
    """Send one clip of a call, with a chosen risk level."""
    history = []

    def send(text, risk, phone=PHONE, call=CALL):
        async def transcribe(*_):
            return text, "en-IN"

        async def detect_signals(_):
            return {"any": 1}

        fake = SimpleNamespace(transcribe=transcribe, detect_signals=detect_signals)
        monkeypatch.setattr(main, "detection", reliable.Reliable(fake))
        monkeypatch.setattr(reliable, "score_risk", lambda _: risk)
        data = {"history": "\n".join(history), "call": call}
        answer = server.client.post("/api/analyze", files=CLIP, data=data, headers=phone)
        history.append(text)
        return answer.json()["guardians"]

    return send


def look(client, key, language="en-IN"):
    return client.get(f"/api/guardian?language={language}", headers=key).json()["call"]


def decide(client, key, scam, call=CALL):
    return client.post("/api/guardian/decide", json={"call": call, "scam": scam}, headers=key)


# Linking


def test_a_guardian_joins_with_an_invitation(server):
    key = join(server.client)
    page = server.client.get("/api/guardian", headers=key).json()
    nothing = {"phone": "", "call": None}
    assert page == {"ward": "Amma", "alerts": True, "push_key": "public", **nothing}
    [person] = server.client.get("/api/guardians", headers=PHONE).json()["guardians"]
    assert (person["name"], person["alerts"]) == ("Ravi", True)
    assert server.client.get("/api/guardians", headers=OTHER_PHONE).json() == {"guardians": []}


def test_the_store_never_holds_a_usable_key(server):
    key = join(server.client)["X-Guardian-Key"]
    saved = repr(server.service.store._people)
    assert key not in saved and PHONE["X-Phone-Key"] not in saved


def refusal(client, text, name="Ravi"):
    body = {"invite": text, "name": name, "language": "en-IN"}
    answer = client.post("/api/guardian/join", json=body)
    return answer.status_code, answer.json().get("detail")


def test_invitations_work_once_for_an_hour_and_cannot_be_changed(server, monkeypatch):
    text = invite(server.client)
    assert refusal(server.client, text)[0] == 200
    assert refusal(server.client, text) == (409, "inviteUsed")
    text = invite(server.client)
    family, rest = text.split(".", 1)
    for wrong in (f"{'0' * len(family)}.{rest}", text[:-1], "", "a.b.c.d.e", "é"):
        assert refusal(server.client, wrong) == (409, "inviteWrong")
    now = time.time()
    monkeypatch.setattr(rules.time, "time", lambda: now + rules.INVITE_SECONDS + 1)
    assert refusal(server.client, text) == (409, "inviteOld")


def test_at_most_two_guardians(server):
    join(server.client, "Ravi")
    join(server.client, "Priya")
    assert refusal(server.client, invite(server.client)) == (409, "inviteFull")


def test_names_in_any_language_survive_the_invitation(server):
    body = {"invite": invite(server.client, "అమ్మ"), "name": "రవి", "language": "te-IN"}
    assert server.client.post("/api/guardian/join", json=body).json()["ward"] == "అమ్మ"


def test_only_the_family_can_remove_a_guardian(server):
    key = join(server.client)
    [person] = server.client.get("/api/guardians", headers=PHONE).json()["guardians"]
    server.client.delete(f"/api/guardians/{person['id']}", headers=OTHER_PHONE)
    assert server.client.get("/api/guardian", headers=key).status_code == 200
    server.client.delete(f"/api/guardians/{person['id']}", headers=PHONE)
    assert server.client.get("/api/guardian", headers=key).status_code == 401


def test_a_removed_guardian_cannot_use_the_same_link_again(server):
    text = invite(server.client)
    assert refusal(server.client, text)[0] == 200
    [person] = server.client.get("/api/guardians", headers=PHONE).json()["guardians"]
    server.client.delete(f"/api/guardians/{person['id']}", headers=PHONE)
    assert refusal(server.client, text) == (409, "inviteUsed")
    assert "Ravi" not in repr(server.service.store._people)


def test_a_guardian_can_leave(server):
    key = join(server.client)
    server.client.delete("/api/guardian", headers=key)
    assert server.client.get("/api/guardians", headers=PHONE).json() == {"guardians": []}


@pytest.mark.parametrize("headers", [{}, {"X-Guardian-Key": "made-up"}])
def test_strangers_see_nothing(server, headers):
    client = server.client
    assert client.get("/api/guardian", headers=headers).status_code == 401
    assert client.post("/api/guardian/test", headers=headers).status_code == 401
    assert client.delete("/api/guardian", headers=headers).status_code == 401
    assert decide(client, headers, True).status_code == 401


def test_the_phone_needs_a_long_key(server):
    for headers in ({}, {"X-Phone-Key": "short"}):
        assert server.client.get("/api/guardians", headers=headers).status_code == 400


def test_the_phone_side_needs_an_access_code(server, monkeypatch):
    locked = replace(main.settings, mock=False, open_access=False, code_secret=SECRET)
    monkeypatch.setattr(main, "settings", locked)
    for method, path in (
        ("POST", "/api/guardians/invite"),
        ("GET", "/api/guardians"),
        ("DELETE", "/api/guardians/x"),
        ("GET", f"/api/calls/{CALL}"),
        ("POST", f"/api/calls/{CALL}/end"),
    ):
        answer = server.client.request(method, path, headers=PHONE, json={"name": "Amma"})
        assert answer.status_code == 401, path


# During a call


def test_a_calm_call_asks_nobody(server, say):
    key = join(server.client)
    assert say("Hello, did you eat?", LOW) is None
    assert look(server.client, key) is None
    assert server.push.sent == []


def test_yellow_asks_the_guardians_once(server, say):
    key = join(server.client)
    say("Hello, this is your bank.", LOW)
    assert say("Your account has a problem.", MEDIUM) == {"answer": "asked", "name": ""}
    say("Please stay on the line.", MEDIUM)
    [alert] = server.push.sent
    assert alert["title"] == "Is Amma's call safe?"
    call = look(server.client, key)
    assert call["summary"] and call["level"] == "medium" and not call["over"]
    # What was said before the alert is only in the summary.
    assert call["lines"] == ["Your account has a problem.", "Please stay on the line."]


def test_red_is_not_held_up_and_alerts_again(server, say):
    join(server.client)
    say("Your account has a problem.", MEDIUM)
    say("Send the money now.", HIGH)
    say("Send it.", HIGH)
    say("Hello?", MEDIUM)
    assert [alert["title"] for alert in server.push.sent] == [
        "Is Amma's call safe?",
        "Amma may be talking to a scammer",
    ]


def test_a_guardian_decides(server, say):
    key = join(server.client)
    say("Your account has a problem.", MEDIUM)
    answer = f"/api/calls/{CALL}"
    decide(server.client, key, False)
    told = server.client.get(answer, headers=PHONE).json()["guardians"]
    assert told == {"answer": "fine", "name": "Ravi"}
    decide(server.client, key, True)
    told = server.client.get(answer, headers=PHONE).json()["guardians"]
    assert told == {"answer": "scam", "name": "Ravi"}
    assert look(server.client, key)["choices"] == [{"name": "Ravi", "scam": True, "you": True}]


def test_guardians_see_the_name_of_the_scam(server, say):
    key = join(server.client)
    say("Your number has a problem.", MEDIUM)
    call = look(server.client, key)
    assert call["match"] is None and call["dodged"] is False
    say("It will be blocked.", {**MEDIUM, "match": OTHER_SCAM})
    assert look(server.client, key)["match"] == {**OTHER_SCAM, "sure": False}
    say("Pay now.", {**HIGH, "match": SCAM, "dodged": True})
    say("Hello?", {**MEDIUM, "match": OTHER_SCAM})  # a guess does not replace a sure answer
    say("Hello?", HIGH)
    call = look(server.client, key)
    assert call["match"] == {**SCAM, "sure": True} and call["dodged"] is True


def test_if_guardians_disagree_scam_wins(server, say):
    first, second = join(server.client, "Ravi"), join(server.client, "Priya")
    say("Your account has a problem.", MEDIUM)
    decide(server.client, first, True)
    decide(server.client, second, False)
    assert say("Hello?", MEDIUM) == {"answer": "scam", "name": "Ravi"}


def test_nobody_answers(server, say, monkeypatch):
    join(server.client)
    say("Your account has a problem.", MEDIUM)
    monkeypatch.setattr(rules, "ANSWER_SECONDS", 0)
    assert say("Hello?", MEDIUM) == {"answer": "nobody", "name": ""}


def remove(server, name):
    people = server.client.get("/api/guardians", headers=PHONE).json()["guardians"]
    [person] = [person["id"] for person in people if person["name"] == name]
    server.client.delete(f"/api/guardians/{person}", headers=PHONE)
    return person


def test_removing_a_guardian_also_counts_during_a_call(server, say):
    ravi, priya = join(server.client, "Ravi"), join(server.client, "Priya")
    stale = asyncio.run(server.service.store.by_key(fingerprint(ravi["X-Guardian-Key"])))
    say("Your account has a problem.", MEDIUM)
    decide(server.client, ravi, True)
    remove(server, "Ravi")
    assert say("Hello?", MEDIUM)["answer"] == "asked"  # Ravi's answer no longer counts
    with pytest.raises(Refused):  # nor does one that was already on its way
        server.service.decide(stale, CALL, True)
    server.push.sent.clear()
    say("Send the money now.", HIGH)
    assert len(server.push.sent) == 1  # only Priya
    assert look(server.client, priya)["choices"] == []


def test_a_guardian_removed_before_the_first_alert_is_not_asked(server, say):
    join(server.client)
    say("Hello.", LOW)
    remove(server, "Ravi")
    assert say("Your account has a problem.", MEDIUM) is None
    assert server.push.sent == []


def test_other_families_see_nothing(server, say):
    join(server.client)
    stranger = join(server.client, "Eve", OTHER_PHONE)
    say("Your account has a problem.", MEDIUM)
    assert look(server.client, stranger) is None
    assert decide(server.client, stranger, False).status_code == 409
    told = server.client.get(f"/api/calls/{CALL}", headers=OTHER_PHONE).json()
    assert told == {"guardians": None}
    server.client.post(f"/api/calls/{CALL}/end", headers=OTHER_PHONE)
    assert say("Hello?", MEDIUM)["answer"] == "asked"


def test_a_slow_call_does_not_hold_up_another_family(server, say, monkeypatch):
    async def translate(line, _):
        if "slow" in line:
            await asyncio.sleep(30)
        return f"translated {line}"

    monkeypatch.setattr(server.service._briefing, "translate", translate)
    monkeypatch.setattr(rules, "HELP_SECONDS", 0.5)
    slow, quick = join(server.client), join(server.client, phone=OTHER_PHONE)
    for number in range(8):
        say(f"slow {number}", MEDIUM)
    say("Hello.", MEDIUM, phone=OTHER_PHONE)
    with ThreadPoolExecutor() as both:
        first = both.submit(look, server.client, slow, "te-IN")
        time.sleep(0.1)
        assert look(server.client, quick, "te-IN")["lines"] == ["translated Hello."]
        assert not first.done()
        assert first.result()["lines"][0] == "slow 0"
    call = server.service._calls[fingerprint(PHONE["X-Phone-Key"])]
    tried = [text for _, text in call.failed if text.startswith("translate")]
    assert rules.MOST_HELPERS <= len(tried) < 8  # the lines that only waited can try again at once


def test_many_calls_share_a_limit(server, say, monkeypatch):
    now = most = 0

    async def translate(line, _):
        nonlocal now, most
        now += 1
        most = max(most, now)
        await asyncio.sleep(0.2)
        now -= 1
        return f"translated {line}"

    monkeypatch.setattr(server.service._briefing, "translate", translate)
    phones = [{"X-Phone-Key": str(number) * 64} for number in range(1, 6)]
    keys = [join(server.client, phone=phone) for phone in phones]
    for phone in phones:
        for number in range(rules.MOST_HELPERS):
            say(f"line {number}", MEDIUM, phone=phone)
    with ThreadPoolExecutor() as everyone:
        calls = list(everyone.map(lambda key: look(server.client, key, "te-IN"), keys))
    assert all(line.startswith("translated") for call in calls for line in call["lines"])
    assert most == rules.MOST_HELPERS_IN_ALL < len(phones) * rules.MOST_HELPERS


def test_the_words_are_wiped_when_the_call_ends(server, say):
    key = join(server.client)
    say("My secret is mango.", MEDIUM)
    assert "mango" in str(look(server.client, key))
    server.client.post(f"/api/calls/{CALL}/end", headers=PHONE)
    call = look(server.client, key)
    assert call["over"] and call["lines"] == [] and call["summary"] == ""
    assert "mango" not in repr(server.service._calls)
    assert decide(server.client, key, True).status_code == 409


def test_a_late_clip_does_not_reopen_a_call_that_ended(server, say):
    """The last clip may still be on its way when the phone says that the call is over."""
    key = join(server.client)
    say("Hello, this is your bank.", LOW)
    say("Your account has a problem.", MEDIUM)
    server.client.post(f"/api/calls/{CALL}/end", headers=PHONE)
    say("My secret is mango.", HIGH)
    assert look(server.client, key)["over"]
    assert "mango" not in repr(server.service._calls)
    assert len(server.push.sent) == 1


def test_a_silent_call_ends_by_itself(server, say, monkeypatch):
    monkeypatch.setattr(rules, "CALL_OVER_SECONDS", 0.05)
    monkeypatch.setattr(rules, "FORGET_SECONDS", 0.2)
    key = join(server.client)
    say("Your account has a problem.", MEDIUM)
    time.sleep(0.12)
    assert look(server.client, key)["over"]
    time.sleep(0.3)
    assert look(server.client, key) is None
    assert server.service._calls == {}


def test_without_guardians_nothing_is_kept(server, say):
    assert say("My secret is mango.", HIGH) is None
    assert "mango" not in repr(server.service._calls)


def test_a_phone_that_stopped_accepting_alerts(server, say):
    key = join(server.client)
    server.push.works = False
    assert server.client.post("/api/guardian/test", headers=key).json() == {"sent": False}
    assert server.client.get("/api/guardian", headers=key).json()["alerts"] is False


def test_old_news_about_a_guardian_changes_nothing():
    async def use():
        store = MemoryStore()
        old = Guardian("1", "family", "Amma", "Ravi", "en-IN", "key", "invite", push="old phone")
        await store.add(old)
        await store.set_alerts(old, "new phone", "te-IN")
        await store.stop_alerts(old)  # the old phone failed, but alerts now go to the new one
        assert await store.by_key("key") == replace(old, push="new phone", language="te-IN")
        await store.remove("family", "1")
        await store.set_alerts(old, "new phone", "te-IN")  # was already on its way
        assert await store.by_key("key") is None and await store.family("family") == []
        assert "new phone" not in repr(store._people)

    asyncio.run(use())


def test_a_broken_database_does_not_stop_the_warning(server, say, monkeypatch):
    async def broken(_):
        raise OSError("no database")

    monkeypatch.setattr(server.service.store, "family", broken)
    assert say("Send the money now.", HIGH) is None  # and the answer was still 200, with the risk


def test_a_slow_database_does_not_hold_up_the_warning(server, say, monkeypatch):
    async def slow(_):
        await asyncio.sleep(30)

    monkeypatch.setattr(server.service.store, "family", slow)
    monkeypatch.setattr(rules, "FIND_SECONDS", 0.05)
    started = time.monotonic()
    assert say("Send the money now.", HIGH) is None
    assert time.monotonic() - started < 2


def test_guardians_still_get_the_words_if_sarvam_fails(server, say, monkeypatch):
    async def broken(*_):
        raise OSError("no Sarvam")

    monkeypatch.setattr(server.service._briefing, "summarise", broken)
    monkeypatch.setattr(server.service._briefing, "translate", broken)
    key = join(server.client)
    say("Your account has a problem.", MEDIUM)
    call = look(server.client, key, "te-IN")
    assert call["lines"] == ["Your account has a problem."] and call["summary"] == ""


def test_failed_help_is_not_asked_for_again_at_once(server, say, monkeypatch):
    asked = []

    async def broken(text, _):
        asked.append(text)
        raise OSError("no Sarvam")

    monkeypatch.setattr(server.service._briefing, "translate", broken)
    key = join(server.client)
    say("One.", MEDIUM)
    for _ in range(3):
        assert look(server.client, key, "te-IN")["lines"] == ["One."]
    assert asked == ["One."]
    [call] = server.service._calls.values()
    call.failed = dict.fromkeys(call.failed, 0)  # as if RETRY_SECONDS had passed
    look(server.client, key, "te-IN")
    assert asked == ["One.", "One."]


def test_help_that_fails_after_the_call_leaves_no_words_behind(server, say, monkeypatch):
    async def broken(*_):
        server.service.end(fingerprint(PHONE["X-Phone-Key"]), CALL)
        raise OSError("no Sarvam")

    monkeypatch.setattr(server.service._briefing, "translate", broken)
    key = join(server.client)
    say("My mango tree.", MEDIUM)
    look(server.client, key, "te-IN")
    assert "mango" not in repr(server.service._calls)


def test_only_a_few_translations_run_at_the_same_time(server, say, monkeypatch):
    running, most = 0, 0

    async def translate(line, _):
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.01)
        running -= 1
        return line

    monkeypatch.setattr(server.service._briefing, "translate", translate)
    key = join(server.client)
    for number in range(12):
        say(f"Line {number}.", MEDIUM)
    assert len(look(server.client, key, "te-IN")["lines"]) == 12
    assert most == rules.MOST_HELPERS


def test_each_text_is_only_translated_once(server, say, monkeypatch):
    asked = []

    async def translate(line, language):
        asked.append((line, language))
        return f"{language}: {line}"

    monkeypatch.setattr(server.service._briefing, "translate", translate)
    key = join(server.client)
    say("One.", MEDIUM)
    for _ in range(3):
        assert look(server.client, key, "te-IN")["lines"] == ["te-IN: One."]
    say("Two.", MEDIUM)
    look(server.client, key, "te-IN")
    assert asked == [("One.", "te-IN"), ("Two.", "te-IN")]


# Switching it on and off


def test_a_public_server_needs_a_database(monkeypatch):
    public = replace(main.settings, mock=False, open_access=False, code_secret=SECRET)
    assert main.start_guardians(replace(public, database_url="")) is None
    kept = main.start_guardians(replace(public, api_key="k", database_url="postgresql://x"))
    assert isinstance(kept.store, PostgresStore)
    off = FastAPI()
    off.include_router(make_router(None, main.visitor))
    answer = TestClient(off).post("/api/guardians/invite", json={"name": "Amma"}, headers=PHONE)
    assert answer.status_code == 503


# Alerts


@pytest.mark.parametrize(
    ("address", "real"),
    [
        ("https://fcm.googleapis.com/fcm/send/abc", True),
        ("https://updates.push.services.mozilla.com/wpush/v2/abc", True),
        ("https://web.push.apple.com/abc", True),
        ("https://wns2-pn1p.notify.windows.com/w/?token=abc", True),
        ("http://fcm.googleapis.com/fcm/send/abc", False),
        ("https://fcm.googleapis.com:8443/abc", False),
        ("https://fcm.googleapis.com.evil.example/abc", False),
        ("https://evilfcm.googleapis.com/abc", False),
        ("https://fcm.googleapis.com@evil.example/abc", False),
        # Python's own parser reads these as Google, but the request would go to evil.example.
        ("https://evil.example\\@fcm.googleapis.com/abc", False),
        ("https://evil.example\\.fcm.googleapis.com/abc", False),
        ("https://me:secret@fcm.googleapis.com/abc", False),
        (" https://fcm.googleapis.com/abc", False),
        ("https://fcm.googleapis.com/abc\n", False),
        ("https://fcm.googleapis.com", False),
        ("https://127.0.0.1/abc", False),
        ("https://fcm.googleapis.com:x/", False),
        ("https://[bad", False),
    ],
)
def test_only_real_push_services_are_called(address, real):
    assert is_push_service(address) is real


def test_unknown_push_addresses_are_refused(server):
    key = join(server.client, alerts=False)
    body = {"language": "en-IN", "subscription": SUBSCRIPTION | {"endpoint": "https://10.0.0.1/"}}
    assert server.client.put("/api/guardian/alerts", json=body, headers=key).status_code == 400


def test_the_push_key_stays_the_same_after_a_restart():
    assert Push(SECRET).public_key == Push(SECRET).public_key != Push(SECRET + "2").public_key


@pytest.mark.parametrize(("status", "kept"), [(410, False), (404, False), (500, None)])
def test_push_failures(monkeypatch, status, kept):
    def fail(*_, **__):
        raise WebPushException("no", response=SimpleNamespace(status_code=status))

    monkeypatch.setattr(push, "webpush", fail)
    sending = Push(SECRET).send(json.dumps(SUBSCRIPTION), {"title": "Hi", "body": ""})
    if kept is None:
        with pytest.raises(WebPushException):
            asyncio.run(sending)
    else:
        assert asyncio.run(sending) is kept


def test_alerts_do_not_follow_redirects():
    """Otherwise a push service could be used to reach any other address."""
    visited = []

    class Redirect(BaseHTTPRequestHandler):
        def do_POST(self):
            visited.append(self.path)
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(307)
            self.send_header("Location", "/secret")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    point = ec.generate_private_key(ec.SECP256R1()).public_key()
    key = point.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    keys = {"p256dh": b64urlencode(key), "auth": b64urlencode(bytes(16))}
    with HTTPServer(("127.0.0.1", 0), Redirect) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        address = f"http://127.0.0.1:{server.server_port}/push"
        with pytest.raises(TooManyRedirects):
            asyncio.run(Push(SECRET).send(json.dumps({"endpoint": address, "keys": keys}), {}))
        server.shutdown()
    assert visited == ["/push"]


# Telling open pages at once


class OpenPage:
    """A guardian's page that counts how often it is told to look again."""

    def __init__(self, service, person):
        self.looks = 0
        self.task = asyncio.create_task(self._listen(service, person))

    async def _listen(self, service, person):
        async for _ in service.news(person):
            self.looks += 1

    async def told(self) -> int:
        """How often since the last time we asked."""
        for _ in range(5):
            await asyncio.sleep(0)
        looks, self.looks = self.looks, 0
        return looks


def with_guardians(story, *names):
    """Run a story with a service and its guardians, in one event loop."""

    async def run():
        service = Guardians(
            MemoryStore(), FakePush(), MockBriefingService(), SECRET, main.guardians._wording
        )
        people = [
            Guardian(name, "family", "Amma", name, "en-IN", f"key-{name}", f"invite-{name}")
            for name in names
        ]
        for person in people:
            await service.store.add(person)
        await story(service, *people)

    asyncio.run(run())


def test_an_open_page_is_told_about_every_change():
    async def story(service, ravi, priya):
        page = OpenPage(service, ravi)
        assert await page.told() == 1  # it may have missed something while it was connecting
        assert await page.told() == 0

        await service.hear("family", CALL, "Hello.", "Hello.", LOW)
        assert await page.told() == 0  # nobody was asked, so nobody learns about this call

        await service.hear("family", CALL, "One.", "Hello.\nOne.", MEDIUM)
        assert await page.told() == 1
        await service.hear("family", CALL, "Two.", "Hello.\nOne.\nTwo.", HIGH)
        service.decide(priya, CALL, True)
        assert await page.told() == 1  # two changes at once are one look
        service.end("family", CALL)
        assert await page.told() == 1
        await service.hear("family", CALL + "-2", "Hello.", "Hello.", LOW)
        assert await page.told() == 1  # the old call is gone from the page
        service.end("family", CALL + "-2")
        assert await page.told() == 0

    with_guardians(story, "ravi", "priya")


def test_a_page_only_hears_about_its_own_family():
    async def story(service, ravi):
        page = OpenPage(service, replace(ravi, family="another family"))
        await page.told()
        await service.hear("family", CALL, "One.", "One.", HIGH)
        assert await page.told() == 0

    with_guardians(story, "ravi")


def test_a_removed_guardian_is_disconnected_at_once():
    async def story(service, ravi, priya):
        gone, stays = OpenPage(service, ravi), OpenPage(service, priya)
        await gone.told(), await stays.told()
        await service.remove("family", ravi.id)
        assert (await gone.told(), await stays.told()) == (0, 1)
        assert gone.task.done() and not stays.task.done()

    with_guardians(story, "ravi", "priya")


def test_closed_pages_leave_nothing_behind():
    async def story(service, ravi, priya):
        pages = [OpenPage(service, ravi) for _ in range(rules.MOST_PAGES + 2)]
        other = OpenPage(service, priya)
        await other.told()
        assert [page.task.done() for page in pages] == [True, True] + [False] * rules.MOST_PAGES
        assert not other.task.done()
        for page in [*pages, other]:
            page.task.cancel()
        await asyncio.gather(*(page.task for page in [*pages, other]), return_exceptions=True)
        assert service._pages == {}

    with_guardians(story, "ravi", "priya")


def test_the_news_says_when_to_look_and_nothing_else(server, monkeypatch):
    monkeypatch.setattr(rules, "PAGE_SECONDS", 0.05)  # so that this connection ends by itself
    answer = server.client.get("/api/guardian/news", headers=join(server.client))
    assert answer.text == "event: look\n\n"
    assert answer.headers["content-type"].startswith("text/event-stream")
    assert answer.headers["cache-control"] == "no-cache"
    assert server.service._pages == {}
    assert server.client.get("/api/guardian/news").status_code == 401


# A guardian's phone number, and the warning in their own voice

RECORDING = as_wav(bytes(9 * 16_000 * 2), 16_000)


def record(client, key, language="hi-IN", clip=RECORDING):
    files = {"file": ("voice.wav", clip, "audio/wav")}
    data = {"language": language}
    return client.post("/api/guardian/voice", files=files, data=data, headers=key)


def spoken(client, language="hi-IN", phone=PHONE):
    return client.post("/api/warning", json={"language": language}, headers=phone).json()


def test_the_phone_learns_whom_to_call(server):
    key = join(server.client)

    def save(number):
        return server.client.put("/api/guardian/phone", json={"phone": number}, headers=key)

    def shown():
        [person] = server.client.get("/api/guardians", headers=PHONE).json()["guardians"]
        return person["phone"]

    assert shown() == ""
    assert save("+91 98765-43210").json() == {"phone": "+919876543210"}
    assert shown() == "+919876543210"
    assert server.client.get("/api/guardian", headers=key).json()["phone"] == "+919876543210"
    for wrong in ("hello", "12345", "98765 43210 ext 5", "tel:9876543210", "*#06#", "९८७६५४३२१०"):
        refused = save(wrong)
        assert (refused.status_code, refused.json()["detail"]) == (422, "numberWrong"), wrong
    assert shown() == "+919876543210"
    assert save("").json() == {"phone": ""} and shown() == ""


def test_the_warning_speaks_in_the_guardians_voice(server):
    client = server.client
    key = join(client)
    usual = spoken(client)
    assert "name" not in usual
    made = record(client, key).json()
    assert made["language"] == "hi-IN" and made["audio"]
    assert client.get("/api/guardian/voice", headers=key).json() == made
    own = {"text": MESSAGES["hi-IN"], "audio": made["audio"], "name": "Ravi"}
    assert spoken(client) == own
    [person] = client.get("/api/guardians", headers=PHONE).json()["guardians"]
    assert person["voice"] == "hi-IN" and made["audio"] not in str(person)
    # Another language, another family and a phone without a key get the usual voice.
    assert "name" not in spoken(client, "te-IN")
    assert spoken(client, phone=OTHER_PHONE) == usual == spoken(client, phone={})


def test_a_new_recording_replaces_the_old_one(server):
    client = server.client
    key = join(client)
    record(client, key, "hi-IN")
    record(client, key, "te-IN")
    assert "name" not in spoken(client, "hi-IN") and spoken(client, "te-IN")["name"] == "Ravi"


def test_a_deleted_voice_is_gone_at_once(server):
    client = server.client
    for goodbye in (
        lambda key: client.delete("/api/guardian", headers=key),
        lambda key: remove(server, "Ravi"),
        lambda key: client.delete("/api/guardian/voice", headers=key),
    ):
        key = join(client)
        record(client, key)
        assert spoken(client)["name"] == "Ravi"
        goodbye(key)
        assert "name" not in spoken(client)
        assert server.service.store._voices == {}


def test_only_a_guardian_can_record(server):
    assert record(server.client, {}).status_code == 401
    assert record(server.client, PHONE).status_code == 401
    assert server.service.store._voices == {}


def test_a_bad_recording_says_why(server, monkeypatch):
    client = server.client
    key = join(client)
    refused = record(client, key, clip=b"not a sound")
    assert (refused.status_code, refused.json()["detail"]) == (422, "voiceShort")

    async def refuses(_):
        return 0.1

    monkeypatch.setattr(server.service._voices, "agrees", refuses)
    refused = record(client, key)
    assert (refused.status_code, refused.json()["detail"]) == (422, "voiceDisagree")
    assert server.service.store._voices == {}


def test_a_family_cannot_record_all_day(server, monkeypatch):
    client = server.client
    ravi, priya = join(client, "Ravi"), join(client, "Priya")
    monkeypatch.setattr(rules, "VOICES_A_DAY", 2)
    assert record(client, ravi).status_code == record(client, priya).status_code == 200
    refused = record(client, ravi)
    assert (refused.status_code, refused.json()["detail"]) == (429, "voiceMany")
    other = join(client, phone=OTHER_PHONE)
    assert record(client, other).status_code == 200
    monkeypatch.setattr(rules, "today_in_india", lambda: "tomorrow")
    assert record(client, ravi).status_code == 200
    assert len(server.service._recorded) == 1  # yesterday is forgotten


def test_many_families_cannot_record_all_day(server, monkeypatch):
    client = server.client
    ravi, other = join(client, "Ravi"), join(client, phone=OTHER_PHONE)
    monkeypatch.setattr(rules, "VOICES_A_DAY_IN_ALL", 1)
    assert record(client, ravi).status_code == 200
    refused = record(client, other)
    assert (refused.status_code, refused.json()["detail"]) == (429, "voiceMany")


@pytest.mark.parametrize("seconds", [None, 60])
def test_a_broken_or_slow_database_still_gives_a_warning(server, monkeypatch, seconds):
    async def broken(*_):
        if seconds:
            await asyncio.sleep(seconds)
        raise OSError

    monkeypatch.setattr(rules, "VOICE_SECONDS", 0.05)
    monkeypatch.setattr(server.service.store, "family_voice", broken)
    assert spoken(server.client)["text"]


# The database. Runs only when TEST_DATABASE_URL is set.


@pytest.mark.skipif("TEST_DATABASE_URL" not in os.environ, reason="no test database")
def test_the_database_keeps_guardians():
    url = os.environ["TEST_DATABASE_URL"]
    mark = fingerprint(str(time.time_ns()))
    ravi = Guardian("1" + mark, mark, "అమ్మ", "Ravi", "te-IN", "k1" + mark, "i1" + mark)
    priya = replace(ravi, id="2" + mark, name="Priya", key="k2" + mark, invite="i2" + mark)

    async def use():
        store = PostgresStore(url)
        assert await store.add(ravi) and await store.add(priya)
        assert not await store.add(replace(ravi, id="3" + mark, key="k3" + mark))  # used invite
        await store.set_alerts(ravi, "{}", "hi-IN")
        again = PostgresStore(url)  # like after a restart
        saved = await again.by_key(ravi.key)
        assert saved == replace(ravi, push="{}", language="hi-IN")
        assert await again.by_key("nobody") is None
        assert await again.family(mark) == [saved, priya]
        await again.stop_alerts(ravi)  # old news: alerts now go somewhere else
        assert await again.by_key(ravi.key) == saved
        await again.stop_alerts(saved)
        assert (await again.by_key(ravi.key)).push == ""
        await again.set_phone(ravi, "+919876543210")
        assert (await again.by_key(ravi.key)).phone == "+919876543210"
        assert await again.voice(ravi) is None and await again.voices(mark) == []
        for language, sound in (("hi-IN", "old"), ("te-IN", "new")):
            await again.set_voice(ravi, language, sound)
        await again.set_voice(priya, "hi-IN", "hers")
        assert await again.voice(ravi) == Voice(ravi.id, "Ravi", "te-IN", "new")
        listed = [Voice(ravi.id, "Ravi", "te-IN"), Voice(priya.id, "Priya", "hi-IN")]
        assert await again.voices(mark) == listed
        assert (await again.family_voice(mark, "hi-IN")).sound == "hers"
        assert await again.family_voice(mark, "ta-IN") is None
        await again.set_voice(priya, "", "")
        assert await again.voices(mark) == listed[:1]
        await again.remove("another family", ravi.id)
        assert len(await again.family(mark)) == 2 and await again.voices(mark) == listed[:1]
        await again.remove(mark, ravi.id)
        await again.remove(mark, priya.id)
        assert await again.family(mark) == [] and await again.by_key(ravi.key) is None
        await again.set_alerts(ravi, "{}", "hi-IN")  # was already on its way
        await again.set_phone(ravi, "+919876543210")
        await again.set_voice(ravi, "hi-IN", "too late")
        [emptied] = await again._run(f"SELECT {COLUMNS} FROM guardians WHERE id = %s", ravi.id)
        assert (emptied.push, emptied.language, emptied.phone) == ("", "", "")
        assert await again.voice(ravi) is None
        assert not await again.add(replace(ravi, id="4" + mark))  # the link stays used

    asyncio.run(use())


def test_refused_shows_a_known_message():
    words = main.guardians._wording["en-IN"]
    for key in ("inviteWrong", "inviteOld", "inviteUsed", "inviteFull", "callOver", "voiceMany"):
        assert words[str(Refused(key))]
    assert all(words[key] for key in ("voiceShort", "voiceDisagree", "numberWrong"))
