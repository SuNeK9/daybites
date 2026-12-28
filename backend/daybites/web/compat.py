"""V1 import compatibility. The implementation lives in daybites.infrastructure.legacy_auth."""

from ..infrastructure.legacy_auth import (
    invites,
    login_hash,
    signed_name,
)

__all__ = ["invites", "login_hash", "signed_name"]
