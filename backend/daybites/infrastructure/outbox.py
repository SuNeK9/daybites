"""Post-commit mirror. Never turn an export failure into an ambiguous ledger write."""

import logging
import sqlite3

from ..infrastructure.exports import publish

log = logging.getLogger(__name__)


def flush(store):
    try:
        with store.connection() as db:
            pending = db.execute(
                "SELECT owner,key FROM agent_outbox ORDER BY rowid LIMIT 200"
            ).fetchall()
        if not pending:
            return
        publish(store)
        with store.transaction() as db:
            db.executemany("DELETE FROM agent_outbox WHERE owner=? AND key=?", pending)
    except (
        OSError,
        sqlite3.Error,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
    ) as error:
        log.warning("Sample projection deferred: %s", type(error).__name__)
