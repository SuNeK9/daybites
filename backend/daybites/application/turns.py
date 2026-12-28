"""Admission, execution and recovery for the versioned DayBites contract."""

import asyncio
import logging

from agent_core.contracts import Fault, State, Task
from agent_core.state import advance, view
from runtime_adapters.storage import SQLiteStore

from ..agent.pack import read_answer, register
from ..infrastructure.provider import Execution
from ..infrastructure.rollout import switches
from .meal import bind, meal_output
from .proposals import persist as persist_result

log = logging.getLogger(__name__)
BUSY = {State.RECEIVED, State.PLANNING, State.EXECUTING, State.VERIFYING}


def recover(store):
    """This deployment has a single ASGI worker. Never repeat an ambiguous paid call."""
    from agent_core.contracts import Principal
    from agent_core.runtime import Runtime

    rt = Runtime(SQLiteStore(store.transaction))
    with rt.store.transaction() as tx:
        tx.purge(rt.clock())
        for row in tx.conn.execute("SELECT owner,payload FROM agent_tasks").fetchall():
            task = Task.model_validate_json(row["payload"])
            if task.state == State.CANCELLED:
                run = tx.read("runs", row["owner"], task.turn)
                if run and not run.get("end"):
                    run.update(status="cancelled", end=rt.clock())
                    tx.put(
                        "runs",
                        row["owner"],
                        task.turn,
                        run,
                        task=task.id,
                        expires=task.expires,
                    )
                    tx.conn.execute(
                        "UPDATE turns SET status='cancelled' WHERE owner=? AND id=?",
                        (row["owner"], task.turn),
                    )
                continue
            if task.state not in BUSY:
                continue
            # Startup has no user session. This transition can only seal an unfinished run.
            actor = Principal(owner=row["owner"], session="restart")

            target = State.INTERRUPTED if task.state != State.RECEIVED else State.FAILED
            rt._record(
                tx,
                actor,
                advance(task, target, result={"kind": "error", "code": "restarted"}),
                "restart",
                task,
            )
            run = tx.read("runs", row["owner"], task.turn)
            if run:
                run.update(status="restarted", end=rt.clock())
                tx.conn.execute(
                    "UPDATE turns SET status='restarted' WHERE owner=? AND id=?",
                    (actor.owner, task.turn),
                )
                tx.put(
                    "runs",
                    actor.owner,
                    task.turn,
                    run,
                    task=task.id,
                    expires=task.expires,
                )


class Turns:
    def __init__(self, execute, classify):
        self.registry = register()
        self.execute = execute
        self.classify = classify
        self.workers = {}
        self.slots = asyncio.Semaphore(8)

    def admit(self, scope, item, photos):
        message = self.registry.validate(item.event)
        flags = scope.settings.read()
        rt, actor = scope.rt, scope.actor
        if item.event.kind == "query" and (photos or item.task_id):
            raise Fault("read_only", 422)

        def prepare(tx, task):
            scope.clean(tx)
            if not item.task_id and not flags.permits(scope.name, item.event.kind):
                raise Fault("not_assigned", 403)
            if (
                len(self.workers) >= 16
                or sum(owner == actor.owner for owner, _ in self.workers) >= 3
            ):
                raise Fault("busy", 429)
            switches(task.policy)
            if item.event.kind == "meal":
                if not item.task_id and (
                    not {"save", "edit"} <= flags.v2_enabled_kinds
                    or not flags.v2_commit_enabled
                ):
                    raise Fault("not_assigned", 403)
                if task.kind not in ("meal", "edit", "save") or (
                    item.task_id and message.fields.get("newMeal") == "1"
                ):
                    raise Fault("invalid_continuation")

        run = rt.accept(actor, item, policy=flags.v2_policy_version, prepare=prepare)
        if not run.fresh:
            return view(run.task), None
        task = rt.start(actor, run.task)
        execution = Execution(scope, task, switches(task.policy), slots=self.slots)
        worker = asyncio.create_task(self.work(scope, task, message, photos, execution))
        key = (actor.owner, task.turn)
        self.workers[key] = (worker, execution)

        def remove(done):
            self.workers.pop(key, None)
            if not done.cancelled():
                done.exception()

        worker.add_done_callback(remove)
        return view(task), worker

    async def work(self, scope, task, message, photos, execution):
        actor, rt = scope.actor, scope.rt
        try:
            async with asyncio.timeout(execution.budget.remaining()):
                with execution.trace.span("bind"):
                    fields = bind(task, message.fields, execution.features)
                with execution.trace.span("execute"):
                    result = await self.execute(scope, fields, photos, execution)
                with execution.trace.span("verify"):
                    out = (
                        await read_answer(result, execution.budget)
                        if task.kind == "query"
                        else meal_output(scope, execution, fields, photos, result)
                    )

            def persist(tx, final):
                with execution.trace.span("persist"):
                    if execution.pending_media:
                        execution.pending_media.persist(tx.conn, scope.user(tx.conn))
                    persist_result(scope, tx, final, out, execution.observations)
                execution.finish(tx, final.state.value)

            return rt.finish(actor, task, out, on_result=persist)
        except (Exception, asyncio.CancelledError) as error:  # noqa: BLE001 - close a detached worker without leaking input
            code = self.classify(error)
            if code == "internal":
                log.error(
                    "DayBites task failure type=%s turn=%s",
                    type(error).__name__,
                    task.turn,
                )
            # Sealing a failed worker needs no live cookie. It can never submit a
            # proposal, reveal data or overwrite a newer generation (including cancel).
            with rt.store.transaction() as tx:
                data = tx.read("tasks", actor.owner, task.id)
                current = Task.model_validate(data) if data else None
                status = code
                if current == task and task.expires > rt.clock() and task.state in BUSY:
                    target = (
                        State.INTERRUPTED
                        if task.workspace
                        and code
                        in {
                            "deadline",
                            "unavailable",
                            "model_error",
                            "context_limit",
                            "budget_exhausted",
                            "restarted",
                            "quota",
                        }
                        else State.FAILED
                    )
                    final = advance(
                        task, target, result={"kind": "error", "code": code}
                    )
                    rt._record(tx, actor, final, "stop", task)
                elif current:
                    status = (
                        "cancelled"
                        if current.state == State.CANCELLED
                        else "superseded"
                    )
                execution.finish(tx, status)
            # Reading the original task still requires a current, authorized session.
            return rt.lookup(actor, task.id)[0]

    def progress(self, actor, turn):
        running = self.workers.get((actor.owner, turn))
        return running[1].progress if running else None
