"""Draft references are never ledger permissions. Retry only malformed draft output."""

import json

import pytest
from test_agent import FOOD, answer, call
from test_policies import display, send
from test_routing import POLICY
from test_runtime_web import draft, propose
from test_web import LEDGER, item


@pytest.fixture
def pending(writable):
    c, _, store, queue, flags, calls = writable
    flags["v2_policy_version"] = POLICY
    start = propose(c, draft(item(), item("盐水鸭", amount=115), meal="dinner"))
    return c, start, queue, calls, store


def replacement(**intent):
    return answer(
        [FOOD, {**FOOD, "name": "烧鸭腿", "amount": 115}],
        intent={"kind": "draft", **intent},
    )


def stats(store, task):
    with store.connection() as db:
        return json.loads(
            db.execute(
                "select payload from agent_runs where key=?", (task["turnId"],)
            ).fetchone()[0]
        )["context"]


def check_draft(c, t):
    d = display(t)
    assert d["operation"] == "save" and d["meal"] == "dinner"
    assert [(f["name"], f["amount"]) for f in d["foods"]] == [
        ("米饭", 100),
        ("烧鸭腿", 115),
    ]
    assert not c.get(LEDGER).json()["entries"]


@pytest.mark.parametrize("target", ["盐水鸭", ["草稿第2项"], "r1"])
def test_draft_reference_is_not_a_row(pending, target):
    c, start, q, calls, store = pending
    q.append([replacement(target=target)])
    t = send(c, "这不是盐水鸭，是烧鸭腿", start)
    check_draft(c, t)
    assert stats(store, t)["draftTargetIgnored"] == 1
    assert [s for s, *_ in calls].count("meal") == 1


def test_retry_format_once_without_tools(pending):
    c, start, q, calls, store = pending
    q.append([answer([{**FOOD, "amount": "PRIVATE"}]), replacement()])
    t = send(c, "这不是盐水鸭，是烧鸭腿", start)
    check_draft(c, t)
    info = stats(store, t)
    assert info["invalidField"] == "foods.0.amount" and info["draftRetryValid"] == 1
    assert "PRIVATE" not in str(info) and "PRIVATE" not in str(calls[1])
    assert not calls[1][2] and "foods.0.amount" in str(calls[1][1][-1])


@pytest.mark.parametrize(
    "second",
    [
        answer([], "clear"),
        answer([], "revise", rows=[1]),
        call(),
        answer([{**FOOD, "amount": -1}]),
    ],
)
def test_bad_retry_holds_draft_then_accepts_correction(pending, second):
    c, start, q, calls, store = pending
    q.append([answer([{**FOOD, "amount": -1}]), second])
    t = send(c, "这是烧鸭腿", start)
    assert len(calls) == 2
    assert "没能核对" in display(t)["reply"] and "还是已入账" not in display(t)["reply"]
    assert display(t)["heldDraft"]["foods"][1]["name"] == "盐水鸭"
    assert stats(store, t)["denial"] == "invalid_candidate"
    q.append([replacement(target="盐水鸭")])
    check_draft(c, send(c, "调整草稿，盐水鸭改成烧鸭腿", t))


def test_invalid_ledger_target_is_never_normalized(writable):
    c, _, store, q, flags, calls = writable
    flags["v2_policy_version"] = POLICY
    q.append(
        [answer([], "revise", intent={"kind": "revise_record", "target": "盐水鸭"})]
    )
    t = send(c, "盐水鸭认错了，是烧鸭腿")
    assert stats(store, t)["denial"] == "invalid_candidate"
    assert len(calls) == 1 and not display(t).get("operation")
    assert not c.get(LEDGER).json()["entries"]


def test_explicit_draft_choice_never_authorizes_ledger_edit(pending):
    from test_web import save

    c, start, q, calls, _ = pending
    c.post(LEDGER, json=save(item("盐水鸭", amount=150))).raise_for_status()
    before = c.get(LEDGER).json()["entries"]
    question = send(c, "盐水鸭改成烧鸭腿", start)
    assert "还是已入账" in display(question)["reply"] and not calls
    q.append([answer([], "revise", rows=[1], revision={"op": "delete"})])
    held = send(c, "调整草稿", question)
    assert "还是已入账" not in display(held)["reply"]
    assert display(held)["heldDraft"]["foods"][1]["name"] == "盐水鸭"
    q.append([replacement(target="草稿第2项")])
    corrected = send(c, "草稿里盐水鸭改成烧鸭腿", held)
    assert display(corrected)["operation"] == "save"
    assert display(corrected)["foods"][1]["name"] == "烧鸭腿"
    assert c.get(LEDGER).json()["entries"] == before
