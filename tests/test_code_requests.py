"""Visitors ask for an access code, and the admin says yes or no."""

import asyncio
import os
import time
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import code_requests
from app.access import MAX_NAME_LENGTH, Visitor, read_code
from app.code_requests import code_name, make_router
from app.guardians import fingerprint
from app.store import KEEP_REQUESTS, CodeRequest, MemoryStore, PostgresStore

SECRET = "a-test-secret-that-is-long-enough-0001"
ADMIN = {"password": "right"}
PHONE = {"endpoint": "https://fcm.googleapis.com/x", "keys": {"p256dh": "a", "auth": "b"}}


class FakePush:
    public_key = "public"

    def __init__(self):
        self.sent, self.works = [], True

    async def send(self, subscription, message, seconds):
        if self.works is None:
            raise OSError("no internet")
        self.sent.append(message)
        return self.works


async def check_admin(password):
    if password != ADMIN["password"]:
        raise HTTPException(401)


@pytest.fixture
def server():
    service = SimpleNamespace(store=MemoryStore(), push=FakePush())
    app = FastAPI()
    app.include_router(make_router(service, lambda: SECRET, check_admin))
    return SimpleNamespace(client=TestClient(app), store=service.store, push=service.push)


def ask(server, name="Rahul", about="I am a judge"):
    answer = server.client.post("/api/code-request", json={"name": name, "about": about})
    assert answer.status_code == 200
    return {"X-Ticket": answer.json()["ticket"]}


def look(server, ticket):
    return server.client.get("/api/code-request", headers=ticket).json()


def decide(server, number, minutes):
    body = ADMIN | {"number": number, "minutes": minutes}
    answer = server.client.post("/api/admin/answer", json=body)
    assert answer.status_code == 200
    return answer.json()["requests"]


def test_a_visitor_gets_a_code_that_works(server):
    ticket = ask(server)
    assert look(server, ticket) == {"state": "waiting"}
    [waiting] = server.client.post("/api/admin/requests", json=ADMIN).json()["requests"]
    assert (waiting["name"], waiting["about"]) == ("Rahul", "I am a judge")
    assert waiting["minutes"] is None and waiting["code_name"] == "RAHUL101"
    decide(server, waiting["number"], 30)
    ready = look(server, ticket)
    assert (ready["state"], ready["minutes"]) == ("ready", 30)
    assert read_code(SECRET, ready["code"]) == Visitor("RAHUL101", 30)


def test_the_first_answer_stays(server):
    yes, no = ask(server), ask(server, "Priya")
    decide(server, 101, 30)
    decide(server, 102, 0)
    assert [r["minutes"] for r in decide(server, 101, 0)] == [0, 30]
    assert look(server, yes)["state"] == "ready"
    assert look(server, no) == {"state": "refused"}


def test_nobody_sees_the_code_of_someone_else(server):
    ask(server)
    decide(server, 101, 30)
    for headers in ({}, {"X-Ticket": ""}, {"X-Ticket": "101"}):
        assert server.client.get("/api/code-request", headers=headers).status_code == 404
    [saved] = asyncio.run(server.store.code_requests())
    assert server.client.get("/api/code-request", headers={"X-Ticket": saved.ticket}).is_error


def test_only_the_admin_can_answer(server):
    ticket = ask(server)
    wrong = {"password": "wrong"}
    for path, body in (
        ("requests", {}),
        ("answer", {"number": 101, "minutes": 30}),
        ("alerts", {"subscription": PHONE}),
    ):
        assert server.client.post(f"/api/admin/{path}", json=body | wrong).status_code == 401
    assert look(server, ticket) == {"state": "waiting"}
    assert asyncio.run(server.store.admin_alerts()) == []


@pytest.mark.parametrize("name", ["Rahul", "राहुल", "A very long name indeed", "!!"])
def test_every_name_makes_its_own_code(name):
    request = CodeRequest(12345, "", name, "", 30, None)
    made = code_name(request)
    assert made.endswith("12345") and made[0].isalpha() and len(made) <= MAX_NAME_LENGTH
    assert made != code_name(replace(request, number=12346))


