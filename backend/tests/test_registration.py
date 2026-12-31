import json
import time

import pytest
from fastapi.testclient import TestClient

from daybites.domain.journal import LedgerError
from daybites.web import admin as admin_cli
from daybites.web.app import create_app
from daybites.web.storage import (
    Sandbox,
    admin_status,
    migrate_legacy_admin,
    provision,
    purge,
    set_admin,
)


def login(client, code):
    return client.post("/api/session", json={"code": code})


def test_registration_mode_default_and_validation(tmp_path, monkeypatch):
    store = Sandbox(tmp_path)
    provision(store, "alice", admin=True)
    monkeypatch.delenv("DAYBITES_REGISTRATION_MODE", raising=False)
    monkeypatch.delenv("DAYBITES_OFFICIAL_URL", raising=False)
    with TestClient(create_app(store)) as client:
        assert client.get("/api/session").json() == {"account": None}
        assert client.get("/api/registration").json() == {
            "registrationMode": "closed",
            "officialUrl": "https://daybites.rzhou.dpdns.org/?apply=1",
        }

    monkeypatch.setenv("DAYBITES_OFFICIAL_URL", "off")
    with TestClient(create_app(store)) as client:
        assert client.get("/api/registration").json() == {"registrationMode": "closed"}

    monkeypatch.setenv("DAYBITES_OFFICIAL_URL", "javascript:alert(1)")
    with pytest.raises(ValueError, match="DAYBITES_OFFICIAL_URL"):
        create_app(store)
    monkeypatch.delenv("DAYBITES_OFFICIAL_URL", raising=False)

    monkeypatch.setenv("DAYBITES_REGISTRATION_MODE", "   ")
    with TestClient(create_app(store)) as client:
        assert client.get("/api/registration").json() == {
            "registrationMode": "closed",
            "officialUrl": "https://daybites.rzhou.dpdns.org/?apply=1",
        }

    monkeypatch.setenv("DAYBITES_REGISTRATION_MODE", "  APPROVAL ")
    with TestClient(create_app(store)) as client:
        assert client.get("/api/registration").json() == {
            "registrationMode": "approval",
            "officialUrl": "https://daybites.rzhou.dpdns.org/?apply=1",
        }

    monkeypatch.setenv("DAYBITES_REGISTRATION_MODE", "open")
    with pytest.raises(ValueError, match="DAYBITES_REGISTRATION_MODE"):
        create_app(store)


def test_closed_mode_blocks_new_but_keeps_pending_and_purge(tmp_path, monkeypatch):
    store = Sandbox(tmp_path)
    admin_code = provision(store, "alice", admin=True)
    user_code = provision(store, "bob")

    # Submit two applications while approval is open: one left pending, one rejected.
    monkeypatch.setenv("DAYBITES_REGISTRATION_MODE", "approval")
    with TestClient(create_app(store)) as admin_c, TestClient(create_app(store)) as v:
        assert login(admin_c, admin_code).is_success
        pending_code = v.post(
            "/api/applications", json={"name": "新成员", "note": "想试一下"}
        ).json()["code"]
        rejected_code = v.post(
            "/api/applications", json={"name": "已拒用户", "note": "测试"}
        ).json()["code"]
        pending_rows = admin_c.get("/api/members").json()["pending"]
        rej_id = next(r["id"] for r in pending_rows if r["name"] == "已拒用户")
        assert admin_c.post(
            "/api/members", json={"id": rej_id, "action": "reject"}
        ).is_success

    # Age the rejected application beyond 7 days.
    with store.transaction() as db:
        db.execute(
            "UPDATE applications SET rejected=? WHERE id=?",
            (int(time.time()) - 8 * 86400, rej_id),
        )

    # Switch to closed mode.
    monkeypatch.setenv("DAYBITES_REGISTRATION_MODE", "closed")
    app = create_app(store)
    with TestClient(app) as admin_c, TestClient(app) as bob_c, TestClient(app) as v:
        assert v.get("/api/session").json() == {"account": None}
        assert v.get("/api/registration").json() == {
            "registrationMode": "closed",
            "officialUrl": "https://daybites.rzhou.dpdns.org/?apply=1",
        }

        # Both valid and malformed payloads are rejected with 403 before validation or DB writes.
        res_valid = v.post(
            "/api/applications", json={"name": "后来者", "note": "想加入"}
        )
        assert res_valid.status_code == 403
        assert "已关闭注册申请" in res_valid.json()["error"]
        assert v.post("/api/applications", content=b"not-json").status_code == 403

        with store.connection() as db:
            assert (
                db.execute(
                    "SELECT count(*) FROM applications WHERE name='后来者'"
                ).fetchone()[0]
                == 0
            )

        # Existing accounts can log in; pending applicant can still check status.
        assert login(bob_c, user_code).is_success
        status_res = login(v, pending_code)
        assert status_res.status_code == 403 and "待审批" in status_res.text

        # Expired rejected row is cleaned up by purge() even in closed mode.
        with store.transaction() as db:
            purge(db)
            assert (
                db.execute(
                    "SELECT count(*) FROM applications WHERE id=?", (rej_id,)
                ).fetchone()[0]
                == 0
            )
        assert login(v, rejected_code).status_code == 401

        # Admin can still finish processing existing pending applications in closed mode.
        assert login(admin_c, admin_code).is_success
        roster = admin_c.get("/api/members").json()
        assert len(roster["pending"]) == 1
        assert admin_c.post(
            "/api/members",
            json={"id": roster["pending"][0]["id"], "action": "approve"},
        ).is_success
        assert login(v, pending_code).is_success


