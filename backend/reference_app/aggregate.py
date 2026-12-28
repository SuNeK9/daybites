import asyncio

from agent_core.contracts import Contract
from agent_core.execution import Action, Budget, Node, Plan
from runtime_adapters.replay import Replay


class Selection(Contract):
    items: list[str]


async def aggregate(actor, *, delay=(0.01, 0), limit=1):
    replay = Replay(
        {
            ("a", 1, "public"): {"items": ["a", "b"]},
            ("b", 1, "public"): {"items": ["b", "c"]},
        }
    )
    order = []

    async def read(node, deps):
        await asyncio.sleep(delay[0 if node.key == "a" else 1])
        value = Selection.model_validate(await replay.take(node.key, 1, "public"))
        order.append(node.key)
        return value.items

    async def union(node, deps):
        return list(dict.fromkeys([x for group in deps.values() for x in group]))

    plan = Plan(
        [
            Node("a", "read", seconds=limit),
            Node("b", "read", seconds=limit),
            Node("result", "merge", ("a", "b")),
        ],
        {"read": Action(read, "read"), "merge": Action(union)},
    )
    values = await plan.run(actor, Budget(4))
    replay.verify()
    return {
        "sources": ["a", "b"],
        "items": values["result"],
        "count": len(values["result"]),
        "order": order,
    }
