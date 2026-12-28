"""Scoped context selection. Only a trusted adapter can resolve content references."""

from collections.abc import Iterable
from dataclasses import dataclass

from .contracts import Fault, Principal


@dataclass(frozen=True)
class Part:
    key: str
    owner: str
    source: str
    text: str
    priority: int = 0
    version: int = 0
    required: bool = False
    expires: float | None = None
    capability: str | None = None
    scope: str | None = None


@dataclass(frozen=True)
class Selection:
    selected: tuple[Part, ...]
    units: int
    dropped: int


def select(
    actor: Principal,
    parts: Iterable[Part],
    *,
    now: float,
    capacity: int,
    measure=len,
    scope=None,
) -> Selection:
    actor.check(now)
    visible = {}
    count = 0
    for i, p in enumerate(parts):
        if actor.owner != p.owner or (p.scope is not None and p.scope != scope):
            continue
        if p.capability and p.capability not in actor.capabilities:
            continue
        if p.expires is not None and p.expires <= now:
            continue
        count += 1
        old = visible.get(p.key)
        if old is None or old[1].version < p.version:
            visible[p.key] = (i, p)
    ranked = sorted(
        visible.values(), key=lambda it: (not it[1].required, -it[1].priority, it[0])
    )
    chosen = []
    spent = 0
    for idx, part in ranked:
        cost = measure(part.text)
        if cost < 0:
            raise Fault("invalid_length", 422)
        if spent + cost > capacity:
            if part.required:
                raise Fault("context_limit", 422)
            continue
        chosen.append((idx, part))
        spent += cost
    return Selection(tuple(p for _, p in sorted(chosen)), spent, count - len(chosen))
