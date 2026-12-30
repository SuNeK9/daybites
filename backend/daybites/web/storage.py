"""V1 import compatibility. The implementation lives in daybites.infrastructure.accounts."""

from fastapi import HTTPException

from ..database import Sandbox
from ..domain.journal import LedgerError
from ..infrastructure.accounts import (
    SQL,
    admin_owner,
    admin_status,
    configured_admin_owner,
    has_valid_admin,
    identity,
    info,
    is_admin,
    migrate_legacy_admin,
    purge,
    quota,
    reserve,
    set_admin,
    setup,
    today,
    uid,
    web_totals,
)
from ..infrastructure.accounts import provision as provision_account


def provision(store, username, limit=20, ledger=None, *, admin=False):
    """Translate domain validation to the legacy command's HTTP error."""
    try:
        return provision_account(store, username, limit, ledger, admin=admin)
    except LedgerError as error:
        raise HTTPException(error.status_code, error.detail) from error


if __name__ == "__main__":
    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument(
        "--import-json",
        action="store_true",
        help="Read an isolated ledger JSON object from stdin",
    )
    args = parser.parse_args()
    print(
        provision(
            Sandbox(),
            args.name,
            ledger=json.load(sys.stdin) if args.import_json else None,
        )
    )


__all__ = [
    "SQL",
    "Sandbox",
    "admin_owner",
    "admin_status",
    "configured_admin_owner",
    "has_valid_admin",
    "identity",
    "info",
    "is_admin",
    "migrate_legacy_admin",
    "provision",
    "purge",
    "quota",
    "reserve",
    "set_admin",
    "setup",
    "today",
    "uid",
    "web_totals",
]
