"""Requests for an access code. Whoever runs HangUp says yes or no on the admin page.

A visitor's browser keeps a secret ticket and looks here for the answer, so nobody has to give an
email address or a phone number. The database never holds the code: the server can make it again.
"""

import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app.access import MAX_NAME_LENGTH, make_code, short_name
from app.guardian_api import Subscription
from app.guardians import Guardians, fingerprint
from app.push import is_push_service
from app.store import CodeRequest

MOST_WAITING = 50  # so that nobody can fill the database or the admin page
ALERT_GAP_SECONDS = 60  # one alert is enough when many people ask at once
ALERT_LIVES_SECONDS = 24 * 60 * 60  # the admin's phone may be off for a while

logger = logging.getLogger("uvicorn.error")


class RequestIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    about: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


class AdminIn(BaseModel):
    password: str = Field(max_length=200)


class AnswerIn(AdminIn):
    number: int
    minutes: int = Field(ge=0, le=1440)  # 0 means no


class AlertsIn(AdminIn):
    subscription: Subscription


def code_name(request: CodeRequest) -> str:
    """The name in the code. The number keeps two people with the same name apart."""
    number = str(request.number)
    return (short_name(request.name) or "GUEST")[: MAX_NAME_LENGTH - len(number)] + number


def make_router(
    guardians: Guardians | None,
    code_secret: Callable[[], str],
    check_admin: Callable[[str], Awaitable[None]],
) -> APIRouter:
    router = APIRouter()
    last_alert = -float(ALERT_GAP_SECONDS)

    def on() -> Guardians:
        """Requests are in the same database as the guardians, and use the same alerts."""
        if guardians is None or not code_secret():
            raise HTTPException(503, "This server cannot take requests for access codes.")
        return guardians

    async def tell_admin(on: Guardians, name: str) -> None:
        nonlocal last_alert
        if time.monotonic() - last_alert < ALERT_GAP_SECONDS:
            return
        last_alert = time.monotonic()
        message = {"title": "Someone asks for an access code", "body": name}
        for address in await on.store.admin_alerts():
            try:
                if not await on.push.send(address, message, ALERT_LIVES_SECONDS):
                    await on.store.remove_admin_alert(address)
            except Exception as error:  # the request itself is saved, so it only shows up later
                logger.error("Admin alert: %s", type(error).__name__)

    async def everything(on: Guardians) -> dict:
        requests = [
            {
                "number": request.number,
                "name": request.name,
                "about": request.about,
                "minutes": request.minutes,
                "asked": request.created.isoformat(timespec="seconds"),
                "code_name": code_name(request),
            }
            for request in await on.store.code_requests()
        ]
        return {"requests": requests, "push_key": on.push.public_key}

    # The visitor

    @router.post("/api/code-request")
    async def ask(body: RequestIn, later: BackgroundTasks) -> dict:
        service = on()
        ticket = secrets.token_urlsafe(32)
        saved = await service.store.add_code_request(
            fingerprint(ticket), body.name, body.about, MOST_WAITING
        )
        if not saved:
            raise HTTPException(429, "Too many people are waiting. Please try again later.")
        later.add_task(tell_admin, service, body.name)
        return {"ticket": ticket}

    @router.get("/api/code-request")
    async def answer(x_ticket: Annotated[str, Header(max_length=100)] = "") -> dict:
        request = await on().store.code_request(fingerprint(x_ticket))
        if request is None:
            raise HTTPException(404, "This request does not exist any more.")
        state: Literal["waiting", "refused", "ready"]
        if request.minutes:
            code = make_code(code_secret(), code_name(request), request.minutes)
            return {"state": "ready", "code": code, "minutes": request.minutes}
        state = "waiting" if request.minutes is None else "refused"
        return {"state": state}

    # The admin page

    @router.post("/api/admin/requests")
    async def requests(body: AdminIn) -> dict:
        await check_admin(body.password)
        return await everything(on())

    @router.post("/api/admin/answer")
    async def decide(body: AnswerIn) -> dict:
        await check_admin(body.password)
        await on().store.answer_code_request(body.number, body.minutes)
        return await everything(on())

    @router.post("/api/admin/alerts")
    async def alerts(body: AlertsIn) -> dict:
        await check_admin(body.password)
        if not is_push_service(body.subscription.endpoint):
            raise HTTPException(400, "This browser's alerts are not supported.")
        await on().store.add_admin_alert(body.subscription.model_dump_json())
        return {}

    return router
