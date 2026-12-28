import ast
import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import Field

from agent_core.context import Part, select
from agent_core.contracts import Contract, Fault
from agent_core.execution import Action, Budget, Node, Plan, Tool, Tools
from agent_core.gateway import Gateway, Usage
from reference_app.aggregate import aggregate
from reference_app.app import actor, request
from reference_app.http import create_app
from runtime_adapters.replay import Replay


class X(Contract):
    value: int = Field(strict=True)


def test_k01_dependencies():
    core = Path(__file__).resolve().parents[2] / "agent_core"
    import sys

    for path in core.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
            modules = []
            if isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            if isinstance(node, ast.ImportFrom) and not node.level:
                modules = [node.module]
            for name in modules:
                root = name.split(".")[0]
                assert root not in {
                    "sqlite3",
                    "urllib",
                    "http",
                    "socket",
                    "subprocess",
                    "os",
                    "importlib",
                }
                assert root in set(sys.stdlib_module_names) | {"pydantic", "agent_core"}


def test_k03_read():
    for delay in ((0.02, 0), (0, 0.02)):
        r = asyncio.run(aggregate(actor(), delay=delay))
        assert r["items"] == ["a", "b", "c"] and r["count"] == 3
        assert r["order"][0] == ("b" if delay[0] else "a")


def test_k04_timeout():
    with pytest.raises(Fault, match="node_timeout"):
        asyncio.run(aggregate(actor(), delay=(0, 0.2), limit=0.03))


def test_k05_bad_plan():
    calls = []

    async def handle(node, dep):
        calls.append(node)

    actions = {"read": Action(handle, "read")}
    for nodes in (
        [Node("a", "read", ("a",))],
        [Node("a", "read"), Node("a", "read")],
        [Node("a", "unknown")],
        [Node("a", "read", ("b",))],
        [Node("a", "read", attempts=2)],
    ):
        with pytest.raises(Fault):
            Plan(nodes, actions)
    with pytest.raises(Fault, match="forbidden"):
        asyncio.run(
            Plan([Node("a", "read")], actions).run(
                actor().model_copy(update={"capabilities": frozenset()}), Budget(5)
            )
        )
    assert not calls


def test_k05_tools():
    seen = []

    async def call(a, body):
        seen.append(body)
        return X(value=body.value + 1)

    registry = {
        "read": Tool(X, X, call, "read"),
        "propose": Tool(X, X, call, "propose", effect="proposal"),
    }
    t = Tools(registry, frozenset(registry), readonly=True)
    assert t.visible(actor()).keys() == {"read"}
    for name, body in [
        ("propose", {"value": 1}),
        ("read", {"owner": "x", "value": 2}),
        ("read", {"value": "5"}),
    ]:
        with pytest.raises(Fault):
            asyncio.run(t.invoke(actor(), name, body, Budget(2)))
    assert not seen
    assert asyncio.run(t.invoke(actor(), "read", {"value": 1}, Budget(2))) == {
        "value": 2
    }


def test_k06_limits():
    seen = []

    async def call(a, body):
        return body

    t = Tools({"x": Tool(X, X, call, "read")}, frozenset(["x"]))

    async def model(tools, observations):
        seen.append(tools)
        return {"calls": [{"id": str(len(seen)), "name": "x", "args": {"value": 2}}]}

    with pytest.raises(Fault, match="no_progress"):
        asyncio.run(t.loop(actor(), model, Budget(3)))
    assert len(seen) == 2
    with pytest.raises(Fault, match="tool_limit"):
        asyncio.run(t.loop(actor(), model, Budget(3), rounds=1))
    assert seen[-1] == {}
    budget = Budget(1, calls=1, tokens=50)
    budget.reserve(20)
    with pytest.raises(Fault, match="budget_exhausted"):
        budget.reserve(1)
    with pytest.raises(Fault, match="deadline"):
        Budget(0).reserve(1)


def test_k07_filter_before_selection():
    a = actor()
    parts = [
        Part("x", "someone", "log", "private", version=3),
        Part("x", a.owner, "log", "old"),
        Part("x", a.owner, "log", "new", version=1, required=True),
        Part("z", a.owner, "log", "gone", expires=100),
        Part("i", a.owner, "log", "other", scope="sessionB"),
        Part("m", a.owner, "log", "authority", capability="admin"),
        Part("k", a.owner, "log", "extra"),
    ]
    r = select(a, parts, now=100, capacity=6)
    assert [p.text for p in r.selected] == ["new"] and r.units == 3
    with pytest.raises(Fault, match="context_limit"):
        select(a, parts, now=100, capacity=2)


