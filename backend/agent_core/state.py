"""State changes only. Effects and wall time come from the application service."""

from .contracts import TERMINAL, Fault, Task, View
from .contracts import State as S

_ALLOWED = {
    S.RECEIVED: {S.PLANNING},
    S.PLANNING: {S.EXECUTING, S.WAITING, S.INTERRUPTED},
    S.EXECUTING: {S.VERIFYING, S.INTERRUPTED},
    S.VERIFYING: {S.EXECUTING, S.WAITING, S.AWAITING, S.COMPLETED, S.INTERRUPTED},
    S.AWAITING: {S.PLANNING, S.COMPLETED, S.CONFLICT},
    S.WAITING: {S.PLANNING},
    S.CONFLICT: {S.PLANNING},
    S.INTERRUPTED: {S.EXECUTING, S.PLANNING},
}
_ACTIONS = {
    S.AWAITING: ["confirm", "adjust", "cancel"],
    S.WAITING: ["continue", "cancel"],
    S.CONFLICT: ["refresh", "cancel"],
    S.INTERRUPTED: ["resume", "cancel"],
}


def advance(task: Task, state: S, **updates) -> Task:
    if task.state in TERMINAL or (
        state not in _ALLOWED[task.state]
        and state not in {S.CANCELLED, S.FAILED, S.EXPIRED}
    ):
        raise Fault("illegal_transition")
    return task.model_copy(
        update={
            "state": state,
            "version": task.version + 1,
            "proposal": None,
            "result": {},
            **updates,
        }
    )


def view(task: Task) -> View:
    actions = [] if task.state in TERMINAL else _ACTIONS.get(task.state, ["cancel"])
    return View(
        id=task.id,
        turn=task.turn,
        version=task.version,
        status=task.state,
        actions=actions,
        sequence=task.version,
        result=task.result,
        expires=task.expires,
    )
