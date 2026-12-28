"""Versioned envelopes. All externally supplied identifiers are scoped by Principal."""

import json
from enum import StrEnum
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

Id = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.:-]{1,128}$")]
Payload = dict[str, JsonValue]


def encode(value) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def fingerprint(value) -> str:
    return sha256(encode(value).encode()).hexdigest()


class Fault(Exception):
    """Only the public code may cross the HTTP/telemetry boundary."""

    def __init__(self, code: str, status: int = 409):
        self.code = code
        self.status = status
        super().__init__(code)


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, allow_inf_nan=False, populate_by_name=True
    )

    def data(self) -> Payload:
        return self.model_dump(mode="json", by_alias=True)


class Principal(Contract):
    owner: str
    session: str
    capabilities: frozenset[str] = frozenset()
    expires: float | None = None

    def check(self, now: float, capability: str | None = None):
        if (
            not self.owner
            or not self.session
            or (self.expires is not None and self.expires <= now)
        ):
            raise Fault("authentication_required", 401)
        if capability and capability not in self.capabilities:
            raise Fault("forbidden", 403)


class Envelope(Contract):
    schema_version: Literal[1] = Field(1, alias="schemaVersion")
    pack: Id
    kind: Id
    version: Id
    body: Payload


class Input(Contract):
    client_turn_id: Id = Field(alias="clientTurnId")
    conversation_id: Id = Field(alias="conversationId")
    task_id: Id | None = Field(None, alias="taskId")
    expected_version: int | None = Field(
        None, ge=1, strict=True, alias="expectedVersion"
    )
    event: Envelope

    @model_validator(mode="after")
    def continuation(self):
        if (self.task_id is None) != (self.expected_version is None):
            raise ValueError("task version required for continuation")
        return self


class Display(Contract):
    proposal_id: Id = Field(alias="proposalId")
    expected_version: int = Field(alias="expectedVersion", strict=True, ge=1)
    revision: int = Field(strict=True, ge=1)
    digest: Id = Field(alias="displayDigest")


class Confirm(Display):
    request_id: Id = Field(alias="requestId")
    presentation_id: Id = Field(alias="presentationId")


class Cancel(Contract):
    request_id: Id = Field(alias="requestId")
    expected_version: int = Field(alias="expectedVersion", strict=True, ge=1)


class State(StrEnum):
    RECEIVED = "received"
    PLANNING = "planning"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    WAITING = "waiting_input"
    AWAITING = "awaiting_confirmation"
    INTERRUPTED = "interrupted"
    CONFLICT = "conflict"
    CANCELLED = "cancelled"
    FAILED = "failed"
    EXPIRED = "expired"
    COMPLETED = "completed"


TERMINAL = frozenset((State.CANCELLED, State.EXPIRED, State.FAILED, State.COMPLETED))


class Task(Contract):
    id: Id
    conversation: Id
    turn: Id
    pack: Id
    pack_version: Id
    kind: Id
    policy: Id
    created: float
    expires: float
    state: State = State.RECEIVED
    version: int = 1
    revision: int = 0
    proposal: Id | None = None
    result: Payload = Field(default_factory=dict)
    workspace: Payload = Field(default_factory=dict)


class Prepared(Contract):
    """Private command and resource preconditions never leave the service."""

    operation: Id
    command: Payload
    preconditions: Payload
    display: Payload


class Output(Contract):
    kind: Literal["answer", "question", "proposal"]
    display: Payload
    prepared: Prepared | None = None
    workspace: Payload = Field(default_factory=dict)

    @model_validator(mode="after")
    def proposal_consistency(self):
        if (self.kind == "proposal") != (self.prepared is not None):
            raise ValueError("proposal mismatch")
        if self.prepared and self.prepared.display != self.display:
            raise ValueError("display mismatch")
        return self


class Decision(Contract):
    outcome: Payload
    changed: list[str] = Field(default_factory=list)


class View(Contract):
    id: Id = Field(alias="taskId")
    turn: Id = Field(alias="turnId")
    version: int
    status: State
    result: Payload
    actions: list[str] = Field(alias="allowedActions")
    sequence: int = Field(alias="lastSequence")
    expires: float = Field(alias="expiresAt")
