import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from agent_core.checkpoints import Checkpoints
from agent_core.contracts import (
    Cancel,
    Confirm,
    Display,
    Envelope,
    Fault,
    Input,
)
from agent_core.contracts import State as S
from reference_app.app import Example, actor, request
from runtime_adapters.storage import MemoryStore, SQLiteStore


@pytest.fixture(params=["memory", "sqlite"])
def case(request, tmp_path):
    store = (
        MemoryStore()
        if request.param == "memory"
        else SQLiteStore.isolated(tmp_path / "ref.db")
    )
    times = [1000]
    app = Example(store, clock=lambda: times[0])
    who = actor()
    app.seed(who)
    return app, who, times


def command(app, who, v, rid="q1", activate=False):
    d = Display.model_validate(v.result["proposal"])
    pid = app.rt.present(who, v.id, d, activate=activate)
    return Confirm(**d.data(), request_id=rid, presentation_id=pid)


def test_k02_extension(case):
    a, u, _ = case
    t = a.run(
        u,
        Input(
            clientTurnId="it",
            conversationId="c",
            event=Envelope(
                pack="text", kind="capitalize", version="1", body={"text": "hello"}
            ),
        ),
    )
    assert t.result == {"kind": "answer", "display": {"text": "HELLO"}}
    assert not t.actions


def test_k07_authorization(case):
    a, u, ts = case
    t = a.run(u, request())
    for x in (actor("other"), u.model_copy(update={"expires": ts[0] - 1})):
        with pytest.raises(Fault):
            a.rt.lookup(x, t.id)
    cmd = command(a, u, t)
    for x in (
        actor("other"),
        actor(session="second"),
        u.model_copy(update={"capabilities": frozenset()}),
    ):
        with pytest.raises(Fault):
            a.confirm(x, t.id, cmd)
    with pytest.raises(Fault):
        a.confirm(u, t.id, cmd.model_copy(update={"digest": "bad"}))
    ts[0] += 1801
    with pytest.raises(Fault, match="presentation_required"):
        a.confirm(u, t.id, cmd)
    assert a.fetch(u)["version"] == 7
    ts[0] += 90000
    with pytest.raises(Fault, match="expired"):
        a.rt.lookup(u, t.id)
    with a.rt.store.transaction() as tx:
        tx.purge(ts[0])
        assert tx.read("tasks", u.owner, t.id) is None


def test_k08_concurrent_accept_and_reserve(case):
    a, u, _ = case
    charges, attempts = [], []
    for i in range(20):
        item = request(str(i))
        with ThreadPoolExecutor(2) as p:
            runs = list(p.map(lambda _, item=item: a.rt.accept(u, item), range(2)))
        assert runs[0].task.id == runs[1].task.id
        assert sum(r.fresh for r in runs) == 1
        t = a.rt.start(u, runs[0].task)
        with ThreadPoolExecutor(2) as p:
            assert (
                sum(
                    p.map(
                        lambda _, t=t: a.rt.reserve(
                            u,
                            t,
                            lambda tx: charges.append(1),
                            on_attempt=lambda tx, first: attempts.append(first),
                        ),
                        range(2),
                    )
                )
                == 1
            )
        with pytest.raises(Fault, match="idempotency_conflict"):
            a.rt.accept(u, request(str(i), target="R2", title="X"))
    assert len(charges) == sum(attempts) == 20
    assert len(attempts) == 40


def test_k09_process_restart(tmp_path):
    db = tmp_path / "data.db"

    def run(action):
        raw = subprocess.check_output(
            [sys.executable, "-B", "-m", "reference_app", str(db), action]
        )
        return json.loads(raw)

    p = run("prepare")
    assert p["status"] == "awaiting_confirmation"
    assert run("prepare") == p
    one = run("confirm")
    assert one["status"] == "completed" and one == run("confirm")
    assert run("read") == {"id": "R1", "title": "B", "version": 8}


def test_k09_clarification(case):
    a, u, _ = case
    t = a.run(u, request(title="B"))
    assert t.status == S.WAITING
    b = Example(a.rt.store, clock=a.rt.clock)
    assert b.rt.active(u, "inbox") == [t]
    updated = b.run(u, request("reply", task=t, title="B", target="R2"))
    assert updated.id == t.id and updated.version > t.version
    _, events = b.rt.lookup(u, t.id, after=t.version)
    assert (
        events[0]["sequence"] == t.version + 1
        and events[-1]["sequence"] == updated.version
    )
    assert b.confirm(u, t.id, command(b, u, updated)).status == S.COMPLETED
    assert b.fetch(u, "R1")["version"] == 7 and b.fetch(u, "R2")["version"] == 8


def test_k10_changed_target(case):
    a, u, _ = case
    t = a.run(u, request())
    cmd = command(a, u, t)
    with a.rt.store.transaction() as tx:
        tx.put("evidence", u.owner, "R1", {"id": "R1", "version": 8, "title": "other"})
    with pytest.raises(Fault, match="resource_changed"):
        a.confirm(u, t.id, cmd)
    assert a.rt.lookup(u, t.id)[0].status == S.CONFLICT
    assert a.fetch(u)["title"] == "other"


