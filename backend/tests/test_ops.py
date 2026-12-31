"""Tests for host-side checks run only on scratch data."""

import json
import runpy
import time
from pathlib import Path

import pytest
from test_agent import answer
from test_runtime_web import TURNS, assert_confirmed, draft, propose, query, show
from test_web import item

ROOT = Path(__file__).resolve().parents[2]
summary = runpy.run_path(str(ROOT / "evals/daybites/observe.py"))["summary"]


def test_report_uses_the_owner_and_turn_and_omits_user_data(writable):
    c, _, store, queue, flags, _ = writable
    name = "SYNTHETIC_PRIVATE"
    record = propose(c, draft(item(name)))
    request = show(c, record)
    assert_confirmed(c, record, request)
    assert_confirmed(c, record, request)
    flags["v2_policy_version"] = "v2.continuity"
    result = answer([], action="keep", reply=name)
    result["usage"] = {
        "prompt_tokens": 125,
        "completion_tokens": 43,
        "prompt_cache_hit_tokens": 10,
    }
    queue.append([result])
    t = c.post(TURNS, data=query(text="我的每日目标是多少？")).raise_for_status().json()
    with store.transaction() as db:
        wrong = db.execute(
            "select owner from accounts where owner not in (select owner from agent_runs)"
        ).fetchone()[0]
        db.execute(
            "INSERT INTO turns(owner,id,nonce,digest,day,window_day,result,status) "
            "SELECT ?,id,nonce,digest,day,window_day,'{}',status FROM turns WHERE id=?",
            (wrong, t["turnId"]),
        )
        db.execute(
            "INSERT INTO usage VALUES(?,?,?,1100,20,90,1)", (wrong, t["turnId"], "meal")
        )
    data = summary(store.path)
    assert data["taskStates"] == {"completed": 2}
    assert data["receipts"] == 1 and not data["outbox"]
    p = data["byPolicy"]
    assert p["parity"]["counts"]["committed"] == 1
    assert p["parity"]["counts"]["commitWithoutReceipt"] == 0
    a = p["v2.continuity"]["counts"]
    assert a["attempts"] == a["reserved"] == 1
    assert a["incoming"] == 125 and a["outgoing"] == 43 and a["cached"] == 10
    assert a["unknown_usage"] == a["reservationMismatch"] == 0
    assert p["v2.continuity"]["durationMs"]["p95"] is None
    assert all(
        value not in json.dumps(data)
        for value in (name, wrong, t["turnId"], request["requestId"])
    )
    expired = summary(store.path, now=time.time() + 90000)
    assert (
        not expired["byPolicy"]
        and not expired["receipts"]
        and not expired["taskStates"]
    )


def test_report_does_not_echo_unknown_labels_or_mutate(writable):
    c, _, store, *_ = writable
    propose(c, draft())
    with store.transaction() as db:
        db.execute(
            "UPDATE agent_runs SET payload=json_set(payload, '$.policy', 'private', '$.status','other_private')"
        )
        db.execute(
            "UPDATE agent_tasks SET payload=json_set(payload, '$.state','private')"
        )
    data = summary(store.path)
    assert "private" not in json.dumps(data)
    assert data["byPolicy"]["other"]["outcomes"] == {"other": 1}
    assert summary(store.path) == data
    with pytest.raises(FileNotFoundError):
        summary(store.path.with_suffix(".absent"))
