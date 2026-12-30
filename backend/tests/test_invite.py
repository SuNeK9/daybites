"""Test the operator script against disposable data and the real session endpoint."""

import ast
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from daybites.infrastructure.exports import publish
from daybites.web.app import create_app
from daybites.web.production import profiles
from daybites.web.storage import Sandbox, provision, setup
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from runtime_adapters.storage import SQLiteStore
from test_web import LEDGER, item, save

path = Path(__file__).resolve().parents[2] / "scripts" / "invite.py"
spec = importlib.util.spec_from_file_location("invite", path)
invite = importlib.util.module_from_spec(spec)
spec.loader.exec_module(invite)
ORIGIN = "https://testserver"
OLD = "a" * 32


@pytest.fixture
def site(tmp_path, monkeypatch):
    folder = tmp_path / "data/py-live"
    store = Sandbox(folder, production=True)
    setup(store)
    (folder / "verified").touch()
    config = tmp_path / "config/production.env"
    config.parent.mkdir()
    codes = {"本人": "0" * 11, "old": OLD}
    config.write_bytes(
        (
            f"DAYBITES_OWNER_SESSION_KEY={'e' * 64}\r\n"
            f"DAYBITES_PUBLIC_ORIGIN={ORIGIN}\r\n"
            f"DAYBITES_INVITES='{json.dumps(codes, ensure_ascii=False)}' # accounts\r\n"
            "DAYBITES_AI_DAILY_LIMIT=17\r\n"
            "DAYBITES_AI_UNLIMITED_ACCOUNT=invite:reserved\r\n"
            "UNRELATED='unchanged #1'\r\n"
        ).encode()
    )
    for key, value in dotenv_values(config, interpolate=False).items():
        monkeypatch.setenv(key, value)
    profiles(store)
    return tmp_path, store, config


def client(store):
    return TestClient(create_app(store), base_url=ORIGIN, headers={"origin": ORIGIN})


def login(c, code):
    response = c.post("/api/session", json={"code": code})
    response.raise_for_status()
    return response.json()["account"]


def test_login_and_restart(site, monkeypatch):
    root, store, config = site
    before = config.read_bytes()
    original = os.environ[invite.INVITES]
    with client(store) as old, client(store) as new:
        assert login(old, OLD)["name"] == "old"
        code = invite.issue(root, "小明")
        # The running API still has its old env until its next restart.
        monkeypatch.setenv(invite.INVITES, original)
        account = login(new, code)
        assert account["name"] == "小明" and account["quota"]["total"] == 17
        assert new.get("/api/dataset").status_code == 403
        assert old.get("/api/session").json()["account"]["name"] == "old"
        after = config.read_bytes()
        assert after.split(b" # accounts")[1] == before.split(b" # accounts")[1]
        new_mapping = dotenv_values(config, interpolate=False)[invite.INVITES]
        assert json.loads(new_mapping) == {**json.loads(original), "小明": code}
        monkeypatch.setenv(invite.INVITES, new_mapping)
        profiles(store)
        assert old.get("/api/session").json()["account"]["name"] == "old"
        assert new.get("/api/session").json()["account"]["name"] == "小明"
    with client(store) as fresh:
        assert login(fresh, code)["name"] == "小明"
        assert login(fresh, OLD)["name"] == "old"


def test_check_and_refusals_do_not_change_accounts(site):
    root, store, config = site
    provision(store, "disabled")
    profiles(store)
    before = config.read_bytes(), store.path.read_bytes()
    assert invite.issue(root, "小明", dry_run=True) is None
    for bad in [
        "  ",
        "本人",
        "reserved",
        "old",
        "disabled",
        "A\nB",
        "bad;cmd",
        "x" * 101,
    ]:
        with pytest.raises(invite.Refused):
            invite.issue(root, bad)
    assert before == (config.read_bytes(), store.path.read_bytes())


def test_refuse_malformed_existing_state(site):
    root, store, config = site
    before = config.read_bytes()
    for damaged in [
        before.replace(b"e" * 64, b"d" * 64),
        before + b"DAYBITES_INVITES='{}'\n",
        before.replace(b'"old":', b'"old":"duplicate","old":'),
    ]:
        config.write_bytes(damaged)
        with pytest.raises(invite.Refused):
            invite.issue(root, "new")
        assert config.read_bytes() == damaged
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM profiles").fetchone()[0] == 2