def test_approval_mode_requires_valid_admin_and_updates_dynamically(
    tmp_path, monkeypatch
):
    store = Sandbox(tmp_path)
    # Even an account literally named "本人" is NOT an admin unless explicitly bound.
    plain_code = provision(store, "本人")
    alice_code = provision(store, "alice")
    monkeypatch.setenv("DAYBITES_REGISTRATION_MODE", "approval")
    app = create_app(store)

    with TestClient(app) as visitor, TestClient(app) as user_c:
        assert visitor.get("/api/registration").json() == {"registrationMode": "closed"}
        assert (
            visitor.post(
                "/api/applications", json={"name": "访客", "note": "想用"}
            ).status_code
            == 403
        )
        with store.connection() as db:
            assert db.execute("SELECT count(*) FROM applications").fetchone()[0] == 0
        # Existing accounts can still log in.
        assert login(user_c, plain_code).is_success
        assert login(user_c, alice_code).is_success

        # Binding a valid admin immediately enables approval without restarting the app.
        set_admin(store, "alice")
        assert visitor.get("/api/registration").json() == {
            "registrationMode": "approval",
            "officialUrl": "https://daybites.rzhou.dpdns.org/?apply=1",
        }
        ok = visitor.post("/api/applications", json={"name": "访客", "note": "想用"})
        assert ok.status_code == 200 and ok.json()["code"]

        # Disabling the admin immediately closes new applications again.
        with store.transaction() as db:
            owner = db.execute(
                "SELECT owner FROM profiles WHERE name='alice'"
            ).fetchone()[0]
            db.execute(
                "INSERT OR REPLACE INTO membership(owner, registered, active, alias, revision) "
                "VALUES(?, 0, 0, NULL, 1)",
                (owner,),
            )
        assert visitor.get("/api/registration").json() == {"registrationMode": "closed"}
        assert (
            visitor.post(
                "/api/applications", json={"name": "访客二", "note": "再试"}
            ).status_code
            == 403
        )

        # Marking login_hash disabled:* also invalidates admin.
        with store.transaction() as db:
            db.execute("UPDATE membership SET active=1 WHERE owner=?", (owner,))
            db.execute(
                "UPDATE accounts SET login_hash=? WHERE owner=?",
                ("disabled:" + owner, owner),
            )
        assert visitor.get("/api/registration").json() == {"registrationMode": "closed"}


def test_https_signup_uses_the_server_resolved_source(tmp_path, monkeypatch):
    origin = "https://food.example.org"
    monkeypatch.setenv("DAYBITES_PUBLIC_ORIGIN", origin)
    store = Sandbox(tmp_path)
    provision(store, "owner", admin=True)
    app = create_app(store, registration_mode="approval")
    form = {"name": "新成员", "note": "测试"}
    with TestClient(app, base_url=origin) as client:
        assert client.post("/api/applications", json=form).status_code == 403
        for i in range(6):
            headers = {"origin": origin, "cf-connecting-ip": f"192.0.2.{i}"}
            result = client.post("/api/applications", json=form, headers=headers)
            assert result.status_code == (200 if i < 5 else 429)


