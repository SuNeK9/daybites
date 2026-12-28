"""Authenticated access to an account. A cookie is never a task input."""

import json
from dataclasses import dataclass, field

from agent_core.contracts import Fault, Principal
from agent_core.runtime import Runtime
from runtime_adapters.storage import SQLiteStore

from ..domain.journal import context_state
from ..infrastructure.accounts import identity, purge
from ..schema import Turn
from .legacy_auth import digest


def snapshot_for(db, user, window):
    state = json.loads(user["data"])
    ctx = context_state(state)
    ctx.saved = [
        Turn.model_validate_json(row[0])
        for row in db.execute(
            "SELECT payload FROM chat WHERE owner=? AND day=? AND expires>unixepoch() ORDER BY rowid",
            (user["owner"], window),
        )
    ]
    return state, ctx


@dataclass
class Scope:
    store: object
    token: str = field(repr=False)
    settings: object
    name: str = field(init=False)
    actor: Principal = field(init=False)
    rt: Runtime = field(init=False)

    def __post_init__(self):
        with self.store.connection() as db:
            user = identity(db, self.token)
        self.name = user["name"]
        self.actor = Principal(
            owner=user["owner"],
            session=digest(self.token),
            capabilities=frozenset({"confirm", "propose", "read", "photo"}),
        )
        self.rt = Runtime(SQLiteStore(self.store.transaction), authorize=self.authorize)

    def user(self, db):
        user = identity(db, self.token)
        if user["owner"] != self.actor.owner:
            raise Fault("authentication_required", 401)
        return user

    def authorize(self, tx, actor):
        if actor != self.actor:
            raise Fault("authentication_required", 401)
        self.user(tx.conn)

    def clean(self, tx):
        purge(tx.conn)