@pytest.mark.parametrize("deleting", [False, True])
def test_rollback_when_sql_commit_fails(site, monkeypatch, deleting):
    root, store, config = site
    if deleting:
        token = invite.preview_delete(root, "old")["token"]
    before = config.read_bytes()
    connect = sqlite3.connect
    attempted = False

    class BrokenCommit(sqlite3.Connection):
        def commit(self):
            nonlocal attempted
            attempted = True
            raise sqlite3.OperationalError("synthetic failure")

    with monkeypatch.context() as m:
        m.setattr(
            sqlite3, "connect", lambda *a, **kw: connect(*a, factory=BrokenCommit, **kw)
        )
        with pytest.raises((sqlite3.OperationalError, invite.Refused)):
            if deleting:
                invite.delete_account(root, "old", token)
            else:
                invite.issue(root, "new")
    assert attempted
    assert config.read_bytes() == before
    assert list(config.parent.iterdir()) == [config]
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM accounts").fetchone()[0] == 2
    with client(store) as c:
        assert login(c, OLD)["name"] == "old"


def test_delete_with_ledger_sessions_and_related_records(site, monkeypatch):
    root, store, config = site
    code = invite.issue(root, "old2")
    running = dotenv_values(config, interpolate=False)[invite.INVITES]
    with client(store) as target, client(store) as other:
        login(target, OLD)
        login(other, code)
        target.post(LEDGER, json=save(item("面包"))).raise_for_status()
        other.post(LEDGER, json=save(item("大米"))).raise_for_status()
        runtime = SQLiteStore(store.transaction)
        runtime.install()
        with store.transaction() as db:
            owners = dict(db.execute("SELECT name,owner FROM profiles"))
            # Reuse the same turn ID to catch deletion by turn ID alone.
            for name in ("old", "old2"):
                owner = owners[name]
                db.execute(
                    "INSERT INTO turns(owner,id,nonce,digest,day,window_day,result,status) "
                    "VALUES(?, 'turn','nonce','hash','day','day','{}','done')",
                    (owner,),
                )
                db.execute(
                    "INSERT INTO usage VALUES(?, 'turn','stage',1,0,1,0)", (owner,)
                )
                db.execute("INSERT INTO samples VALUES(?, 'turn','[]',NULL)", (owner,))
                db.execute("INSERT INTO feedback VALUES(?, 'id','sample')", (owner,))
        with runtime.transaction() as tx:
            for name in ("old", "old2"):
                tx.put("events", owners[name], "event", {"test": True})

        before = config.read_bytes(), store.path.read_bytes()
        preview = invite.preview_delete(root, "old")
        assert preview["entries"] == preview["sessions"] == 1
        assert OLD not in json.dumps(preview)
        assert before == (config.read_bytes(), store.path.read_bytes())
        invite.delete_account(root, "old", preview["token"])
        monkeypatch.setenv(invite.INVITES, running)
        assert target.get("/api/session").json()["account"] is None
        assert target.get(LEDGER).status_code == 401
        assert target.post("/api/session", json={"code": OLD}).status_code == 401
        assert other.get(LEDGER).json()["entries"][0]["name"] == "大米"

        remaining = dotenv_values(config, interpolate=False)[invite.INVITES]
        assert json.loads(remaining) == {"本人": "0" * 11, "old2": code}
        monkeypatch.setenv(invite.INVITES, remaining)
        profiles(store)
        assert other.get("/api/session").json()["account"]["name"] == "old2"
        with store.connection() as db:
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            assert not db.execute("SELECT 1 FROM profiles WHERE name='old'").fetchone()
            for table in (
                "accounts",
                "profiles",
                "sessions",
                "mutations",
                "turns",
                "usage",
                "samples",
                "feedback",
                "agent_events",
            ):
                rows = {r[0] for r in db.execute(f"SELECT owner FROM {table}")}
                assert owners["old"] not in rows and owners["old2"] in rows, table


