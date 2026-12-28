"""V1 import compatibility. The implementation lives in daybites.domain.journal."""

from fastapi import HTTPException

from ..domain.journal import (
    FIELDS,
    UNITS,
    LedgerError,
    basis,
    canonical,
    context_state,
    convert,
    empty,
    find,
    food,
    meal,
    memory,
    name,
    nutrition,
    product,
    recorded,
    revision,
    save,
    similar,
    snapshot,
    summarize_month,
    uid,
    uuid,
    valid_day,
    view,
)
from ..domain.journal import mutate as mutate_ledger


def mutate(s, m):
    """Preserve the exception shape expected by V1 callers and command bridges."""
    try:
        return mutate_ledger(s, m)
    except LedgerError as error:
        raise HTTPException(error.status_code, error.detail) from error


def require(condition, message="参数无效", status=400):
    """Keep the v1 HTTP validation contract at the transport boundary."""
    if not condition:
        raise HTTPException(status, message)


__all__ = [
    "FIELDS",
    "UNITS",
    "LedgerError",
    "basis",
    "canonical",
    "context_state",
    "convert",
    "empty",
    "find",
    "food",
    "meal",
    "memory",
    "mutate",
    "name",
    "nutrition",
    "product",
    "recorded",
    "require",
    "revision",
    "save",
    "similar",
    "snapshot",
    "summarize_month",
    "uid",
    "uuid",
    "valid_day",
    "view",
]