def test_approval_and_restart(tmp_path, monkeypatch):
    store = Sandbox(tmp_path)
    codes = {name: provision(store, name) for name in ("本人", "existing")}
    monkeypatch.setenv("DAYBITES_REGISTRATION_MODE", "approval")
    migrate_legacy_admin(store)
    app = create_app(store)
    url = "/api/members"

    with TestClient(app) as a, TestClient(app) as c, TestClient(app) as visitor:
        assert visitor.get(url).status_code == 401
        assert visitor.get("/api/registration").json() == {
            "registrationMode": "approval",
            "officialUrl": "https://daybites.rzhou.dpdns.org/?apply=1",
        }
        assert login(a, codes["本人"]).is_success
        assert login(c, codes["existing"]).is_success
        assert c.get(url).status_code == 403

        def apply(name):
            return visitor.post(
                "/api/applications", json={"name": name, "note": "学习记餐"}
            )

        assert apply(" 本人 ").status_code == 400
        code = apply("新用户").json()["code"]
        assert login(visitor, code).status_code == 403
        state = a.get(url)
        assert code not in state.text and "credential" not in state.text
        request = state.json()["pending"][0]
        decision = {"action": "approve", "id": request["id"]}
        assert c.post(url, json=decision).status_code == 403
        assert a.post(url, json={**decision, "name": "本人"}).status_code == 400
        assert a.post(url, json={**decision, "name": "existing"}).status_code == 409
        result = a.post(url, json=decision).json()
        assert not result["pending"]
        assert a.post(url, json=decision).status_code == 409
        assert login(visitor, code).is_success
        with store.connection() as db:
            admin = db.execute(
                "select owner from profiles where name='本人'"
            ).fetchone()[0]
        assert a.post(url, json={"id": admin, "action": "disable"}).status_code == 403
        for member in result["members"]:
            target = member["id"]
            client = c if member["name"] == "existing" else visitor
            secret = codes["existing"] if client is c else code
            assert a.post(
                url,
                json={"id": target, "action": "rename", "name": member["name"] + "改"},
            ).is_success
            assert (
                a.post(url, json={"id": target, "action": "disable"}).status_code == 409
            )
            assert client.get("/api/session").json()["account"]["name"].endswith("改")
            assert a.post(
                url, json={"id": target, "action": "disable", "revision": 1}
            ).is_success
            assert client.get("/api/ledger").status_code == 401
            assert login(client, secret).status_code == 403
            assert a.post(
                url, json={"id": target, "action": "enable", "revision": 2}
            ).is_success
            assert client.get("/api/ledger").status_code == 401
            assert login(client, secret).is_success
        # Re-open the existing site with no deployment-specific account list.
        with TestClient(create_app(Sandbox(tmp_path))) as restarted:
            assert login(restarted, code).json()["account"]["name"] == "新用户改"
            assert login(restarted, codes["existing"]).json()["account"]["name"] == "existing改"
        rejected = apply("小白").json()["code"]
        rid = a.get(url).json()["pending"][0]["id"]
        assert a.post(url, json={"id": rid, "action": "reject"}).is_success
        assert "未通过" in login(visitor, rejected).text
        for _ in range(4):
            assert apply("昵称").is_success
        assert apply("其他").status_code == 429


def test_two_instances_isolated_and_mode_switch_preserves_sessions(tmp_path):
    store_closed = Sandbox(tmp_path / "closed")
    store_open = Sandbox(tmp_path / "open")
    closed_admin = provision(store_closed, "owner1", admin=True)
    open_admin = provision(store_open, "owner2", admin=True)

    app_closed = create_app(store_closed, registration_mode="closed")
    app_open = create_app(store_open, registration_mode="approval", official_url="off")

    with (
        TestClient(app_closed) as c1,
        TestClient(app_open) as c2,
        TestClient(app_open) as v2,
    ):
        assert c1.get("/api/registration").json()["registrationMode"] == "closed"
        assert c2.get("/api/registration").json() == {"registrationMode": "approval"}
        assert login(c1, closed_admin).is_success
        assert login(c2, open_admin).is_success
        assert login(c1, open_admin).status_code == 401

        code = v2.post(
            "/api/applications", json={"name": "开放站成员", "note": "申请"}
        ).json()["code"]
        assert len(c2.get("/api/members").json()["pending"]) == 1
        assert len(c1.get("/api/members").json()["pending"]) == 0
        assert login(c1, code).status_code == 401

        # Restart open instance in closed mode: existing session cookie stays valid.
        cookie = c2.cookies.get("daybites_session")
        app_open_closed = create_app(store_open, registration_mode="closed")
        with TestClient(app_open_closed) as c2_after:
            c2_after.cookies.set("daybites_session", cookie)
            account = c2_after.get("/api/session").json()["account"]
            assert account["name"] == "owner2"
            assert account["capabilities"]["members"] is True
            assert (
                c2_after.get("/api/registration").json()["registrationMode"] == "closed"
            )


