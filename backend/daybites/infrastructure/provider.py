"""A model adapter with one reservation per turn, time limits and content-free spans."""

import asyncio
from dataclasses import asdict

from agent_core.checkpoints import Checkpoints
from agent_core.contracts import Fault
from agent_core.execution import Budget
from agent_core.gateway import Gateway, Usage
from agent_core.telemetry import Trace

from ..tools import TOOLS
from .accounts import reserve

STAGES = {
    "meal",
    "import",
    "audit",
    "split",
    "verifyLabel",
    "supplement",
    "revision",
    "photoReview",
    "mealPlan",
}


def read_usage(response):
    u = response.usage
    if not u:
        return Usage()
    cached = u.prompt_cache_hit_tokens
    if cached is None and u.prompt_tokens_details:
        cached = u.prompt_tokens_details.get("cached_tokens")
    return Usage(
        u.prompt_tokens,
        u.completion_tokens,
        cached if type(cached) is int and cached >= 0 else None,
    )


def estimate_units(value):
    """Conservative input reservation. Media costs units, never its base64 size."""
    if isinstance(value, str):
        return len(value)
    if isinstance(value, dict):
        if value.get("type") in {"image_url", "input_image"}:
            return 2048
        return sum(len(k) + estimate_units(v) + 4 for k, v in value.items())
    if isinstance(value, (tuple, list)):
        return sum(estimate_units(v) + 1 for v in value)
    return 8


class Execution:
    def __init__(self, scope, task, features, *, slots=None):
        self.scope, self.task, self.features = scope, task, features
        self.budget = Budget(90, calls=36, tokens=384000)
        self.trace = Trace(
            {
                "bind",
                "context",
                "execute",
                "verify",
                "persist",
                "plan",
                "part",
                "tool.review_photo",
                "link",
                *("model." + stage for stage in STAGES),
                *("tool." + key for key in TOOLS),
            }
        )
        self.gateway = Gateway(self.budget, STAGES, slots=slots)
        self.day = task.conversation
        self.steps = Checkpoints(scope.rt)
        self.number = 0
        self.progress = "prepare"
        self.context_stats = {}
        self.relation = "fresh"
        self.aside = None
        self.route = None
        self.end_context = False
        self.resized_draft = False
        self.waiting = {}
        self.projection = None
        self.observations = {}
        self.pending_media = None
        self.media_guard = None

    def media_allowed(self):
        return self.scope.settings.read().v2_media_review

    def mark(self, stage):
        self.progress = stage if stage in STAGES else "photoReview"

    def wrap(self, model):
        execution = self

        class Adapter:
            async def generate(self, stage, inputs, tools, limit):
                with execution.trace.span("model." + stage):
                    return await execution.call(model, stage, inputs, tools, limit)

        return Adapter()

    async def call(self, model, stage, inputs, tools, limit):
        if stage == "photoReview" and not self.media_allowed():
            raise Fault("media_disabled", 403)
        scope = self.scope
        self.number += 1
        key = f"{self.number:02d}.{stage}"
        # Do not journal a model prompt, provider payload or JPEG. Keep only the
        # attempt identity, shape, usage and status. Paid calls are never replayed.
        claim = self.steps.claim(
            scope.actor,
            self.task,
            key,
            [stage, len(inputs), len(tools), limit],
            paid=True,
            lease=95,
            max_attempts=1,
        )
        if claim.cached is not None:
            raise Fault("external_result_unknown")

        async def invoke():
            if stage == "photoReview" and not self.media_allowed():
                raise Fault("media_disabled", 403)
            if stage == "photoReview" and "evidence" in self.features:
                if not self.media_guard:
                    raise Fault("media_disabled", 403)
                with scope.store.connection() as db:
                    self.media_guard(db)
            # A crash or timeout after dispatch leaves a counted, unknown usage.
            # Billing is independent of whether the user still wants the result.
            owner, turn = scope.actor.owner, self.task.turn
            row_id = None

            def book(tx, first):
                nonlocal row_id
                if first:
                    tx.conn.execute(
                        "INSERT INTO turns(owner,id,nonce,digest,day,window_day,result,status) VALUES(?,?,?,?,?,?,?,?)",
                        (
                            owner,
                            turn,
                            turn,
                            "",
                            self.day,
                            self.task.conversation,
                            "{}",
                            "started",
                        ),
                    )
                row_id = tx.conn.execute(
                    "INSERT INTO usage VALUES(?,?,?,0,0,0,1)", (owner, turn, stage)
                ).lastrowid

            scope.rt.reserve(
                scope.actor,
                self.task,
                lambda tx: reserve(tx.conn, scope.user(tx.conn)),
                on_attempt=book,
            )
            response = await model.generate(stage, inputs, tools, limit)
            used = read_usage(response)
            if used.total is not None:
                hit = (
                    used.cached
                    if used.cached is not None and used.cached <= used.incoming
                    else 0
                )
                with scope.store.transaction() as db:
                    db.execute(
                        "UPDATE usage SET input=?,cached=?,output=?,missing=0 "
                        "WHERE rowid=? AND owner=? AND turn=? AND stage=? AND missing=1",
                        (used.incoming, hit, used.outgoing, row_id, owner, turn, stage),
                    )
            return response

        try:
            estimate = limit + estimate_units(inputs) + estimate_units(tools)
            response = await self.gateway.call(stage, estimate, invoke, read_usage)
        except (Exception, asyncio.CancelledError):
            self.steps.complete(scope.actor, self.task, claim, error="provider")
            raise
        self.steps.complete(
            scope.actor, self.task, claim, asdict(self.gateway.spans[-1])
        )
        return response

    def finish(self, tx, status):
        owner = self.scope.actor.owner
        run = tx.read("runs", owner, self.task.turn)
        if not run:
            return
        tx.conn.execute(
            "UPDATE turns SET status=? WHERE owner=? AND id=?",
            (status, owner, self.task.turn),
        )
        run.update(
            end=self.scope.rt.clock(),
            status=status,
            spans=[asdict(s) for s in self.gateway.spans],
            context=self.context_stats,
            **self.trace.snapshot(),
        )
        tx.put(
            "runs",
            owner,
            self.task.turn,
            run,
            task=self.task.id,
            expires=self.task.expires,
        )
