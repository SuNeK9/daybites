"""V1 import compatibility. The implementation lives in daybites.application.recognition."""

from ..application.recognition import (
    LegacyRequest,
    Metered,
    adapt,
    describe,
    describe_change,
    label,
    recognize,
    resume_preview,
    shortcut,
)

__all__ = [
    "LegacyRequest",
    "Metered",
    "adapt",
    "describe",
    "describe_change",
    "label",
    "recognize",
    "resume_preview",
    "shortcut",
]
