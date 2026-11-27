from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Awaitable, Callable

from src import config


@dataclass
class Message:
    id: str
    topic: str
    key: str | None
    payload: dict
    attempts: int


Handler = Callable[[Message], Awaitable[None]]


class Bus(ABC):
    """Durable at-least-once pub/sub.

    Contract: every publish, in BOTH backends, also records a row in the events table
    via src.store.db.add_event(conn, kind, ref_id, body); the UI streams that table.
    """

    @abstractmethod
    async def publish(self, topic: str, payload: dict, key: str | None = None) -> str: ...

    @abstractmethod
    def subscribe(self, topic_pattern: str, handler: Handler, group: str) -> None:
        """`*` wildcard on the last segment, e.g. 'work.*'."""

    @abstractmethod
    async def ack(self, msg_id: str) -> None: ...

    @abstractmethod
    async def nack(self, msg_id: str, error: str, retryable: bool = True) -> None: ...

    @abstractmethod
    async def replay_dead(self, msg_id: str) -> None: ...

    @abstractmethod
    async def start(self) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...


def make_bus() -> Bus:
    if config.BUS_BACKEND == "redis":
        from src.bus.redis_bus import RedisBus
        return RedisBus()
    from src.bus.sqlite_bus import SqliteBus
    return SqliteBus()