def test_bad_requests_are_refused(server):
    for body in ({"name": " "}, {"name": "x" * 41}, {"name": "Rahul", "about": "x" * 301}):
        assert server.client.post("/api/code-request", json=body).status_code == 422


def test_only_so_many_can_wait(server, monkeypatch):
    monkeypatch.setattr(code_requests, "MOST_WAITING", 2)
    ask(server), ask(server)
    body = {"name": "Third"}
    assert server.client.post("/api/code-request", json=body).status_code == 429
    decide(server, 101, 0)
    ask(server)


def test_the_admin_hears_about_it_once_a_minute(server, monkeypatch):
    body = ADMIN | {"subscription": PHONE}
    assert server.client.post("/api/admin/alerts", json=body).status_code == 200
    ask(server), ask(server)
    assert server.push.sent == [{"title": "Someone asks for an access code", "body": "Rahul"}]
    monkeypatch.setattr(code_requests, "ALERT_GAP_SECONDS", 0)
    server.push.works = None
    ask(server)  # the request is saved, even if the alert fails
    assert len(asyncio.run(server.store.admin_alerts())) == 1
    server.push.works = False  # this browser no longer wants alerts
    ask(server)
    assert asyncio.run(server.store.admin_alerts()) == []


def test_alerts_only_go_to_real_push_services(server):
    body = ADMIN | {"subscription": PHONE | {"endpoint": "https://example.com/x"}}
    assert server.client.post("/api/admin/alerts", json=body).status_code == 400


@pytest.mark.parametrize("guardians, secret", [(None, SECRET), (SimpleNamespace(), "")])
def test_a_server_without_a_database_or_a_secret_says_so(guardians, secret):
    app = FastAPI()
    app.include_router(make_router(guardians, lambda: secret, check_admin))
    client = TestClient(app)
    assert client.post("/api/code-request", json={"name": "Rahul"}).status_code == 503
    assert client.post("/api/admin/requests", json=ADMIN).status_code == 503


def test_old_requests_are_forgotten():
    async def use():
        store = MemoryStore()
        await store.add_code_request("old", "Rahul", "", 9)
        await store.add_code_request("new", "Priya", "", 9)
        store._requests[0] = replace(
            store._requests[0], created=store._requests[0].created - KEEP_REQUESTS
        )
        assert [request.name for request in await store.code_requests()] == ["Priya"]

    asyncio.run(use())


@pytest.mark.skipif("TEST_DATABASE_URL" not in os.environ, reason="no test database")
def test_the_database_keeps_requests():
    mark = fingerprint(str(time.time_ns()))

    async def use():
        store = PostgresStore(os.environ["TEST_DATABASE_URL"])
        most = len(await store.code_requests()) + 2
        assert await store.add_code_request("1" + mark, "राहुल", "I'm a judge", most)
        assert await store.add_code_request("2" + mark, "Priya", "", most)
        assert not await store.add_code_request("3" + mark, "Third", "", 1)
        first = await store.code_request("1" + mark)
        assert (first.name, first.about, first.minutes) == ("राहुल", "I'm a judge", None)
        assert first.number > 100 and await store.code_request("nobody") is None
        for minutes in (30, 0):
            await store.answer_code_request(first.number, minutes)
        newest = await store.code_requests()
        assert [request.name for request in newest[:2]] == ["Priya", "राहुल"]
        assert (newest[0].minutes, newest[1].minutes) == (None, 30)
        await store._run(
            "UPDATE code_requests SET created = created - %s WHERE ticket = %s",
            KEEP_REQUESTS + timedelta(minutes=1),
            "1" + mark,
        )
        assert first.number not in [request.number for request in await store.code_requests()]
        assert await store.code_request("1" + mark) is None
        for _ in range(2):
            await store.add_admin_alert(mark)
        assert (await store.admin_alerts()).count(mark) == 1
        await store.remove_admin_alert(mark)
        assert mark not in await store.admin_alerts()
        await store.answer_code_request((await store.code_request("2" + mark)).number, 0)

    asyncio.run(use())
