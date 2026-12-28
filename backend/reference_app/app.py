"""Deterministic fixtures. Folder names are database records, never OS paths."""

from typing import Annotated

from pydantic import Field

from agent_core.contracts import (
    Confirm,
    Contract,
    Decision,
    Envelope,
    Fault,
    Input,
    Output,
    Prepared,
    Principal,
)
from agent_core.registry import Registry
from agent_core.runtime import Runtime

Title = Annotated[str, Field(min_length=1, max_length=32)]


class Rename(Contract):
    title: Title
    target: str | None = None


class Capitalize(Contract):
    text: Title


def actor(owner="demo", session="device_1"):
    return Principal(
        owner=owner, session=session, capabilities={"propose", "confirm", "read"}
    )


def request(key="t1", conversation="inbox", task=None, **body):
    return Input(
        client_turn_id=key,
        conversation_id=conversation,
        task_id=task.id if task else None,
        expected_version=task.version if task else None,
        event=Envelope(
            pack="reference",
            version="1",
            kind="rename",
            body=body or {"title": "B", "target": "R1"},
        ),
    )


class Example:
    def __init__(self, store, **options):
        self.rt = Runtime(store, **options)
        self.registry = Registry().register("reference", "1", "rename", Rename)
        self.registry.register("text", "1", "capitalize", Capitalize)

    def seed(self, who):
        with self.rt.store.transaction() as tx:
            for key in ("R1", "R2"):
                if not tx.read("evidence", who.owner, key):
                    tx.put(
                        "evidence",
                        who.owner,
                        key,
                        {"id": key, "version": 7, "title": "A"},
                        new=True,
                    )

    def fetch(self, who, key="R1"):
        who.check(self.rt.clock(), "read")
        with self.rt.store.transaction() as tx:
            return tx.read("evidence", who.owner, key)

    def run(self, who, item):
        body = self.registry.validate(item.event)
        accepted = self.rt.accept(who, item)
        if not accepted.fresh:
            return self.rt.lookup(who, accepted.task.id)[0]
        task = self.rt.start(who, accepted.task)
        if isinstance(body, Capitalize):
            out = Output(kind="answer", display={"text": body.text.upper()})
        elif not body.target:
            out = Output(
                kind="question",
                display={"choices": ["R1", "R2"]},
                workspace=body.data(),
            )
        else:
            row = self.fetch(who, body.target)
            if not row:
                return self.rt.stop(who, task, code="unknown_resource")
            display = {"before": row, "title": body.title}
            out = Output(
                kind="proposal",
                display=display,
                prepared=Prepared(
                    operation="rename",
                    command=body.data(),
                    preconditions=row,
                    display=display,
                ),
            )
        return self.rt.finish(who, task, out)

    @staticmethod
    def write(tx, who, task, op, rid):
        if task.pack != "reference" or op.operation != "rename":
            raise Fault("invalid_command")
        row = tx.read("evidence", who.owner, op.command["target"])
        if row != op.preconditions:
            raise Fault("resource_changed")
        row.update(title=op.command["title"], version=row["version"] + 1)
        tx.put("evidence", who.owner, row["id"], row)
        return Decision(outcome=row, changed=[row["id"]])

    def confirm(self, who, tid, cmd: Confirm, **kwargs):
        try:
            return self.rt.confirm(who, tid, cmd, self.write, **kwargs)
        except Fault as e:
            if e.code == "resource_changed":
                self.rt.conflict(who, tid, cmd)
            raise
