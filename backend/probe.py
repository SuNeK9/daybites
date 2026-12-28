"""Windows staging rehearsal using a disposable migrated DB and synthetic speech."""

import base64
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx

from daybites.web.compat import invites
from daybites.web.production import configure
from daybites.web.storage import today


def cookie(name, code):
    key = code.encode()
    if len(code) == 11:
        key = hmac.digest(
            os.environ["DAYBITES_OWNER_SESSION_KEY"].encode(),
            b"owner-session:" + key,
            "sha256",
        )
    enc = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
    msg = enc(name.encode()) + "." + str(int(time.time()) + 120)
    return (
        "daybites_session=" + msg + "." + enc(hmac.digest(key, msg.encode(), "sha256"))
    )


def check(base, disabled=()):
    with httpx.Client(base_url=base, trust_env=False, timeout=30) as c:
        for _ in range(40):
            try:
                if c.get("/api/session").status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.3)
        assert c.get("/api/session").json() == {"account": None}
        for name, code in invites().items():
            c.headers["cookie"] = cookie(name, code)
            info = c.get("/api/session").raise_for_status().json()["account"]
            if name in disabled:
                assert info is None
                assert c.get("/api/ledger").status_code == 401
                continue
            assert info["id"] == "invite:" + name
            for path in (
                "/api/ledger",
                "/api/history?month=" + today()[:7],
                "/api/chat-day?day=" + today(),
                "/api/android",
            ):
                c.get(path).raise_for_status()
            if name == "本人":
                assert "site" in info["quota"]["tokens"]
                c.headers["origin"] = os.environ["DAYBITES_PUBLIC_ORIGIN"]
                data = c.post("/api/dataset", json={}).raise_for_status().json()
                print("dataset", data["total"], data["imageCount"])
                for row in data["rows"]:
                    if row["images"]:
                        assert (
                            c.get(
                                "/api/dataset",
                                params={
                                    "id": row["id"],
                                    "version": row["version"],
                                    "index": 0,
                                },
                            )
                            .raise_for_status()
                            .content.startswith(b"\xff\xd8")
                        )
                        break
        print("account checks", len(invites()))


def staging(root, folder):
    from daybites.web.compat import login_hash
    from daybites.web.storage import Sandbox, provision

    assert folder.name.startswith("py-trial") and (folder / "verified").is_file()
    code = secrets.token_urlsafe(32)
    store = Sandbox(folder, production=True)
    provision(store, "probe")
    import uvicorn

    from daybites.web import production
    from daybites.web.app import create_app

    production.profiles(store)
    with store.transaction() as db:
        db.execute(
            "update accounts set login_hash=? where owner=(select owner from profiles where name='probe')",
            (login_hash(code),),
        )
    store.export = folder / "research"
    production.publish(store)
    os.environ["DAYBITES_PY_COUNTERS"] = str(folder / "tests.bak")
    import threading

    worker = uvicorn.Server(
        uvicorn.Config(
            create_app(store),
            host="127.0.0.1",
            port=8199,
            proxy_headers=False,
            access_log=False,
        )
    )
    thread = threading.Thread(target=worker.run, daemon=True)
    thread.start()
    env = {
        "SystemRoot": os.environ["SystemRoot"],
        "PATH": os.environ["PATH"],
        "DAYBITES_CHAT": "1",
        "NEXT_TELEMETRY_DISABLED": "1",
    }
    web = subprocess.Popen(
        [
            "node",
            "node_modules/next/dist/bin/next",
            "start",
            "-H",
            "127.0.0.1",
            "-p",
            "3197",
        ],
        cwd=root / "web-py4",
        env=env,
    )
    base = "http://127.0.0.1:3197"
    try:
        check(base)
        with httpx.Client(base_url=base, trust_env=False, timeout=115) as c:
            assert (
                c.post(
                    "/api/session",
                    json={"code": code},
                    headers={"origin": "https://invalid.example"},
                ).status_code
                == 403
            )
            c.headers["origin"] = os.environ["DAYBITES_PUBLIC_ORIGIN"]
            r = c.post("/api/session", json={"code": code}).raise_for_status()
            c.headers["cookie"] = r.headers["set-cookie"].split(";")[0]
            assert "secure" in r.headers["set-cookie"].lower()
            result = (
                c.post(
                    "/api/voice/transcribe",
                    content=Path("test.wav").read_bytes(),
                    headers={"content-type": "audio/wav"},
                )
                .raise_for_status()
                .json()
            )
            print("voice", len(result["text"]))
            fields = {
                "text": "今天中午吃了一个清蒸鲈鱼和半碗米饭",
                "day": today(),
                "windowDay": today(),
                "draft": "[]",
                "recent": "[]",
                "interactive": "1",
                "localTime": "12:00",
                "perItemMeals": "1",
            }
            reply = c.post(
                "/api/lab",
                files={k: (None, v) for k, v in fields.items()},
                headers={"x-meal-progress": "1"},
            ).raise_for_status()
            data = json.loads(reply.text.strip().splitlines()[-1])
            print("agent", data["status"], len(data["data"].get("foods", [])))
            assert data["status"] == 200 and len(data["data"]["foods"]) >= 2
            q = c.get("/api/session").json()["account"]["quota"]
            assert q["used"] == 1 and q["tokens"]["self"]["total"] > 0
            print("meter", q["tokens"]["self"]["total"])
            from uuid import uuid4

            payload = {
                "kind": "save",
                "day": today(),
                "requestId": str(uuid4()),
                "meal": "lunch",
                "status": "recorded",
                "changes": [
                    {"food": f, "entryId": None} for f in data["data"]["foods"]
                ],
            }
            for _ in range(2):
                saved = c.post("/api/ledger", json=payload).raise_for_status().json()
                assert len(saved["entries"]) == len(payload["changes"])
            assert (
                c.get("/api/history", params={"month": today()[:7]}).json()["days"][
                    today()
                ]["kcal"]
                > 0
            )
            c.post(
                "/api/chat-day",
                json={
                    "day": today(),
                    "id": str(uuid4()),
                    "ask": "午饭",
                    "answer": "已确认",
                },
            ).raise_for_status()
            assert (
                len(c.get("/api/chat-day", params={"day": today()}).json()["turns"])
                == 1
            )
            c.delete("/api/session").raise_for_status()
            assert c.get("/api/session").json()["account"] is None
    finally:
        web.terminate()
        web.wait()
        worker.should_exit = True
        thread.join(timeout=5)


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    configure(root)
    if sys.argv[2] == "live":
        import sqlite3
        from contextlib import closing

        path = root / "data/py-live/journal.sqlite3"
        disabled = set()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='membership'").fetchone():
                disabled = {r[0] for r in db.execute(
                    "SELECT name FROM profiles JOIN membership USING(owner) WHERE active=0"
                )}
                assert "本人" not in disabled
        check("http://127.0.0.1:3179", disabled)
    else:
        staging(root, Path(sys.argv[2]).resolve())