def test_k14_k16_safe_telemetry():
    events = []

    async def bad():
        raise RuntimeError("private credential in exception")

    async def good():
        return {"private": "sample"}

    gateway = Gateway(Budget(3), {"model"}, observer=events.append)
    with pytest.raises(RuntimeError):
        asyncio.run(gateway.call("model", 20, bad, lambda _: Usage()))
    asyncio.run(gateway.call("model", 20, good, lambda _: Usage()))
    asyncio.run(gateway.call("model", 20, good, lambda _: Usage(8, 2, 3)))
    with pytest.raises(Fault, match="unknown_stage"):
        asyncio.run(gateway.call("private", 10, good, lambda _: Usage()))
    assert "private" not in str(events) and len(events) == 3
    assert gateway.budget.missing == 2 and events[-1]["incoming"] == 8
    assert gateway.budget.tokens == 96000 - 50


def test_k15_replay():
    replay = Replay({("branch", 1, "abc"): {"value": 4}})
    with pytest.raises(Fault, match="unexpected_replay"):
        asyncio.run(replay.take("branch", 2, "abc"))
    assert asyncio.run(replay.take("branch", 1, "abc")) == {"value": 4}
    replay.verify()


def test_k18_http():
    with TestClient(create_app()) as client:
        assert client.get("/reference/aggregate").json()["count"] == 3
        x = request().data()
        assert client.post("/api/v2/turns", json={**x, "extra": 1}).status_code == 422
        body = client.post("/api/v2/turns", json=x).raise_for_status().json()
        url = "/api/v2/tasks/" + body["taskId"]
        assert client.get("/api/v2/turns/by-client/t1").json() == body
        assert client.get(url).json()["events"][-1]["sequence"] == body["version"]
        assert client.get("/api/v2/tasks?conversationId=inbox").json()["tasks"] == [
            body
        ]
        proposal = body["result"]["proposal"]
        p = client.post(url + "/presented", json=proposal).raise_for_status().json()
        cmd = {**proposal, **p, "requestId": "q"}
        assert (
            client.post(url + "/confirm", json={**cmd, "command": {}}).status_code
            == 422
        )
        r = client.post(url + "/confirm", json=cmd).raise_for_status().json()
        assert client.get("/api/v2/receipts/q").json() == r["result"]
        assert client.post(url + "/confirm", json=cmd).json() == r
        assert client.get("/api/v2/tasks?conversationId=inbox").json()["tasks"] == []


def test_verifier_cannot_waive_guard():
    from agent_core.verification import CandidateError, verify

    calls = []

    async def fix(reason):
        calls.append(reason)
        return {"value": 2}

    def guard(item):
        if item.value == 2:
            raise Fault("forbidden", 403)
        if item.value < 0:
            raise CandidateError()

    with pytest.raises(Fault, match="forbidden"):
        asyncio.run(verify(X, {"value": -1}, [guard], budget=Budget(2), repair=fix))
    assert calls == ["invalid_candidate"]
    assert asyncio.run(verify(X, {}, [], budget=Budget(2), repair=fix)).value == 2
    assert calls[-1] == "invalid_shape"


def test_trace_parallel_scopes_are_bounded_and_content_free():
    from agent_core.telemetry import Trace

    trace = Trace({"root", "worker", "read"}, capacity=6)

    async def child(delay):
        with trace.span("worker"):
            await asyncio.sleep(delay)
            with trace.span("read"):
                await asyncio.sleep(0)

    async def run():
        with trace.span("root"):
            await asyncio.gather(child(0.01), child(0))
        with (
            pytest.raises(ValueError, match="secret"),
            trace.span("arbitrary private name"),
        ):
            raise ValueError("secret")
        with trace.span("read"):
            pass

    asyncio.run(run())
    data = trace.snapshot()
    assert data["omitted"] == 1
    assert "secret" not in str(data) and "private" not in str(data)
    assert [e["parent"] for e in data["timeline"]] == [0, 1, 1, 3, 2, 0]
    assert data["timeline"][-1]["status"] == "failed"
