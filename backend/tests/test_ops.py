"""Tests for host-side checks run only on scratch data."""

import json
import runpy
import time
from pathlib import Path

import pytest
from test_agent import answer
from test_runtime_web import TURNS, assert_confirmed, draft, propose, query, show
from test_web import item

from daybites.infrastructure.rollout import Rollout, Settings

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


def test_atomic_flags_and_conflicts(tmp_path):
    ops = runpy.run_path(str(ROOT / "scripts/windows/runtime-flags.py"))
    path = tmp_path / "config.json"
    stop = Rollout()
    cfg = Rollout(
        runtime_assignment="allowlist", accounts=["pilot"], v2_enabled_kinds=["query"]
    )
    assert Settings(path).read() == stop
    ops["validate"](cfg, {"pilot"})
    with pytest.raises(SystemExit):
        ops["validate"](cfg, {"other"})
    with pytest.raises(SystemExit):
        ops["validate"](Rollout(runtime_assignment="v2", v2_enabled_kinds=["meal"]), {})
    data = cfg.model_dump_json().encode()
    ops["replace"](path, "missing", data)
    assert Settings(path).read() == cfg
    with pytest.raises(SystemExit):
        ops["replace"](path, "missing", b"{}")
    assert path.read_bytes() == data
    assert list(tmp_path.iterdir()) == [path]
    ops["replace"](path, ops["revision"](data), stop.model_dump_json().encode())
    assert Settings(path).read() == stop
    path.write_bytes(b'{"v2_commit_enabled":"true"}')
    assert Settings(path).read() == stop


def test_flags_stable_order_for_rollout_verification():
    ops = runpy.run_path(str(ROOT / "scripts/windows/runtime-flags.py"))
    cfg = Rollout(
        runtime_assignment="allowlist",
        accounts=["pilot-z", "pilot-a"],
        v2_enabled_kinds=["save", "query", "meal", "edit"],
        v2_commit_enabled=True,
    )
    stable = ops["payload"](cfg)
    assert stable["accounts"] == ["pilot-a", "pilot-z"]
    assert stable["v2_enabled_kinds"] == ["edit", "meal", "query", "save"]
    assert Rollout.model_validate(stable) == cfg


def test_rollback_detects_work_after_http_has_closed(writable):
    c, _, store, *_ = writable
    ops = runpy.run_path(str(ROOT / "scripts/windows/release-v2.py"))
    check = ops["check_detached_runs"]
    propose(c, draft())
    # Waiting for the person is not a detached provider call.
    check(store.path)
    with store.transaction() as db:
        db.execute("INSERT INTO agent_outbox VALUES('actor','key','task',NULL,'{}')")
    with pytest.raises(RuntimeError, match="pending sample"):
        check(store.path)
    with store.transaction() as db:
        db.execute("DELETE FROM agent_outbox")
        db.execute("UPDATE agent_runs SET payload=json_remove(payload,'$.end')")
    with pytest.raises(RuntimeError, match="unfinished run"):
        check(store.path)


def test_patch_moves_restore_all_source_trees(tmp_path, monkeypatch):
    ops = runpy.run_path(str(ROOT / "scripts/windows/release-v2.py"))
    moves = ops["moves"]
    root = tmp_path / "host"
    api, web = root / "py-cut", root / "web"
    release = root / "releases" / "patch"
    monkeypatch.setitem(moves.__globals__, "API", api)
    monkeypatch.setitem(moves.__globals__, "WEB", web)
    monkeypatch.setitem(moves.__globals__, "ROOT", root)
    assert ops["release_path"]("patch") == release
    with pytest.raises(RuntimeError, match="invalid release"):
        ops["release_path"]("../live")
    (release / "previous/api").mkdir(parents=True)
    sources = [web, *(api / name for name in ops["PACKAGES"])]
    for p in sources:
        p.mkdir(parents=True)
        (p / "stamp").write_text("before")
        candidate = release / ("web" if p == web else "api/" + p.name)
        candidate.mkdir(parents=True)
        (candidate / "stamp").write_text("after")
    changes = moves(release, patch=True)
    for src, dest in changes:
        src.rename(dest)
    assert all((p / "stamp").read_text() == "after" for p in sources)
    for src, dest in reversed(changes):
        dest.rename(src)
    assert all((p / "stamp").read_text() == "before" for p in sources)
    with pytest.raises(RuntimeError, match="already installed"):
        ops["baseline"](None)
