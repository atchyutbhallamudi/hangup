"""Who guards whom, and what guardians chose to add: a phone number and a warning in their voice.

This is all that is saved: never what was said in a call, and never a recording. The only sound is
the finished warning from app/family_voice.py. It goes when the guardian deletes it or leaves.
"""

import asyncio
import threading
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace

from psycopg import Connection
from psycopg.rows import class_row
from psycopg_pool import ConnectionPool

TABLE = """
CREATE TABLE IF NOT EXISTS guardians (
    id text PRIMARY KEY,
    family text NOT NULL,
    ward text NOT NULL,
    name text NOT NULL,
    language text NOT NULL,
    key text NOT NULL UNIQUE,
    invite text NOT NULL UNIQUE,
    push text NOT NULL DEFAULT '',
    phone text NOT NULL DEFAULT '',
    created timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE guardians ADD COLUMN IF NOT EXISTS phone text NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS guardians_family ON guardians (family);
CREATE TABLE IF NOT EXISTS voices (
    guardian text PRIMARY KEY REFERENCES guardians (id) ON DELETE CASCADE,
    language text NOT NULL,
    sound text NOT NULL
);
"""
COLUMNS = "id, family, ward, name, language, key, invite, push, phone"
VOICES = "FROM voices JOIN guardians ON guardians.id = voices.guardian"


@dataclass(frozen=True)
class Guardian:
    id: str
    family: str  # fingerprint of the protected phone's secret key
    ward: str  # the protected person, as the family calls them
    name: str
    language: str
    key: str  # fingerprint of the guardian's secret key
    invite: str  # unique, so each invitation works only once
    push: str = ""  # where to send alerts, as JSON. Empty means alerts are off.
    phone: str = ""  # so that the protected person can call them with one tap


@dataclass(frozen=True)
class Voice:
    """The warning in a guardian's own voice."""

    guardian: str
    name: str
    language: str
    sound: str = ""  # base64 WAV. Empty in a list, because it is large.


class MemoryStore:
    """For your own computer and for tests. It forgets everything when the server stops."""

    def __init__(self):
        self._people: dict[str, Guardian] = {}
        self._voices: dict[str, Voice] = {}

    async def add(self, guardian: Guardian) -> bool:
        if any(person.invite == guardian.invite for person in self._people.values()):
            return False
        self._people[guardian.id] = guardian
        return True

    async def by_key(self, key: str) -> Guardian | None:
        return next((person for person in self._people.values() if person.key == key), None)

    async def family(self, family: str) -> list[Guardian]:
        return [person for person in self._people.values() if person.family == family]

    async def set_alerts(self, guardian: Guardian, push: str, language: str) -> None:
        if (now := self._people.get(guardian.id)) and now.key == guardian.key:
            self._people[guardian.id] = replace(now, push=push, language=language)

    async def stop_alerts(self, guardian: Guardian) -> None:
        """This address stopped working. Keep a newer one, if there is one by now."""
        if (now := self._people.get(guardian.id)) and now.push == guardian.push:
            self._people[guardian.id] = replace(now, push="")

    async def set_phone(self, guardian: Guardian, phone: str) -> None:
        if (now := self._people.get(guardian.id)) and now.key == guardian.key:
            self._people[guardian.id] = replace(now, phone=phone)

    async def set_voice(self, guardian: Guardian, language: str, sound: str) -> None:
        """An empty sound deletes it."""
        self._voices.pop(guardian.id, None)
        if sound and (now := self._people.get(guardian.id)) and now.key == guardian.key:
            self._voices[guardian.id] = Voice(guardian.id, now.name, language, sound)

    async def voice(self, guardian: Guardian) -> Voice | None:
        return self._voices.get(guardian.id)

    async def voices(self, family: str) -> list[Voice]:
        """Which guardians have one, and in which language. Without the sounds."""
        people = await self.family(family)
        return [replace(self._voices[p.id], sound="") for p in people if p.id in self._voices]

    async def family_voice(self, family: str, language: str) -> Voice | None:
        """The first guardian's voice in this language, with its sound."""
        for listed in await self.voices(family):
            if listed.language == language:
                return self._voices[listed.guardian]
        return None

    async def remove(self, family: str, guardian_id: str) -> None:
        """Forget the person, but not their invitation, or the same link would let them back in."""
        if (person := self._people.get(guardian_id)) and person.family == family:
            self._voices.pop(guardian_id, None)
            self._people[guardian_id] = Guardian(
                guardian_id, "", "", "", "", f"removed-{guardian_id}", person.invite
            )