def test_admin_bound_to_owner_not_name_and_transfer_revokes_immediately(tmp_path):
    store = Sandbox(tmp_path)
    named_self = provision(store, "本人")
    alice_code = provision(store, "alice", admin=True)
    bob_code = provision(store, "bob")

    app = create_app(store, registration_mode="approval")
    with (
        TestClient(app) as self_c,
        TestClient(app) as alice_c,
        TestClient(app) as bob_c,
    ):
        # Plain "本人" account has no admin privileges and does NOT get unlimited quota.
        self_acct = login(self_c, named_self).json()["account"]
        assert self_acct["id"] == "invite:本人"
        assert self_acct["quota"]["total"] == 20
        assert self_acct["capabilities"] == {
            "members": False,
            "dataset": False,
            "siteUsage": False,
        }
        assert "site" not in self_acct["quota"]["tokens"]
        assert self_c.get("/api/members").status_code == 403
        assert self_c.post("/api/dataset", json={}).status_code == 403

        # "alice" is the explicit admin, with default quota 20 (not auto-unlimited).
        alice_acct = login(alice_c, alice_code).json()["account"]
        assert alice_acct["id"] == "invite:alice"
        assert alice_acct["quota"]["total"] == 20
        assert alice_acct["capabilities"] == {
            "members": True,
            "dataset": True,
            "siteUsage": True,
        }
        assert "site" in alice_acct["quota"]["tokens"]
        assert alice_c.post("/api/dataset", json={}).status_code == 200
        roster = alice_c.get("/api/members").json()
        member_names = {m["original"] for m in roster["members"]}
        assert member_names == {"本人", "bob"}
        assert "alice" not in member_names

        # Admin cannot be disabled via /api/members.
        with store.connection() as db:
            alice_owner = db.execute(
                "SELECT owner FROM profiles WHERE name='alice'"
            ).fetchone()[0]
        assert (
            alice_c.post(
                "/api/members", json={"id": alice_owner, "action": "disable"}
            ).status_code
            == 403
        )

        # Log bob in before transferring admin.
        bob_before = login(bob_c, bob_code).json()["account"]
        assert bob_before["capabilities"]["members"] is False
        assert bob_c.get("/api/members").status_code == 403

        # Transfer admin from alice to bob.
        result = set_admin(store, "bob")
        assert result["name"] == "bob" and result["previous"] == alice_owner

        # Alice's EXISTING logged-in session immediately loses admin on next request.
        alice_after = alice_c.get("/api/session").json()["account"]
        assert alice_after["capabilities"] == {
            "members": False,
            "dataset": False,
            "siteUsage": False,
        }
        assert "site" not in alice_after["quota"]["tokens"]
        assert alice_c.get("/api/members").status_code == 403
        assert alice_c.post("/api/dataset", json={}).status_code == 403

        # Bob's EXISTING logged-in session immediately gains admin.
        bob_after = bob_c.get("/api/session").json()["account"]
        assert bob_after["capabilities"] == {
            "members": True,
            "dataset": True,
            "siteUsage": True,
        }
        assert "site" in bob_after["quota"]["tokens"]
        assert bob_c.post("/api/dataset", json={}).status_code == 200
        bob_roster = {
            m["original"] for m in bob_c.get("/api/members").json()["members"]
        }
        assert bob_roster == {"本人", "alice"}

        # Refuses transfer to missing or disabled targets.
        with pytest.raises(LedgerError):
            set_admin(store, "nobody")
        with store.transaction() as db:
            db.execute(
                "INSERT OR REPLACE INTO membership(owner, registered, active, alias, revision) "
                "VALUES(?, 0, 0, NULL, 1)",
                (alice_owner,),
            )
        with pytest.raises(LedgerError):
            set_admin(store, "alice")


