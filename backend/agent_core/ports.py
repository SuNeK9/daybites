"""Storage boundary. Only the trusted application service has a command handler."""

from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from typing import Protocol

from .contracts import Decision, Payload, Prepared, Principal, Task

Clock = Callable[[], float]
IdSource = Callable[[], str]


class Unit(Protocol):
    def read(self, table: str, owner: str, key: str) -> Payload | None: ...
    def put(
        self,
        table: str,
        owner: str,
        key: str,
        value: Payload,
        *,
        task: str = "",
        expires: float | None = None,
        new: bool = False,
    ) -> None: ...
    def rows(
        self, table: str, owner: str, task: str | None = None
    ) -> Iterable[Payload]: ...
    def purge(self, now: float) -> None: ...


class Store(Protocol):
    def transaction(self) -> AbstractContextManager[Unit]: ...


class Handler(Protocol):
    def __call__(
        self, tx: Unit, actor: Principal, task: Task, op: Prepared, request_id: str
    ) -> Decision: ...