def test_k11_two_clients_lost_response(case):
    a, u, _ = case
    b = actor(session="b")
    for i in range(20):
        t = a.run(u, request(str(i), target="R1", title=str(i)))
        pairs = [
            (u, command(a, u, t, "a" + str(i))),
            (b, command(a, b, t, "b" + str(i))),
        ]
        if i % 2:
            pairs.reverse()
        with ThreadPoolExecutor(2) as p:
            results = list(
                p.map(lambda pair, t=t: a.confirm(pair[0], t.id, pair[1]), pairs)
            )
        assert results[0] == results[1] and a.fetch(u)["version"] == 8 + i
        for user, cmd in pairs:
            assert a.rt.receipt(user, cmd.request_id) == results[0].result
            assert a.confirm(user, t.id, cmd) == results[0]
        with pytest.raises(Fault, match="idempotency_conflict"):
            a.confirm(u, t.id, pairs[0][1].model_copy(update={"revision": 77}))
        with a.rt.store.transaction() as tx:
            assert len(list(tx.rows("receipts", u.owner, t.id))) == 1


def test_k12_atomic(case):
    a, u, _ = case
    t = a.run(u, request())
    cmd = command(a, u, t)

    def fail(*args):
        raise RuntimeError("injected")

    def half(*args):
        a.write(*args)
        fail()

    with pytest.raises(RuntimeError):
        a.rt.confirm(u, t.id, cmd, half)
    with pytest.raises(RuntimeError):
        a.confirm(u, t.id, cmd, on_commit=fail)
    assert a.fetch(u)["version"] == 7
    assert a.rt.lookup(u, t.id)[0].status == S.AWAITING
    with pytest.raises(Fault, match="missing_receipt"):
        a.rt.receipt(u, cmd.request_id)
    assert a.confirm(u, t.id, cmd).status == S.COMPLETED


def test_k13_stale_and_cancel(case):
    a, u, _ = case
    t = a.run(u, request())
    cmd = command(a, u, t)
    a.run(u, request("other"))
    with pytest.raises(Fault, match="presentation_required"):
        a.confirm(u, t.id, cmd)
    v = a.run(u, request("adjust", task=t, title="C", target="R1"))
    with pytest.raises(Fault, match="stale_task"):
        a.confirm(u, t.id, cmd)
    assert v.result["proposal"]["revision"] == 2
    cmd = command(a, u, v)
    cancel = Cancel(request_id="cc", expected_version=v.version)
    assert a.rt.cancel(u, t.id, cancel) == a.rt.cancel(u, t.id, cancel)
    with pytest.raises(Fault):
        a.confirm(u, t.id, cmd)
    assert a.fetch(u)["version"] == 7


def test_k13_race(case):
    a, u, _ = case
    writes = 0
    for i in range(20):
        t = a.run(u, request(str(i), title=str(i), target="R1"))
        c = command(a, u, t, "c" + str(i))
        actions = [
            lambda t=t, i=i: a.rt.cancel(
                u, t.id, Cancel(request_id="q" + str(i), expected_version=t.version)
            ),
            lambda t=t, c=c: a.confirm(u, t.id, c),
        ]
        if i % 2:
            actions.reverse()

        def call(action):
            try:
                return action().status
            except Fault:
                return "rejected"

        with ThreadPoolExecutor(2) as p:
            states = list(p.map(call, actions))
        assert states.count("rejected") == 1
        writes += states.count(S.COMPLETED)
        assert a.fetch(u)["version"] == 7 + writes


def test_k13_lease(case):
    a, u, ts = case
    t = a.rt.start(u, a.rt.accept(u, request()).task)
    cp = Checkpoints(a.rt)
    first = cp.claim(u, t, "read", {"v": 1})
    with pytest.raises(Fault, match="already_running"):
        cp.claim(u, t, "read", {"v": 1})
    ts[0] += 80
    second = cp.claim(u, t, "read", {"v": 1})
    with pytest.raises(Fault, match="lease_lost"):
        cp.complete(u, t, first, {"bad": 1})
    cp.complete(u, t, second, {"ok": 1})
    assert cp.claim(u, t, "read", {"v": 1}).cached == {"ok": 1}
    with pytest.raises(Fault, match="input_changed"):
        cp.claim(u, t, "read", {"v": 2})
    paid = cp.claim(u, t, "call", {}, paid=True)
    ts[0] += 80
    with pytest.raises(Fault, match="external_result_unknown"):
        cp.claim(u, t, "call", {}, paid=True)
    a.rt.cancel(u, t.id, Cancel(request_id="cancel", expected_version=t.version))
    with pytest.raises(Fault):
        cp.complete(u, t, paid, {})


def test_k17_wrong_contract(case):
    a, u, _ = case
    x = request()
    with pytest.raises(Fault, match="unsupported_contract"):
        a.run(
            u,
            x.model_copy(
                update={"event": x.event.model_copy(update={"version": "99"})}
            ),
        )
    assert not a.rt.active(u, "inbox")


def test_park_invalidates_old_proof_but_does_not_cancel(case):
    a, u, _ = case
    t = a.run(u, request())
    before = command(a, u, t)
    assert a.rt.park(u, t.id, t.version, "pause").status == S.AWAITING
    with pytest.raises(Fault, match="presentation_required"):
        a.confirm(u, t.id, before)
    with pytest.raises(Fault, match="focus_changed"):
        command(a, u, t)
    after = command(a, u, t, "new", activate=True)
    a.rt.park(u, t.id, t.version, "pause")
    with pytest.raises(Fault, match="presentation_required"):
        a.confirm(u, t.id, before)
    a.confirm(u, t.id, after)
    assert a.fetch(u)["version"] == 8
