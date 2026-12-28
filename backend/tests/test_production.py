import base64
import hmac
import json
import time

from fastapi.testclient import TestClient

from daybites.web.app import create_app
from daybites.web.production import profiles
from daybites.web.storage import Sandbox, setup


def legacy(name, key):
    def enc(raw):
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    plain = enc(name.encode()) + "." + str(int(time.time()) + 60)
    return plain + "." + enc(hmac.digest(key, plain.encode(), "sha256"))


def test_cookie_transition_and_rotation(tmp_path, monkeypatch):
    monkeypatch.setenv("DAYBITES_OWNER_SESSION_KEY", "b" * 64)
    monkeypatch.setenv("DAYBITES_PUBLIC_ORIGIN", "https://testserver")
    codes = {"demo": "a" * 32, "本人": "0" * 11}
    monkeypatch.setenv("DAYBITES_INVITES", json.dumps(codes))
    db = Sandbox(tmp_path)
    setup(db)
    profiles(db)
    with TestClient(create_app(db), base_url="https://testserver") as c:
        for name, key in [
            ("demo", b"a" * 32),
            ("本人", hmac.digest(b"b" * 64, b"owner-session:" + b"0" * 11, "sha256")),
        ]:
            c.cookies.set("daybites_session", legacy(name, key))
            assert c.get("/api/session").json()["account"]["name"] == name
        c.cookies.clear()
        assert c.post("/api/session", json={"code": codes["demo"]}).status_code == 403
        c.post(
            "/api/session",
            json={"code": codes["demo"]},
            headers={"origin": "https://testserver"},
        ).raise_for_status()
        assert c.get("/api/session").json()["account"]["name"] == "demo"
        codes["demo"] = "d" * 32
        monkeypatch.setenv("DAYBITES_INVITES", json.dumps(codes))
        profiles(db)
        assert c.get("/api/session").json()["account"] is None
        c.cookies.clear()
        c.cookies.set("daybites_session", legacy("demo", b"a" * 32))
        assert c.get("/api/session").json()["account"] is None
