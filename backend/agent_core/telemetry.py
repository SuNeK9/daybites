"""Bounded per-run trace. No free-text attributes, payloads or exception messages."""

import asyncio
import time
from contextlib import contextmanager
from contextvars import ContextVar


class Trace:
    """Use a task-local parent stack, including when children run in parallel."""

    def __init__(self, labels, *, capacity=192, clock=time.monotonic):
        self.labels = frozenset(labels)
        self.parent = ContextVar("span_parent", default=0)
        self.clock = clock
        self.origin = clock()
        self.capacity = capacity
        self.events = []
        self.dropped = 0

    @contextmanager
    def span(self, label):
        if len(self.events) >= self.capacity:
            self.dropped += 1
            yield
            return
        start = self.clock()
        event = {
            "id": len(self.events) + 1,
            "parent": self.parent.get(),
            "name": label if label in self.labels else "other",
            "atMs": max(0, round((start - self.origin) * 1000)),
            "status": "pending",
        }
        self.events.append(event)
        token = self.parent.set(event["id"])
        try:
            yield
            event["status"] = "ok"
        except asyncio.CancelledError:
            event["status"] = "cancelled"
            raise
        except TimeoutError:
            event["status"] = "timeout"
            raise
        except Exception:
            event["status"] = "failed"
            raise
        finally:
            self.parent.reset(token)
            event["durationMs"] = max(0, round((self.clock() - start) * 1000))

    def snapshot(self):
        return {"timeline": [dict(e) for e in self.events], "omitted": self.dropped}
