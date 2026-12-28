"""Shared normalization and per-field scaling."""

from ..schema import Nutrition


def key(name):
    return "".join(name.casefold().split())


def scaled(values, ratio):
    return Nutrition.model_validate(
        {k: round(v * ratio, 2) if v is not None else None for k, v in values.items()}
    ).model_dump()