def test_delete_rejects_privileged_missing_and_wrong_target(site, monkeypatch):
    root, store, config = site
    config.write_bytes(
        config.read_bytes().replace(
            b'"old":', b'"reserved":"' + b"r" * 32 + b'", "old":'
        )
    )
    monkeypatch.setenv(
        invite.INVITES, dotenv_values(config, interpolate=False)[invite.INVITES]
    )
    profiles(store)
    invite.issue(root, "old2")
    token = invite.preview_delete(root, "old")["token"]
    before = config.read_bytes(), store.path.read_bytes()
    for name in ("本人", "reserved", "missing", "ol", "OLD"):
        with pytest.raises(invite.Refused):
            invite.preview_delete(root, name)
    for name in ("本人", "reserved", "missing", "old2"):
        with pytest.raises(invite.Refused):
            invite.delete_account(root, name, token)
    assert before == (config.read_bytes(), store.path.read_bytes())


def test_delete_rejects_stale_preview_for_recreated_account(site):
    root, store, config = site
    token = invite.preview_delete(root, "old")["token"]
    invite.delete_account(root, "old", token)
    new_code = invite.issue(root, "old")
    before = config.read_bytes(), store.path.read_bytes()
    with pytest.raises(invite.Refused):
        invite.delete_account(root, "old", token)
    assert before == (config.read_bytes(), store.path.read_bytes())
    with client(store) as c:
        assert login(c, new_code)["name"] == "old"


def test_block_busy_and_changed_target(site):
    root, store, config = site
    runtime = SQLiteStore(store.transaction)
    runtime.install()
    token = invite.preview_delete(root, "old")["token"]
    with store.transaction() as db:
        owner = db.execute("SELECT owner FROM profiles WHERE name='old'").fetchone()[0]
        db.execute("INSERT INTO feedback VALUES(?, 'id','sample')", (owner,))
    with pytest.raises(invite.Refused, match="变化"):
        invite.delete_account(root, "old", token)
    with runtime.transaction() as tx:
        tx.put("tasks", owner, "t", {"state": "executing"})
    before = config.read_bytes(), store.path.read_bytes()
    with pytest.raises(invite.Refused, match="仍在处理"):
        invite.preview_delete(root, "old")
    assert before == (config.read_bytes(), store.path.read_bytes())


def test_cleanup_export_preserves_others_in_same_file(site):
    root, store, config = site
    dataset = root / "dataset"
    dataset.mkdir()
    store.export = dataset / "python-py-live"
    config.write_bytes(
        config.read_bytes() + f"DAYBITES_DATASET_DIR={dataset.as_posix()}\n".encode()
    )
    invite.issue(root, "other")
    ids = [str(uuid4()), str(uuid4())]
    with store.transaction() as db:
        db.execute(
            "CREATE TABLE legacy_sample_refs(id TEXT PRIMARY KEY,version TEXT,at TEXT)"
        )
        for user, sid in zip(("old", "other"), ids, strict=True):
            owner = db.execute(
                "SELECT owner FROM profiles WHERE name=?", (user,)
            ).fetchone()[0]
            db.execute("UPDATE accounts SET epoch=? WHERE owner=?", (sid, owner))
            data = {"entries": [item(id="entry", day="2026-10-01", meal="lunch")]}
            db.execute(
                "UPDATE profiles SET data=? WHERE owner=?", (json.dumps(data), owner)
            )
            record = {
                "ids": ["entry"],
                "images": [{}],
                "corrected": False,
                "original": "",
                "corrections": [],
                "manual": [],
                "model": "test",
            }
            db.execute(
                "INSERT INTO contributions VALUES(?,?,?,?)",
                (owner, sid, sid, json.dumps(record)),
            )
            db.execute(
                "INSERT INTO sample_images VALUES(?,?,0,?,NULL)", (owner, sid, b"image")
            )
            db.execute("INSERT INTO reviews VALUES(?,'v1','ok')", (sid,))
            db.execute("INSERT INTO legacy_sample_refs VALUES(?,'v1','today')", (sid,))
    publish(store)
    annotations = next(store.export.rglob("*.jsonl"))
    assert len(annotations.read_text().splitlines()) == 2
    info = invite.preview_delete(root, "old")
    assert info["samples"] == 1
    invite.delete_account(root, "old", info["token"])
    assert json.loads(annotations.read_text())["id"] == ids[1]
    assert [p.parent.name for p in store.export.rglob("*.jpg")] == ["meal_" + ids[1]]
    with store.connection() as db:
        for table in ("reviews", "legacy_sample_refs", "contributions"):
            assert [r[0] for r in db.execute(f"SELECT id FROM {table}")] == [ids[1]]


