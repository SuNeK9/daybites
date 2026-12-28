import json
from fastapi.testclient import TestClient
from daybites.web.app import create_app
from daybites.web.production import profiles
from daybites.web.storage import Sandbox
from test_production import legacy


def test_approval_and_restart(tmp_path, monkeypatch):
    store = Sandbox(tmp_path)
    codes = {"本人": "x" * 32, "existing": "y" * 32}
    monkeypatch.setenv("DAYBITES_INVITES", json.dumps(codes))
    profiles(store)
    app = create_app(store)
    url = "/api/members"

    def login(client, code):
        return client.post("/api/session", json={"code": code})

    with TestClient(app) as a, TestClient(app) as c, TestClient(app) as visitor:
        assert visitor.get(url).status_code == 401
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
            profiles(store)
            assert client.get("/api/ledger").status_code == 401
            assert login(client, secret).status_code == 403
            if client is c:
                client.cookies.clear()
                client.cookies.set(
                    "daybites_session", legacy("existing", secret.encode())
                )
                assert client.get("/api/ledger").status_code == 401
                client.cookies.clear()
            assert a.post(
                url, json={"id": target, "action": "enable", "revision": 2}
            ).is_success
            assert client.get("/api/ledger").status_code == 401
            assert login(client, secret).is_success
        rejected = apply("小白").json()["code"]
        rid = a.get(url).json()["pending"][0]["id"]
        assert a.post(url, json={"id": rid, "action": "reject"}).is_success
        assert "未通过" in login(visitor, rejected).text
        for i in range(4):
            assert apply("昵称").is_success
        assert apply("其他").status_code == 429
