"""Who guards whom. This is all that is saved: never what was said, and never any sound."""

import asyncio
import threading
from dataclasses import dataclass, replace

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
    created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS guardians_family ON guardians (family);
"""
COLUMNS = "id, family, ward, name, language, key, invite, push"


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


class MemoryStore:
    """For your own computer and for tests. It forgets everything when the server stops."""

    def __init__(self):
        self._people: dict[str, Guardian] = {}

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

    async def remove(self, family: str, guardian_id: str) -> None:
        """Forget the person, but not their invitation, or the same link would let them back in."""
        if (person := self._people.get(guardian_id)) and person.family == family:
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
                "row_factory": class_row(Guardian),
            },
        )

    async def _run(self, sql: str, *values: str) -> list[Guardian]:
        def work() -> list[Guardian]:
            with self._first:
                if not self._ready:
                    self._pool.open()
                    with self._pool.connection() as connection:
                        connection.execute(TABLE)
                    self._ready = True
            with self._pool.connection() as connection:
                result = connection.execute(sql, values)
                return result.fetchall() if result.description else []

        return await asyncio.to_thread(work)

    async def add(self, guardian: Guardian) -> bool:
        added = await self._run(
            f"INSERT INTO guardians ({COLUMNS}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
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

    async def remove(self, family: str, guardian_id: str) -> None:
        await self._run(
            "UPDATE guardians SET family = '', ward = '', name = '', language = '', push = '', "
            "key = 'removed-' || id WHERE family = %s AND id = %s",
            family,
            guardian_id,
        )