class PostgresStore:
    """The same, in a Postgres database. The table is made the first time it is needed."""

    def __init__(self, url: str):
        self._ready = False
        self._first = threading.Lock()
        self._pool = ConnectionPool(
            url,
            min_size=0,
            max_size=4,
            timeout=10,
            open=False,
            check=ConnectionPool.check_connection,  # a free database closes idle connections
            kwargs={
                "autocommit": True,
                "connect_timeout": 10,
                "prepare_threshold": None,  # works with a connection pooler too
            },
        )

    def _connection(self) -> AbstractContextManager[Connection]:
        with self._first:
            if not self._ready:
                self._pool.open()
                with self._pool.connection() as connection:
                    connection.execute(TABLE)
                self._ready = True
        return self._pool.connection()

    async def _run[T](self, sql: str, *values: str, kind: type[T] = Guardian) -> list[T]:
        def work() -> list[T]:
            with (
                self._connection() as connection,
                connection.cursor(row_factory=class_row(kind)) as cursor,
            ):
                cursor.execute(sql, values)
                return cursor.fetchall() if cursor.description else []

        return await asyncio.to_thread(work)

    async def add(self, guardian: Guardian) -> bool:
        added = await self._run(
            f"INSERT INTO guardians ({COLUMNS}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
            f"ON CONFLICT (invite) DO NOTHING RETURNING {COLUMNS}",
            *(getattr(guardian, column) for column in COLUMNS.split(", ")),
        )
        return bool(added)

    async def by_key(self, key: str) -> Guardian | None:
        found = await self._run(f"SELECT {COLUMNS} FROM guardians WHERE key = %s", key)
        return found[0] if found else None

    async def family(self, family: str) -> list[Guardian]:
        return await self._run(
            f"SELECT {COLUMNS} FROM guardians WHERE family = %s ORDER BY created", family
        )

    async def set_alerts(self, guardian: Guardian, push: str, language: str) -> None:
        await self._run(
            "UPDATE guardians SET push = %s, language = %s WHERE id = %s AND key = %s",
            push,
            language,
            guardian.id,
            guardian.key,  # it changes when a guardian is removed
        )

    async def stop_alerts(self, guardian: Guardian) -> None:
        await self._run(
            "UPDATE guardians SET push = '' WHERE id = %s AND push = %s",
            guardian.id,
            guardian.push,
        )

    async def set_phone(self, guardian: Guardian, phone: str) -> None:
        await self._run(
            "UPDATE guardians SET phone = %s WHERE id = %s AND key = %s",
            phone,
            guardian.id,
            guardian.key,
        )

    async def set_voice(self, guardian: Guardian, language: str, sound: str) -> None:
        if not sound:
            await self._run("DELETE FROM voices WHERE guardian = %s", guardian.id)
            return
        # The row is locked until this is done, so a removal at the same time cannot miss the sound.
        await self._run(
            "INSERT INTO voices (guardian, language, sound) "
            "SELECT id, %s, %s FROM guardians WHERE id = %s AND key = %s FOR UPDATE "
            "ON CONFLICT (guardian) DO UPDATE "
            "SET language = excluded.language, sound = excluded.sound",
            language,
            sound,
            guardian.id,
            guardian.key,
        )

    async def voice(self, guardian: Guardian) -> Voice | None:
        sql = f"SELECT guardian, name, voices.language, sound {VOICES} WHERE guardian = %s"
        found = await self._run(sql, guardian.id, kind=Voice)
        return found[0] if found else None

    async def voices(self, family: str) -> list[Voice]:
        sql = f"SELECT guardian, name, voices.language {VOICES} WHERE family = %s ORDER BY created"
        return await self._run(sql, family, kind=Voice)

    async def family_voice(self, family: str, language: str) -> Voice | None:
        found = await self._run(
            f"SELECT guardian, name, voices.language, sound {VOICES} "
            "WHERE family = %s AND voices.language = %s ORDER BY created LIMIT 1",
            family,
            language,
            kind=Voice,
        )
        return found[0] if found else None

    async def remove(self, family: str, guardian_id: str) -> None:
        def work() -> None:
            # Both or neither, so that a lost connection cannot leave the voice behind.
            with self._connection() as connection, connection.transaction():
                # First the person, so that no new voice can arrive after the old one is deleted.
                removed = connection.execute(
                    "UPDATE guardians SET family = '', ward = '', name = '', language = '', "
                    "push = '', phone = '', key = 'removed-' || id WHERE family = %s AND id = %s",
                    (family, guardian_id),
                )
                if removed.rowcount:
                    connection.execute("DELETE FROM voices WHERE guardian = %s", (guardian_id,))

        await asyncio.to_thread(work)
