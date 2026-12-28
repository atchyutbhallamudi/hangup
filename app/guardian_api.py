"""Web addresses for the protected person's phone and for the guardian page."""

import re
from collections.abc import AsyncIterator, Callable
from typing import Annotated, Literal

import segno
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field, StringConstraints

from app.briefing import LANGUAGES
from app.family_voice import MAX_CLIP_BYTES, Unusable
from app.guardians import INVITE_SECONDS, Guardians, Refused, fingerprint
from app.push import is_push_service
from app.store import Guardian

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
CallId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{16,64}$")]
Language = Literal[*LANGUAGES]


class InviteIn(BaseModel):
    name: Name  # the protected person, as the family calls them


class JoinIn(BaseModel):
    invite: str = Field(max_length=400)
    name: Name
    language: Language


class Keys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class Subscription(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: Keys


class AlertsIn(BaseModel):
    language: Language
    subscription: Subscription | None = None  # None switches alerts off


class PhoneIn(BaseModel):
    phone: str = Field(max_length=30)  # empty deletes it


class DecisionIn(BaseModel):
    call: CallId
    scam: bool


def read_phone(typed: str) -> str | None:
    """Only the digits, and a plus in front if there was one. None if it is not a phone number."""
    phone = re.sub(r"[\s().-]", "", typed)
    return phone if re.fullmatch(r"(\+?[0-9]{8,15})?", phone, re.ASCII) else None


def family_of(x_phone_key: Annotated[str, Header(max_length=100)] = "") -> str:
    """The protected phone makes up a long secret key. Whoever holds it manages its guardians."""
    if not x_phone_key:
        return ""
    if len(x_phone_key) < 32:
        raise HTTPException(400, "The phone key is too short.")
    return fingerprint(x_phone_key)


Family = Annotated[str, Depends(family_of)]


def make_router(guardians: Guardians | None, visitor: Callable) -> APIRouter:
    router = APIRouter()

    def on() -> Guardians:
        if guardians is None:
            raise HTTPException(503, "Guardians are off, because this server has no DATABASE_URL.")
        return guardians

    def phone(family: Family, _: Annotated[object, Depends(visitor)]) -> str:
        """The protected phone. It needs its own key, and an access code if the server asks."""
        if not family:
            raise HTTPException(400, "The phone key is missing.")
        return family

    async def guardian(
        on: Annotated[Guardians, Depends(on)],
        x_guardian_key: Annotated[str, Header(max_length=100)] = "",
    ) -> Guardian:
        person = await on.store.by_key(fingerprint(x_guardian_key)) if x_guardian_key else None
        if person is None:
            raise HTTPException(401, "You are not a guardian on this phone.")
        return person

    On = Annotated[Guardians, Depends(on)]
    Phone = Annotated[str, Depends(phone)]
    Person = Annotated[Guardian, Depends(guardian)]

    # The protected person's phone

    @router.post("/api/guardians/invite")
    async def invite(on: On, family: Phone, body: InviteIn, request: Request) -> dict:
        """A link that works once, with its QR code as rows of 1 (dark) and 0."""
        # The part after # stays in the browser, so invitations never appear in a server's log.
        link = f"{request.base_url}guardian/#join={on.invite(family, body.name)}"
        rows = ["".join(map(str, row)) for row in segno.make(link, error="l", micro=False).matrix]
        return {"link": link, "qr": rows, "minutes": INVITE_SECONDS // 60}

    @router.get("/api/guardians")
    async def linked(on: On, family: Phone) -> dict:
        people = await on.store.family(family)
        voices = {voice.guardian: voice.language for voice in await on.store.voices(family)}
        return {
            "guardians": [
                {
                    "id": person.id,
                    "name": person.name,
                    "alerts": bool(person.push),
                    "phone": person.phone,
                    "voice": voices.get(person.id, ""),
                }
                for person in people
            ]
        }

    @router.delete("/api/guardians/{guardian_id}")
    async def unlink(on: On, family: Phone, guardian_id: str) -> dict:
        await on.remove(family, guardian_id)
        return {}

    @router.get("/api/calls/{call_id}")
    async def call_answer(on: On, family: Phone, call_id: str) -> dict:
        """What the guardians said. Phones ask often while a call is yellow, so it is quick."""
        return {"guardians": on.answer(family, call_id)}

    @router.post("/api/calls/{call_id}/end")
    async def call_end(on: On, family: Phone, call_id: str) -> dict:
        on.end(family, call_id)
        return {}

    # The guardian page

    @router.post("/api/guardian/join")
    async def join(on: On, body: JoinIn) -> dict:
        try:
            key, ward = await on.join(body.invite, body.name, body.language)
        except Refused as reason:
            raise HTTPException(409, str(reason)) from reason
        return {"key": key, "ward": ward}

    @router.get("/api/guardian")
    async def look(on: On, person: Person, language: Language = "en-IN") -> dict:
        return {
            "ward": person.ward,
            "alerts": bool(person.push),
            "push_key": on.push.public_key,
            "phone": person.phone,
            "call": await on.read(person, language),
        }

    @router.get("/api/guardian/news", response_class=EventSourceResponse)
    async def news(on: On, person: Person) -> AsyncIterator[ServerSentEvent]:
        """Stays open, and says "look" when the page should ask for the call again.

        It never says what changed. So there is one place that decides what a guardian may see.
        """
        async for _ in on.news(person):
            yield ServerSentEvent(event="look")

    @router.put("/api/guardian/alerts")
    async def alerts(on: On, person: Person, body: AlertsIn) -> dict:
        push = ""
        if body.subscription:
            if not is_push_service(body.subscription.endpoint):
                raise HTTPException(400, "This browser's alert service is not known.")
            push = body.subscription.model_dump_json()
        await on.store.set_alerts(person, push, body.language)
        return {"alerts": bool(push)}

    @router.put("/api/guardian/phone")
    async def phone_number(on: On, person: Person, body: PhoneIn) -> dict:
        """The number that the protected phone calls after a scam call."""
        number = read_phone(body.phone)
        if number is None:
            raise HTTPException(422, "numberWrong")
        await on.store.set_phone(person, number)
        return {"phone": number}

    @router.get("/api/guardian/voice")
    async def own_voice(on: On, person: Person) -> dict:
        voice = await on.store.voice(person)
        return {"language": voice.language, "audio": voice.sound} if voice else {"language": ""}

    @router.post("/api/guardian/voice")
    async def record(
        on: On,
        person: Person,
        file: Annotated[UploadFile, File()],
        language: Annotated[Language, Form()],
    ) -> dict:
        """Turn a recording of the guardian (WAV) into the warning. The recording is not kept."""
        clip = await file.read(MAX_CLIP_BYTES + 1)
        try:
            return {"language": language, "audio": await on.record(person, clip, language)}
        except Unusable as reason:
            raise HTTPException(422, str(reason)) from reason
        except Refused as reason:
            raise HTTPException(429, str(reason)) from reason

    @router.delete("/api/guardian/voice")
    async def forget_voice(on: On, person: Person) -> dict:
        await on.store.set_voice(person, "", "")
        return {}

    @router.post("/api/guardian/test")
    async def test_alert(on: On, person: Person) -> dict:
        return {"sent": await on.send_test(person)}

    @router.post("/api/guardian/decide")
    async def decide(on: On, person: Person, body: DecisionIn) -> dict:
        try:
            on.decide(person, body.call, body.scam)
        except Refused as reason:
            raise HTTPException(409, str(reason)) from reason
        return {}

    @router.delete("/api/guardian")
    async def leave(on: On, person: Person) -> dict:
        await on.remove(person.family, person.id)
        return {}

    return router
