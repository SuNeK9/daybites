"""Versioned interface to the existing meal engine. Transport details end here."""

from typing import Literal

from pydantic import Field

from agent_core.contracts import Contract, Fault, Output
from agent_core.registry import Registry
from agent_core.verification import verify

PACK = "daybites"
VERSION = "1"


class Message(Contract):
    fields: dict[str, str] = Field(max_length=30)
    media: list[str] = Field(max_length=3)


class Answer(Contract):
    reply: str = Field(min_length=1, max_length=32000)
    action: Literal["keep"] = "keep"
    foods: list = Field(max_length=0)


def register():
    return (
        Registry()
        .register(PACK, VERSION, "query", Message)
        .register(PACK, VERSION, "meal", Message)
    )


async def read_answer(result, budget):
    if result.get("change") or result.get("foods") or result.get("action") != "keep":
        raise Fault("read_only", 422)
    await verify(Answer, {k: result[k] for k in Answer.model_fields}, (), budget=budget)
    return Output(kind="answer", display=result)
