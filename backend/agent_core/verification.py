"""Hard guards surround every repair. Review may reject, never waive a guard."""

from collections.abc import Awaitable, Callable, Iterable
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from .contracts import Fault
from .execution import Budget

T = TypeVar("T", bound=BaseModel)


class CandidateError(Fault):
    def __init__(self, reason="invalid_candidate"):
        super().__init__(reason, 422)


async def verify(
    schema: type[T],
    candidate,
    guards: Iterable[Callable[[T], None]],
    *,
    budget: Budget,
    review: Callable[[T], Awaitable[bool]] | None = None,
    repair: Callable[[str], Awaitable[dict]] | None = None,
) -> T:
    """Repairs are bounded and allowed only for explicitly recoverable candidates."""
    import asyncio

    checks = tuple(guards)
    for attempt in range(2):
        try:
            item = schema.model_validate(candidate)
            for guard in checks:
                guard(item)
            if review:
                async with asyncio.timeout(budget.remaining()):
                    if not await review(item):
                        raise CandidateError("review_rejected")
            return item
        except (CandidateError, ValidationError) as error:
            reason = (
                error.code if isinstance(error, CandidateError) else "invalid_shape"
            )
            if repair is None or attempt:
                raise CandidateError(reason) from None
            async with asyncio.timeout(budget.remaining()):
                candidate = await repair(reason)
    raise CandidateError()