def test_legacy_migration_idempotent_preserves_transfer_and_user_version(tmp_path):
    store = Sandbox(tmp_path)
    provision(store, "本人")
    provision(store, "bob")

    first = migrate_legacy_admin(store)
    assert first["status"] == "migrated" and first["name"] == "本人"

    # Running twice is idempotent and keeps PRAGMA user_version == 1.
    second = migrate_legacy_admin(store)
    assert second["status"] == "already_migrated" and second["owner"] == first["owner"]
    with store.connection() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1

    # After transfer, running legacy migration again must NOT overwrite the transferred admin.
    transferred = set_admin(store, "bob")
    third = migrate_legacy_admin(store)
    assert (
        third["status"] == "already_migrated" and third["owner"] == transferred["owner"]
    )

    # Missing legacy account stops without setting admin_owner.
    empty_store = Sandbox(tmp_path / "empty")
    provision(empty_store, "demo")
    with pytest.raises(LedgerError):
        migrate_legacy_admin(empty_store)
    assert admin_status(empty_store)["configured"] is False

    # Disabled legacy account also stops without setting admin_owner.
    disabled_store = Sandbox(tmp_path / "disabled")
    provision(disabled_store, "本人")
    with disabled_store.transaction() as db:
        owner = db.execute("SELECT owner FROM profiles WHERE name='本人'").fetchone()[0]
        db.execute(
            "INSERT INTO membership(owner, registered, active) VALUES(?, 0, 0)",
            (owner,),
        )
    with pytest.raises(LedgerError):
        migrate_legacy_admin(disabled_store)
    assert admin_status(disabled_store)["configured"] is False


def test_admin_cli_subcommands(tmp_path, capsys):
    db_dir = str(tmp_path / "cli")
    for command in (["status"], ["migrate-legacy"], ["set-admin", "missing"]):
        assert admin_cli.main([*command, "--dir", db_dir]) == 1
        assert not (tmp_path / "cli").exists()
        capsys.readouterr()

    # Init creates admin with default limit 20 and prints one-time login code.
    assert admin_cli.main(["init", "owner_a", "--dir", db_dir]) == 0
    code = capsys.readouterr().out.strip()
    assert len(code) >= 24

    # Second init is refused.
    assert admin_cli.main(["init", "owner_b", "--dir", db_dir]) == 1
    assert "管理员已初始化" in capsys.readouterr().err

    assert admin_cli.main(["status", "--dir", db_dir]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["configured"] is True and st["valid"] is True and st["name"] == "owner_a"

    # Transfer by owner ID.
    store = Sandbox(tmp_path / "cli")
    provision(store, "owner_b")
    with store.connection() as db:
        b_owner = db.execute(
            "SELECT owner FROM profiles WHERE name='owner_b'"
        ).fetchone()[0]
    assert admin_cli.main(["set-admin", b_owner, "--by-owner", "--dir", db_dir]) == 0
    moved = json.loads(capsys.readouterr().out)
    assert moved["owner"] == b_owner and moved["name"] == "owner_b"

    # --production without --dir is refused.
    assert admin_cli.main(["status", "--production"]) == 1
    assert "--dir" in capsys.readouterr().err


def test_cli_existing_only_and_read_only_legacy_db(tmp_path, capsys):
    store = Sandbox(tmp_path)
    provision(store, "plain")
    with store.transaction() as db:
        db.execute("DROP TABLE site_meta")
    before = store.path.read_bytes()
    args = ["--dir", str(tmp_path)]
    assert admin_cli.main(["status", *args]) == 0
    assert json.loads(capsys.readouterr().out)["migrationRequired"]
    assert store.path.read_bytes() == before
    assert admin_cli.main(["migrate-legacy", *args]) == 1
    assert store.path.read_bytes() == before
    assert admin_cli.main(["migrate-legacy", "--name", "plain", *args]) == 0
    after = store.path.read_bytes()
    assert admin_cli.main(["migrate-legacy", *args]) == 0
    assert store.path.read_bytes() == after
    with Sandbox(tmp_path, readonly=True).connection() as db:
        assert db.execute("PRAGMA query_only").fetchone()[0] == 1


def test_cli_never_initializes_production(tmp_path, monkeypatch):
    folder = tmp_path / "data" / "live"
    cmd = ["init", "demo", "--dir", str(folder)]
    assert admin_cli.main([*cmd, "--production"]) == 1
    monkeypatch.setenv("DAYBITES_INVITES", "{}")
    assert admin_cli.main(cmd) == 1
    monkeypatch.delenv("DAYBITES_INVITES")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/production.env").touch()
    assert admin_cli.main(cmd) == 1
    assert not folder.exists()
