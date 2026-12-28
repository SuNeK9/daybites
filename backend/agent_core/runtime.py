"""Short state transitions. Never hold a store transaction across an await."""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from .contracts import (
    TERMINAL,
    Cancel,
    Confirm,
    Decision,
    Display,
    Fault,
    Input,
    Output,
    Prepared,
    Principal,
    Task,
    View,
    fingerprint,
)
from .contracts import State as S
from .ports import Clock, Handler, IdSource, Store, Unit
from .state import advance, view


def uid():
    return str(uuid.uuid4())


@dataclass(frozen=True)
class Run:
    task: Task
    fresh: bool


def expect(task, version):
    if task.version != version:
        raise Fault("stale_task")


class Runtime:
    def __init__(
        self,
        store: Store,
        *,
        clock: Clock = time.time,
        ids: IdSource = uid,
        ttl: int = 86400,
        authorize: Callable[[Unit, Principal], None] | None = None,
    ):
        self.store, self.clock, self.ids = store, clock, ids
        self.ttl = ttl
        self.authorize = authorize

    def check(self, tx, actor, capability=None):
        actor.check(self.clock(), capability)
        if self.authorize:
            self.authorize(tx, actor)

    def _task(self, tx, actor, task_id):
        data = tx.read("tasks", actor.owner, task_id)
        if data is None:
            raise Fault("missing_task", 404)
        task = Task.model_validate(data)
        if task.expires <= self.clock():
            raise Fault("expired", 410)
        return task

    def _record(self, tx, actor, task, event, before=None):
        if before is not None:
            expect(self._task(tx, actor, task.id), before.version)
            if task.id != before.id or task.version != before.version + 1:
                raise Fault("invalid_version")
        tx.put(
            "tasks",
            actor.owner,
            task.id,
            task.data(),
            task=task.conversation,
            expires=task.expires,
            new=before is None,
        )
        tx.put(
            "events",
            actor.owner,
            f"{task.id}/{task.version}",
            {
                "sequence": task.version,
                "event": event,
                "time": self.clock(),
                "state": task.state.value,
                "turn": task.turn,
            },
            task=task.id,
            expires=task.expires,
            new=True,
        )
        if task.state not in {S.RECEIVED, S.PLANNING, S.EXECUTING, S.VERIFYING}:
            run = tx.read("runs", actor.owner, task.turn)
            if run:
                # Keep the execution outcome distinct from later confirmation or cancellation.
                # Cancelling a running task hides its result immediately. Only the
                # executing worker can report that the external attempt has ended.
                if not (event == "cancel" and before and before.state == S.EXECUTING):
                    run.setdefault("end", self.clock())
                    run.setdefault("status", task.state.value)
                run.update(
                    taskStatus=task.state.value, lastEvent=event, updated=self.clock()
                )
                if event == "commit":
                    run["changedCount"] = len(task.result["changed"])
                tx.put(
                    "runs",
                    actor.owner,
                    task.turn,
                    run,
                    task=task.id,
                    expires=task.expires,
                )
        if before and before.proposal and before.proposal != task.proposal:
            p = tx.read("proposals", actor.owner, before.proposal)
            if p:
                p["status"] = (
                    "committed" if task.state == S.COMPLETED else "invalidated"
                )
                tx.put(
                    "proposals",
                    actor.owner,
                    before.proposal,
                    p,
                    task=task.id,
                    expires=task.expires,
                )
        return task

    def _focus(self, tx, actor, task):
        tx.put(
            "conversations",
            actor.owner,
            task.conversation,
            {"task": task.id, "generation": self.ids()},
            task=task.id,
            expires=task.expires,
        )

    def accept(
        self,
        actor: Principal,
        item: Input,
        *,
        policy="default",
        prepare=None,
        initial=None,
        expires=None,
    ) -> Run:
        now = self.clock()
        key = item.client_turn_id
        digest = fingerprint(item.data())
        with self.store.transaction() as tx:
            self.check(tx, actor)
            old = tx.read("turns", actor.owner, key)
            if old:
                if old["digest"] != digest:
                    raise Fault("idempotency_conflict")
                return Run(self._task(tx, actor, old["task"]), False)
            turn = self.ids()
            if item.task_id:
                before = self._task(tx, actor, item.task_id)
                expect(before, item.expected_version)
                if (
                    before.state
                    not in (S.WAITING, S.AWAITING, S.CONFLICT, S.INTERRUPTED)
                    or before.conversation != item.conversation_id
                    or (before.pack, before.pack_version)
                    != (item.event.pack, item.event.version)
                ):
                    raise Fault("invalid_continuation")
                task = advance(before, S.PLANNING, turn=turn)
                self._record(tx, actor, task, "continue", before)
            else:
                end = min(
                    now + self.ttl, expires if expires is not None else now + self.ttl
                )
                if end <= now:
                    raise Fault("expired", 410)
                task = Task(
                    id=self.ids(),
                    conversation=item.conversation_id,
                    turn=turn,
                    pack=item.event.pack,
                    pack_version=item.event.version,
                    kind=item.event.kind,
                    policy=policy,
                    created=now,
                    expires=end,
                    workspace=initial or {},
                )
                self._record(tx, actor, task, "receive")
                task = self._record(tx, actor, advance(task, S.PLANNING), "plan", task)
            self._focus(tx, actor, task)
            tx.put(
                "turns",
                actor.owner,
                key,
                {"id": turn, "digest": digest, "task": task.id},
                task=task.id,
                expires=task.expires,
                new=True,
            )
            tx.put(
                "runs",
                actor.owner,
                turn,
                {
                    "task": task.id,
                    "version": task.version,
                    "policy": task.policy,
                    "pack": task.pack,
                    "packVersion": task.pack_version,
                    "kind": task.kind,
                    "start": now,
                    "turn": turn,
                    "client": key,
                },
                task=task.id,
                expires=task.expires,
                new=True,
            )
            if prepare:
                prepare(tx, task)
            return Run(task, True)

    def start(self, actor, task):
        with self.store.transaction() as tx:
            self.check(tx, actor)
            return self._record(tx, actor, advance(task, S.EXECUTING), "execute", task)

    def reserve(self, actor, task, charge: Callable, *, on_attempt=None):
        """One charge per turn. Record each external attempt before leaving the store."""
        with self.store.transaction() as tx:
            self.check(tx, actor)
            current = self._task(tx, actor, task.id)
            expect(current, task.version)
            if current.state != S.EXECUTING:
                raise Fault("not_running")
            first = not tx.read("reservations", actor.owner, task.turn)
            if first:
                charge(tx)
                tx.put(
                    "reservations",
                    actor.owner,
                    task.turn,
                    {"at": self.clock()},
                    task=task.id,
                    expires=task.expires,
                    new=True,
                )
            if on_attempt:
                on_attempt(tx, first)
            return first

    def finish(self, actor, task: Task, output: Output, *, on_result=None) -> View:
        with self.store.transaction() as tx:
            self.check(tx, actor, "propose" if output.prepared else None)
            checked = self._record(
                tx, actor, advance(task, S.VERIFYING), "verify", task
            )
            result = {"kind": output.kind, "display": output.display}
            updates = {"result": result, "workspace": output.workspace}
            target = S.WAITING if output.kind == "question" else S.COMPLETED
            if output.prepared:
                target = S.AWAITING
                pid = self.ids()
                revision = checked.revision + 1
                summary = Display(
                    proposal_id=pid,
                    revision=revision,
                    expected_version=checked.version + 1,
                    digest=fingerprint(output.display),
                )
                result["proposal"] = summary.data()
                updates.update(proposal=pid, revision=revision)
                tx.put(
                    "proposals",
                    actor.owner,
                    pid,
                    {
                        "status": "active",
                        "task": task.id,
                        "summary": summary.data(),
                        "prepared": output.prepared.data(),
                    },
                    task=task.id,
                    expires=task.expires,
                    new=True,
                )
            final = self._record(
                tx, actor, advance(checked, target, **updates), output.kind, checked
            )
            if on_result:
                on_result(tx, final)
            return view(final)

    def stop(self, actor, task, *, retryable=False, code="execution_failed"):
        with self.store.transaction() as tx:
            self.check(tx, actor)
            target = S.INTERRUPTED if retryable else S.FAILED
            final = advance(task, target, result={"kind": "error", "code": code})
            return view(self._record(tx, actor, final, "stop", task))

    def lookup(self, actor, task_id, *, after=None) -> tuple[View, list]:
        with self.store.transaction() as tx:
            self.check(tx, actor)
            task = self._task(tx, actor, task_id)
            events = []
            if after is not None:
                events = sorted(
                    (
                        e
                        for e in tx.rows("events", actor.owner, task.id)
                        if e["sequence"] > after
                    ),
                    key=lambda e: e["sequence"],
                )
            return view(task), events

    def by_client(self, actor, key) -> View:
        with self.store.transaction() as tx:
            self.check(tx, actor)
            item = tx.read("turns", actor.owner, key)
            if not item:
                raise Fault("missing_turn", 404)
            return view(self._task(tx, actor, item["task"]))

    def active(self, actor, conversation):
        with self.store.transaction() as tx:
            self.check(tx, actor)
            focus = tx.read("conversations", actor.owner, conversation) or {}
            tasks = [
                Task.model_validate(d)
                for d in tx.rows("tasks", actor.owner, conversation)
                if d["expires"] > self.clock() and d["state"] not in TERMINAL
            ]
            tasks.sort(
                key=lambda t: (t.id == focus.get("task"), t.created), reverse=True
            )
            return [view(t) for t in tasks]

    def park(self, actor, task_id, version, request_id):
        """Invalidate presentation proofs on a local topic change, preserving the task."""
        with self.store.transaction() as tx:
            self.check(tx, actor)
            task = self._task(tx, actor, task_id)
            digest = fingerprint([task_id, "park", version])
            old = tx.read("requests", actor.owner, request_id)
            if old:
                if old["digest"] != digest:
                    raise Fault("idempotency_conflict")
                return view(task)
            expect(task, version)
            if task.state not in (S.AWAITING, S.WAITING, S.INTERRUPTED, S.CONFLICT):
                raise Fault("invalid_continuation")
            active = tx.read("conversations", actor.owner, task.conversation)
            if active and active.get("task") == task.id:
                tx.put(
                    "conversations",
                    actor.owner,
                    task.conversation,
                    {"task": None, "generation": self.ids()},
                    task=task.id,
                    expires=task.expires,
                )
            tx.put(
                "requests",
                actor.owner,
                request_id,
                {"digest": digest},
                task=task.id,
                expires=task.expires,
                new=True,
            )
            return view(task)

    def cancel(self, actor, task_id, command: Cancel, *, on_cancel=None):
        with self.store.transaction() as tx:
            self.check(tx, actor)
            digest = fingerprint([task_id, "cancel", command.data()])
            old = tx.read("requests", actor.owner, command.request_id)
            if old:
                if old["digest"] != digest:
                    raise Fault("idempotency_conflict")
                return view(self._task(tx, actor, task_id))
            task = self._task(tx, actor, task_id)
            expect(task, command.expected_version)
            final = advance(
                task, S.CANCELLED, result={"kind": "cancelled"}, workspace={}
            )
            self._record(tx, actor, final, "cancel", task)
            tx.put(
                "requests",
                actor.owner,
                command.request_id,
                {"digest": digest},
                task=task_id,
                expires=task.expires,
                new=True,
            )
            if on_cancel:
                on_cancel(tx, final)
            return view(final)

    def _validate_proposal(self, tx, actor, task, item):
        expect(task, item.expected_version)
        if task.state != S.AWAITING or task.proposal != item.proposal_id:
            raise Fault("stale_proposal")
        p = tx.read("proposals", actor.owner, task.proposal)
        fields = Display.model_validate(
            {
                k: v
                for k, v in item.data().items()
                if k not in ("presentationId", "requestId")
            }
        )
        if (
            not p
            or p["status"] != "active"
            or p["task"] != task.id
            or p["summary"] != fields.data()
        ):
            raise Fault("stale_proposal")
        return Prepared.model_validate(p["prepared"])

    def present(self, actor, task_id, item: Display, *, activate=False):
        with self.store.transaction() as tx:
            self.check(tx, actor, "confirm")
            task = self._task(tx, actor, task_id)
            self._validate_proposal(tx, actor, task, item)
            focus = tx.read("conversations", actor.owner, task.conversation)
            if activate and (not focus or focus["task"] != task_id):
                self._focus(tx, actor, task)
                focus = tx.read("conversations", actor.owner, task.conversation)
            if not focus or focus["task"] != task_id:
                raise Fault("focus_changed")
            pid = self.ids()
            tx.put(
                "presentations",
                actor.owner,
                pid,
                {
                    "task": task_id,
                    "session": actor.session,
                    "proposal": task.proposal,
                    "focus": focus["generation"],
                    "expires": min(task.expires, self.clock() + 1800),
                },
                task=task.id,
                expires=min(task.expires, self.clock() + 1800),
                new=True,
            )
            return pid

    def receipt(self, actor, request_id):
        with self.store.transaction() as tx:
            self.check(tx, actor)
            req = tx.read("requests", actor.owner, request_id)
            receipt = (
                tx.read("receipts", actor.owner, req["proposal"])
                if req and req.get("proposal")
                else None
            )
            if not receipt or receipt["expires"] <= self.clock():
                raise Fault("missing_receipt", 404)
            return receipt["result"]

    def confirm(
        self, actor, task_id, item: Confirm, handler: Handler, *, on_commit=None
    ) -> View:
        """The handler must use this transaction, or raise before any effect escapes."""
        digest = fingerprint([task_id, "confirm", item.data()])
        with self.store.transaction() as tx:
            self.check(tx, actor, "confirm")
            prior = tx.read("requests", actor.owner, item.request_id)
            if prior and prior["digest"] != digest:
                raise Fault("idempotency_conflict")
            receipt = tx.read("receipts", actor.owner, item.proposal_id)
            task = self._task(tx, actor, task_id)
            if receipt:
                for key, value in receipt["summary"].items():
                    if item.data().get(key) != value:
                        raise Fault("stale_proposal")
                if receipt["task"] != task_id:
                    raise Fault("stale_proposal")
                if not prior:
                    tx.put(
                        "requests",
                        actor.owner,
                        item.request_id,
                        {"digest": digest, "proposal": item.proposal_id},
                        task=task.id,
                        expires=task.expires,
                        new=True,
                    )
                return view(task)
            op = self._validate_proposal(tx, actor, task, item)
            p = tx.read("presentations", actor.owner, item.presentation_id)
            f = tx.read("conversations", actor.owner, task.conversation)
            if (
                not p
                or not f
                or p["expires"] <= self.clock()
                or p["session"] != actor.session
                or p["task"] != task_id
                or p["proposal"] != task.proposal
                or f["generation"] != p["focus"]
                or f["task"] != task_id
            ):
                raise Fault("presentation_required")
            result: Decision = handler(tx, actor, task, op, item.request_id)
            data = {
                "kind": "receipt",
                "requestId": item.request_id,
                "changed": result.changed,
                "display": result.outcome,
            }
            final = self._record(
                tx,
                actor,
                advance(task, S.COMPLETED, result=data, workspace={}),
                "commit",
                task,
            )
            tx.put(
                "receipts",
                actor.owner,
                item.proposal_id,
                {
                    "task": task.id,
                    "summary": task.result["proposal"],
                    "expires": task.expires,
                    "result": data,
                },
                task=task.id,
                expires=task.expires,
                new=True,
            )
            tx.put(
                "requests",
                actor.owner,
                item.request_id,
                {"digest": digest, "proposal": item.proposal_id},
                task=task.id,
                expires=task.expires,
                new=True,
            )
            if on_commit:
                on_commit(tx, final)
            return view(final)

    def conflict(self, actor, task_id, item: Confirm, reason="resource_changed"):
        """After a failed commit transaction, invalidate only the same active revision."""
        with self.store.transaction() as tx:
            self.check(tx, actor)
            task = self._task(tx, actor, task_id)
            self._validate_proposal(tx, actor, task, item)
            final = advance(
                task, S.CONFLICT, result={"kind": "conflict", "code": reason}
            )
            return view(self._record(tx, actor, final, "conflict", task))