@pytest.mark.skipif(os.name == "nt", reason="Mac CLI and SSH client")
def test_ssh_delete_cli_confirmation(site, monkeypatch, capsys):
    root, store, config = site
    run = subprocess.run

    # Run the exact streamed Python payload in a child with the fixture root.
    def local_worker(command, *, input, check, **kwargs):
        assert command[0] == "ssh"
        assert rb'ROOT = Path(r"C:\DayBites")' in input
        source = input.replace(
            rb'ROOT = Path(r"C:\DayBites")', f"ROOT = Path({str(root)!r})".encode()
        )
        return run(
            [sys.executable, "-B", "-X", "utf8", "-"],
            input=source,
            check=check,
            cwd=path.parents[1] / "backend",
            **kwargs,
        )

    monkeypatch.setattr(invite.subprocess, "run", local_worker)
    before = config.read_bytes(), store.path.read_bytes()
    monkeypatch.setattr(sys, "argv", ["invite.py", "--delete", "--dry-run", "old"])
    assert invite.main() == 0
    assert "仅预览" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["invite.py", "--delete", "old"])
    for wrong in ("", "OLD", "old "):
        monkeypatch.setattr("builtins.input", lambda _, value=wrong: value)
        assert invite.main() == 0
        assert "已取消" in capsys.readouterr().out
    assert before == (config.read_bytes(), store.path.read_bytes())
    monkeypatch.setattr("builtins.input", lambda _: "old")
    assert invite.main() == 0
    output = capsys.readouterr().out
    assert "已删除账号" in output and "token" not in output and OLD not in output
    assert "old" not in json.loads(
        dotenv_values(config, interpolate=False)[invite.INVITES]
    )


def test_stop_if_config_edited(site, monkeypatch):
    root, store, config = site
    edited = config.read_bytes() + b"# changed by operator\n"
    replace = invite.replace_config

    def competing_edit(*args):
        config.write_bytes(edited)
        replace(*args)

    monkeypatch.setattr(invite, "replace_config", competing_edit)
    with pytest.raises(invite.Refused):
        invite.issue(root, "new")
    assert config.read_bytes() == edited
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM accounts").fetchone()[0] == 2


@pytest.mark.parametrize("style", ["unquoted", "double", "single"])
def test_preserve_existing_codes_and_comments(style):
    mapping = {"已注册": "a'*#\\\"$" * 5}
    plain = json.dumps(mapping, ensure_ascii=False)
    raw = {
        "unquoted": plain,
        "double": json.dumps(plain, ensure_ascii=False),
        "single": "'" + plain.replace("\\", "\\\\").replace("'", "\\'") + "'",
    }[style]
    line = f"DAYBITES_OWNER_SESSION_KEY=test\n\nexport DAYBITES_INVITES={raw} # keep"
    config, fields = invite.settings(line.encode())
    assert json.loads(config[invite.INVITES]) == mapping
    mapping["新用户"] = "b" * 43
    data = invite.updated_config(config, fields, mapping)
    assert data.endswith(b" # keep")
    assert json.loads(invite.settings(data)[0][invite.INVITES]) == mapping


def test_launcher_sends_source_via_stdin(monkeypatch):
    def fake_ssh(command, *, input, check):
        assert check is False
        assert "daybites-host" in command and "小明" not in str(command)
        assignment = ast.parse(input).body[1]
        assert ast.unparse(assignment.targets[0]) == "sys.argv"
        assert ast.literal_eval(assignment.value) == [
            "invite.py",
            "--dry-run",
            "--",
            "小明",
        ]
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(invite.subprocess, "run", fake_ssh)
    assert invite.remote("小明", True) == 0


def test_delete_protects_site_meta_admin_with_normal_quota(site):
    from daybites.web.storage import set_admin

    root, store, _ = site
    invite.issue(root, "alice")
    set_admin(store, "alice")
    with store.connection() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        daily = db.execute("SELECT daily FROM profiles WHERE name='alice'").fetchone()[
            0
        ]
        assert daily == 17

    # Deleting the designated site_meta admin is refused even with normal quota.
    with pytest.raises(invite.Refused):
        invite.preview_delete(root, "alice")

    # Deleting another normal account succeeds with site_meta table present.
    token = invite.preview_delete(root, "old")["token"]
    invite.delete_account(root, "old", token)
    with store.connection() as db:
        assert db.execute("SELECT 1 FROM profiles WHERE name='alice'").fetchone()
        assert not db.execute("SELECT 1 FROM profiles WHERE name='old'").fetchone()
