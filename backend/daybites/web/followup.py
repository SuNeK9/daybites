"""V1 import compatibility. The implementation lives in daybites.agent.legacy_followup."""

from ..agent.legacy_followup import (
    ACCEPT,
    DECLINE,
    FAILED,
    OFFER,
    ORIGINAL,
    REFERENCE,
    RETRY,
    STOP,
    TARGET,
    compatible,
    continue_edit,
    is_reply,
    keep,
    retry_edit,
    short_reply,
)

__all__ = [
    "ACCEPT",
    "DECLINE",
    "FAILED",
    "OFFER",
    "ORIGINAL",
    "REFERENCE",
    "RETRY",
    "STOP",
    "TARGET",
    "compatible",
    "continue_edit",
    "is_reply",
    "keep",
    "retry_edit",
    "short_reply",
]
