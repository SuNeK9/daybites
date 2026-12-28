"""Provider-neutral model metering. Never forward content to the observer."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

from .contracts import Fault
from .execution import Budget


@dataclass(frozen=True)
class Usage:
    incoming: int | None = None
    outgoing: int | None = None
    cached: int | None = None

    @property
    def total(self):
        if all(type(v) is int and v >= 0 for v in (self.incoming, self.outgoing)):
            return self.incoming + self.outgoing
        return None


@dataclass(frozen=True)
class Span:
    stage: str
    attempt: int
    status: str
    elapsed_ms: int
    incoming: int | None
    outgoing: int | None
    cached: int | None
    missing: bool


class Gateway:
    def __init__(
        self,
        budget: Budget,
        stages: set[str],
        *,
        observer: Callable | None = None,
        slots: asyncio.Semaphore | None = None,
    ):
        self.budget = budget
        self.stages = frozenset(stages)
        self.observer = observer
        self.slots = slots or asyncio.Semaphore(4)
        self.spans = []
        self.dropped_events = 0

    async def call(self, stage, estimate, invoke, usage, *, attempt=1):
        if stage not in self.stages:
            raise Fault("unknown_stage", 422)
        started = time.monotonic()
        status = "failure"
        consumed = Usage()
        booked = False
        try:
            async with asyncio.timeout(self.budget.remaining()):
                async with self.slots:
                    self.budget.reserve(estimate)
                    booked = True
                    value = await invoke()
                    consumed = usage(value)
                    status = "ok"
                    return value
        except TimeoutError:
            status = "timeout"
            raise
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except Fault as e:
            status = "budget" if e.status == 429 else "rejected"
            raise
        finally:
            if booked:
                self.budget.reconcile(estimate, consumed.total)
            span = Span(
                stage,
                attempt,
                status,
                round((time.monotonic() - started) * 1000),
                consumed.incoming,
                consumed.outgoing,
                consumed.cached,
                consumed.total is None,
            )
            self.spans.append(span)
            if self.observer:
                try:
                    self.observer(asdict(span))
                except Exception:  # noqa: BLE001 - diagnostic failures cannot invalidate a receipt
                    self.dropped_events += 1
