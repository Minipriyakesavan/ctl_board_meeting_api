"""The board roster, read from the `users` table (was a hard-coded dict in routers/demo.py).

PERSONAS keeps the old dict shape ({id: {"id", "name", "role", "votes", "active"}}) so the many
callers that look names up are unchanged. It includes disabled users, so old records keep a name;
DIRECTORS is the *active* voting members, evaluated on every use.
"""

from __future__ import annotations

import time
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, overload

from app.database import get_sessionmaker
from app.repositories.user_repository import UserRepository

# ponytail: per-process 5s cache; with several uvicorn workers a change shows up within 5s.
_TTL = 5.0


class _Roster(Mapping[str, dict[str, Any]]):
    def __init__(self) -> None:
        self._data: dict[str, dict[str, Any]] = {}
        self._loaded_at = float("-inf")

    def _people(self) -> dict[str, dict[str, Any]]:
        if time.monotonic() - self._loaded_at > _TTL:
            db = get_sessionmaker()()
            try:
                self._data = {
                    u.id: {"id": u.id, "name": u.name, "role": u.role, "votes": u.votes, "active": u.active}
                    for u in UserRepository(db).list_all()
                }
            finally:
                db.close()
            self._loaded_at = time.monotonic()
        return self._data

    def invalidate(self) -> None:
        self._loaded_at = float("-inf")

    def __getitem__(self, key: str) -> dict[str, Any]:
        return self._people()[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._people())

    def __len__(self) -> int:
        return len(self._people())


class _Directors(Sequence[str]):
    def _ids(self) -> list[str]:
        return [p for p, v in PERSONAS.items() if v["votes"] and v["active"]]

    @overload
    def __getitem__(self, i: int) -> str: ...
    @overload
    def __getitem__(self, i: slice) -> Sequence[str]: ...
    def __getitem__(self, i: int | slice) -> str | Sequence[str]:
        return self._ids()[i]

    def __len__(self) -> int:
        return len(self._ids())

    def __contains__(self, value: object) -> bool:
        return value in self._ids()


PERSONAS = _Roster()
DIRECTORS = _Directors()


def name_of(person_id: str) -> str:
    return str(PERSONAS.get(person_id, {}).get("name", person_id))
