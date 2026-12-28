"""V1 import compatibility. The implementation lives in daybites.agent.meal_plan."""

from ..agent.meal_plan import (
    DIGITS,
    NUMBER,
    PLAN,
    SEPARATOR,
    library_portion,
    normalized,
    packaged_meal,
    parallel_meal,
    valid_parts,
)

__all__ = [
    "DIGITS",
    "NUMBER",
    "PLAN",
    "SEPARATOR",
    "library_portion",
    "normalized",
    "packaged_meal",
    "parallel_meal",
    "valid_parts",
]
