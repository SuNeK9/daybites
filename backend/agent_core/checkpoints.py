"""Attempt journal. Late results cannot advance the current generation."""

from dataclasses import dataclass

from .contracts import Fault, State, fingerprint
from .runtime import Runtime, expect


@dataclass(frozen=True)
class Claim:
    key: str
    generation: int
    cached: dict | None = None


class Checkpoints:
    def __init__(self, runtime: Runtime):
        self.rt = runtime

    def _guard(self, tx, actor, task):
        self.rt.check(tx, actor)
        current = self.rt._task(tx, actor, task.id)
        expect(current, task.version)
        if current.state != State.EXECUTING:
            raise Fault("not_running")

    def claim(self, actor, task, key, inputs, *, lease=75, paid=False, max_attempts=2):
        now = self.rt.clock()
        signature = fingerprint(
            [inputs, task.pack_version, task.policy, sorted(actor.capabilities)]
        )
        ref = f"{task.turn}/{key}"
        with self.rt.store.transaction() as tx:
            self._guard(tx, actor, task)
            before = tx.read("steps", actor.owner, ref)
            if before:
                if before["digest"] != signature:
                    raise Fault("input_changed")
                if before["status"] == "done":
                    return Claim(ref, before["generation"], before["result"])
                if before["status"] == "started":
                    if before["until"] > now:
                        raise Fault("already_running")
                    if before["paid"]:
                        raise Fault("external_result_unknown")
                if before["status"] == "unknown":
                    raise Fault("external_result_unknown")
                if before["generation"] >= max_attempts:
                    raise Fault("attempt_limit")
            epoch = before["generation"] + 1 if before else 1
            step = {
                "node": key,
                "digest": signature,
                "generation": epoch,
                "until": now + lease,
                "start": now,
                "status": "started",
                "paid": paid,
            }
            if before:
                tx.put(
                    "steps",
                    actor.owner,
                    f"{ref}/attempt/{epoch - 1}",
                    before,
                    task=task.id,
                    expires=task.expires,
                    new=True,
                )
            tx.put("steps", actor.owner, ref, step, task=task.id, expires=task.expires)
            return Claim(ref, epoch)

    def complete(self, actor, task, claim, result=None, *, error=None):
        with self.rt.store.transaction() as tx:
            self._guard(tx, actor, task)
            step = tx.read("steps", actor.owner, claim.key)
            if (
                not step
                or not claim.key.startswith(task.turn + "/")
                or step["generation"] != claim.generation
                or step["status"] != "started"
                or self.rt.clock() >= step["until"]
            ):
                raise Fault("lease_lost")
            step.update(
                status=("unknown" if step["paid"] else "error") if error else "done",
                end=self.rt.clock(),
                result={} if error else result or {},
            )
            tx.put(
                "steps",
                actor.owner,
                claim.key,
                step,
                task=task.id,
                expires=task.expires,
            )
