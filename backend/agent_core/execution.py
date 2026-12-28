"""Finite plans, shared call budgets and typed read-only tools."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Literal, TypeVar

from pydantic import ValidationError

from .contracts import Contract, Fault, Principal, fingerprint

T = TypeVar("T")


class Budget:
    """One event loop owns admission. No await between checking a limit and booking it."""

    def __init__(self, seconds: float, *, calls=32, tokens=96000, clock=time.monotonic):
        self.clock = clock
        self.deadline = clock() + seconds
        self.calls = calls
        self.tokens = tokens
        self.missing = 0

    def remaining(self):
        left = self.deadline - self.clock()
        if left <= 0:
            raise Fault("deadline", 504)
        return left

    def reserve(self, units):
        self.remaining()
        if units < 0 or self.calls <= 0 or units > self.tokens:
            raise Fault("budget_exhausted", 429)
        self.calls -= 1
        self.tokens -= units

    def reconcile(self, units, actual):
        if type(actual) is int and actual >= 0:
            self.tokens += units - actual
        else:
            self.missing += 1


@dataclass(frozen=True)
class Node:
    key: str
    kind: str
    depends_on: tuple[str, ...] = ()
    capability: str | None = None
    seconds: float = 30
    attempts: int = 1


@dataclass(frozen=True)
class Action:
    execute: Callable[[Node, Mapping[str, T]], Awaitable[T]]
    capability: str | None = None
    retry_safe: bool = False


class Plan:
    """A validated DAG of registered actions. Only pure/read steps can retry."""

    def __init__(
        self, nodes: list[Node], actions: dict[str, Action], *, max_nodes=32, depth=8
    ):
        self.actions = dict(actions)
        self.nodes = {n.key: n for n in nodes}
        if not 0 < len(nodes) <= max_nodes or len(self.nodes) != len(nodes):
            raise Fault("invalid_plan", 422)
        for node in nodes:
            if (
                not node.key
                or node.kind not in self.actions
                or node.seconds <= 0
                or not 1 <= node.attempts <= 3
                or len(set(node.depends_on)) != len(node.depends_on)
                or not set(node.depends_on) <= self.nodes.keys()
            ):
                raise Fault("invalid_node", 422)
            if node.attempts > 1 and not self.actions[node.kind].retry_safe:
                raise Fault("unsafe_retry", 422)
        done = set()
        for _ in range(depth):
            ready = {k for k, n in self.nodes.items() if set(n.depends_on) <= done}
            if ready <= done:
                break
            done.update(ready)
        if len(done) != len(nodes):
            raise Fault("cycle_or_depth", 422)

    async def run(
        self, actor: Principal, budget: Budget, *, parallel=4, clock=time.time
    ):
        if parallel < 1:
            raise Fault("invalid_parallelism", 422)
        completed = {}
        running = {}
        pending = dict(self.nodes)
        for n in pending.values():
            actor.check(clock(), self.actions[n.kind].capability)
            actor.check(clock(), n.capability)

        async def execute(node):
            action = self.actions[node.kind]
            deps = {name: completed[name] for name in node.depends_on}
            for attempt in range(node.attempts):
                actor.check(clock(), action.capability)
                actor.check(clock(), node.capability)
                try:
                    async with asyncio.timeout(min(node.seconds, budget.remaining())):
                        return await action.execute(node, deps)
                except TimeoutError:
                    if attempt + 1 == node.attempts:
                        raise Fault("node_timeout", 504) from None

        try:
            while pending or running:
                budget.remaining()
                for key, n in list(pending.items()):
                    if len(running) >= parallel:
                        break
                    if set(n.depends_on) <= completed.keys():
                        running[asyncio.create_task(execute(n))] = key
                        del pending[key]
                done, _ = await asyncio.wait(
                    running,
                    timeout=budget.remaining(),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if not done:
                    raise Fault("deadline", 504)
                for future in done:
                    result = future.result()
                    completed[running.pop(future)] = result
        finally:
            for future in running:
                future.cancel()
            if running:
                await asyncio.gather(*running, return_exceptions=True)
        return {key: completed[key] for key in self.nodes}


@dataclass(frozen=True)
class Tool:
    args: type[Contract]
    result: type[Contract]
    execute: Callable[[Principal, Contract], Awaitable[Contract]]
    capability: str
    seconds: float = 4
    effect: Literal["pure", "read", "metered", "workspace", "proposal"] = "read"


class Tools:
    def __init__(
        self,
        registry: dict[str, Tool],
        allow: frozenset[str],
        *,
        readonly=False,
        clock=time.time,
    ):
        self.registry = {
            k: v
            for k, v in registry.items()
            if k in allow
            and v.effect
            in (
                {"pure", "read", "metered"}
                if readonly
                else {"pure", "read", "metered", "workspace", "proposal"}
            )
        }
        self.clock = clock

    def visible(self, actor):
        actor.check(self.clock())
        return {
            k: v.args.model_json_schema()
            for k, v in self.registry.items()
            if v.capability in actor.capabilities
        }

    async def invoke(self, actor, name, args, budget):
        spec = self.registry.get(name)
        if spec is None:
            raise Fault("tool_unavailable", 403)
        actor.check(self.clock(), spec.capability)
        try:
            parsed = spec.args.model_validate(args)
        except ValidationError:
            raise Fault("invalid_arguments", 422) from None
        try:
            async with asyncio.timeout(min(spec.seconds, budget.remaining())):
                result = await spec.execute(actor, parsed)
                return spec.result.model_validate(result).data()
        except ValidationError:
            raise Fault("invalid_observation", 502) from None
        except TimeoutError:
            raise Fault("tool_timeout", 504) from None

    async def loop(self, actor, model, budget, *, rounds=3, max_calls=8):
        """The backend supplies the model adapter. Calls must be scoped and make progress."""
        observations = []
        ids = set()
        previous = set()
        for i in range(rounds + 1):
            available = self.visible(actor) if i < rounds else {}
            async with asyncio.timeout(budget.remaining()):
                result = await model(available, observations)
            calls = result.get("calls", [])
            if not calls:
                return result
            if not isinstance(calls, list) or not available or len(calls) > max_calls:
                raise Fault("tool_limit", 422)
            for call in calls:
                if (
                    not isinstance(call, dict)
                    or not isinstance(call.get("id"), str)
                    or not call["id"]
                    or call["id"] in ids
                ):
                    raise Fault("invalid_call", 422)
                ids.add(call["id"])
                if (
                    not isinstance(call.get("name"), str)
                    or call["name"] not in available
                ):
                    raise Fault("tool_unavailable", 403)
            for call in calls:
                name = call["name"]
                observed = await self.invoke(actor, name, call.get("args"), budget)
                key = fingerprint([name, call["args"], observed])
                if key in previous:
                    raise Fault("no_progress", 422)
                previous.add(key)
                observations.append({"id": call["id"], "result": observed})
        raise Fault("tool_limit", 422)
