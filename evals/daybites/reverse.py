"""Exercise V2 write -> actual previous V1 -> V2 restart in one temporary ledger."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from acceptance import OPT, Sandbox, create_app, expect, post, provision, today, uid
from fastapi.testclient import TestClient

OLD = """
import json,sys
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
sys.path.insert(0,sys.argv[1])
from daybites.database import Sandbox
from daybites.web.app import create_app
from daybites.web.journal import snapshot
p=json.load(sys.stdin)
store=Sandbox(Path.cwd())
assert store.path.parent==Path.cwd()
with TestClient(create_app(store)) as c:
    c.post("/api/session",json={"code":p["code"]}).raise_for_status()
    day=p["day"]
    rows=c.get("/api/ledger?day="+day).raise_for_status().json()["entries"]
    assert [r["amount"] for r in rows]==[400]
    history=c.get("/api/chat-day?day="+day).raise_for_status().json()
    assert any(t.get("id")==p["receipt"] for t in history["turns"])
    change={"kind":"reviseDay","day":day,"entryIds":[rows[0]["id"]],
        "revision":{"op":"grams","amount":350},"requestId":str(uuid4()),
        "snapshot":json.dumps(snapshot(rows))}
    for _ in range(2):
        c.post("/api/ledger",json=change).raise_for_status()
    rows=c.get("/api/ledger?day="+day).raise_for_status().json()["entries"]
    assert [r["amount"] for r in rows]==[350]
"""


def user(store):
    flags = {
        "runtime_assignment": "v2",
        "v2_enabled_kinds": ["meal", "save", "query", "edit"],
        "v2_policy_version": OPT,
        "v2_commit_enabled": True,
    }
    return TestClient(
        create_app(store, runtime_config=flags), headers={"X-DayBites-Runtime": "2"}
    )


def seen(c, task):
    payload = task["result"]["proposal"]
    url = "tasks/" + task["taskId"] + "/"
    proof = post(c, url + "presented", json=payload)
    return url + "confirm", {**payload, **proof, "requestId": uid()}


def demo(previous):
    previous = previous.resolve(strict=True)
    expect((previous / "daybites/web/app.py").exists(), "invalid source root")
    expect(
        not (previous / "daybites/web/runtime_api.py").exists(), "expected pre-v2 code"
    )
    for key in list(os.environ):
        if key.startswith(("DAYBITES_", "LAB_")):
            del os.environ[key]
    with TemporaryDirectory(prefix="daybites-v2-reverse-") as folder:
        store = Sandbox(Path(folder))
        code = provision(store, "throwaway")
        day = today()
        food = {
            "name": "示例面",
            "amount": 400,
            "unit": "g",
            "category": "food",
            "source": "manual",
            "weight": "cooked",
            "explicitAmount": True,
            "note": "",
            "nutrition": {
                "kcal": 690,
                "carbs": 75,
                "protein": 32,
                "fat": 29,
                "sodiumMg": 1350,
            },
        }
        auth = {"code": code}
        with user(store) as c:
            c.post("/api/session", json=auth).raise_for_status()
            t = post(
                c,
                "proposals",
                json={
                    "windowDay": day,
                    "clientTurnId": uid(),
                    "draft": {"day": day, "meal": "dinner", "foods": [food]},
                },
            )
            path, body = seen(c, t)
            done = post(c, path, json=body)
            receipt = done["result"]["display"]["exchange"]["id"]
            pending = post(
                c,
                "turns",
                data={
                    "clientTurnId": uid(),
                    "windowDay": day,
                    "day": day,
                    "kind": "meal",
                    "text": "其实剩了80克",
                    "interactive": "1",
                },
            )
            expect(
                pending["result"]["display"]["rows"][0]["after"]["amount"] == 320,
                "pending edit",
            )
        # Only the temporary login is passed via stdin. The old process uses its
        # own source folder and cannot import the V2 package from this workspace.
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "-c", OLD, str(previous)],
            cwd=folder,
            check=True,
            timeout=30,
            input=json.dumps({**auth, "day": day, "receipt": receipt}).encode(),
        )
        with user(Sandbox(Path(folder))) as c:
            c.post("/api/session", json=auth).raise_for_status()
            check = (
                c.get("/api/v2/receipts/" + body["requestId"]).raise_for_status().json()
            )
            expect(check == done["result"], "lost receipt")
            expect(post(c, path, json=body) == done, "duplicate")
            stale, ref = seen(c, pending)
            refused = c.post("/api/v2/" + stale, json=ref)
            expect(
                refused.status_code == 409
                and refused.json().get("code") == "resource_changed",
                "stale proposal",
            )
            rows = c.get("/api/ledger?day=" + day).raise_for_status().json()["entries"]
            expect([r["amount"] for r in rows] == [350], "overwrite")
        with store.connection() as db:
            expect(
                db.execute("SELECT COUNT(*) FROM agent_receipts").fetchone()[0] == 1,
                "receipt count",
            )
            expect(
                db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "integrity"
            )
            expect(
                not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys"
            )
        print(
            "V2 commit, V1 read/chat + edit, V2 receipt replay + stale proposal conflict passed"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous_backend", type=Path)
    demo(parser.parse_args().previous_backend)
