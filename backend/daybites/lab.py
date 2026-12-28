"""Opt-in local sandbox. All inference uses deterministic fixture responses."""

import asyncio
import json
import secrets
import time
from datetime import date
from hashlib import sha256
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import Field, StrictBool, ValidationError

from .api import invalid
from .context import encode, summary
from .database import Sandbox, meter, totals
from .harness import Harness
from .ledger import Confirm, confirm, samples
from .model import ModelError, Replay, Response
from .schema import Draft, Input, Request, Snapshot, Turn


class Login(Input):
    code: str = Field(min_length=32, max_length=100)


class Consent(Input):
    share: StrictBool
    wording: StrictBool = False


class Analyze(Input):
    requestId: str = Field(min_length=1, max_length=100)
    parent: str | None = None
    day: date
    windowDay: date
    text: str = Field(max_length=1200)
    photos: list[str] = Field(default_factory=list, max_length=3)
    responses: list[Response] = Field(min_length=1, max_length=8)


def digest(text):
    return sha256(text.encode()).hexdigest()


def session(db, owner, lifetime=86400):
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO sessions VALUES(?,?,?)",
        (digest(token), owner, int(time.time()) + lifetime),
    )
    return {"token": token}


def account(db, authorization):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "login required")
    row = db.execute(
        """SELECT a.* FROM accounts a JOIN sessions s USING(owner)
        WHERE s.digest=? AND s.expires>?""",
        (digest(authorization[7:]), int(time.time())),
    ).fetchone()
    if row is None:
        raise HTTPException(401, "invalid session")
    return row


def get_turn(db, owner, tid):
    row = db.execute(
        "SELECT * FROM turns WHERE owner=? AND id=?", (owner, tid)
    ).fetchone()
    if not row:
        raise HTTPException(404, "unknown turn")
    return row


def analyze(db, user, body):
    owner = user["owner"]
    checksum = digest(body.model_dump_json())
    existing = db.execute(
        "SELECT * FROM turns WHERE owner=? AND nonce=?", (owner, body.requestId)
    ).fetchone()
    if existing:
        if existing["digest"] != checksum:
            raise HTTPException(409, "requestId reused")
        return {
            "id": existing["id"],
            "status": existing["status"],
            **json.loads(existing["result"]),
        }
    state = Snapshot.model_validate_json(user["state"])
    draft = []
    epoch = user["epoch"] if not body.photos else None
    words = [] if epoch and user["wording"] else None
    if body.parent:
        parent = get_turn(db, owner, body.parent)
        previous = json.loads(parent["result"])
        if (
            parent["status"] != "pending"
            or previous["action"] != "update"
            or parent["day"] != body.day.isoformat()
        ):
            raise HTTPException(409, "not an active draft for that day")
        draft = [
            Draft.model_validate(
                {k: v for k, v in f.items() if k in Draft.model_fields}
            )
            for f in previous["foods"]
        ]
        if parent["epoch"] != epoch:
            epoch = None
        words = (
            json.loads(parent["wording"])
            if words is not None and epoch and parent["wording"]
            else None
        )
    if words is not None:
        words.append(body.text)
    req = Request(
        text=body.text,
        day=body.day,
        windowDay=body.windowDay,
        photos=body.photos,
        draft=draft,
        draftDay=body.day if draft else None,
    )
    model = Replay(body.responses)
    result = asyncio.run(Harness(model).run(req, state))
    model.check()
    tid = uuid4().hex
    action = result["action"]
    pending = action in ("update", "revise") or bool(result["offers"])
    status = "pending" if pending else "answered"
    if body.parent and action in ("update", "clear"):
        db.execute(
            "UPDATE turns SET status='superseded',wording=NULL WHERE owner=? AND id=?",
            (owner, body.parent),
        )
    db.execute(
        """INSERT INTO turns(owner,id,nonce,digest,day,window_day,result,status,epoch,wording)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            owner,
            tid,
            body.requestId,
            checksum,
            body.day.isoformat(),
            body.windowDay.isoformat(),
            encode(result),
            status,
            epoch,
            encode(words) if words and action == "update" else None,
        ),
    )
    meter(db, owner, tid, result["trace"])
    # Private chat history is distinct from opt-in training data.
    state.saved = [t for t in state.saved if t.day == body.windowDay][-119:]
    state.saved.append(
        Turn(
            id=tid,
            day=body.windowDay,
            ask=body.text,
            answer=result["reply"],
            snapshot=encode(result["foods"])[:18000],
        )
    )
    db.execute(
        "UPDATE accounts SET state=? WHERE owner=?", (state.model_dump_json(), owner)
    )
    return {"id": tid, "status": status, **result}


def create_app(store: Sandbox | None = None):
    store = store or Sandbox()
    app = FastAPI(title="DayBites · 本机测试库", version="0.3.0")
    app.add_exception_handler(RequestValidationError, invalid)

    @app.get("/health")
    def health():
        return {"mode": "sandbox", "writes": "test-only", "network_model": False}

    @app.post("/accounts", status_code=201)
    def register():
        code = secrets.token_urlsafe(32)
        owner = uuid4().hex
        with store.transaction() as db:
            db.execute(
                "INSERT INTO accounts(owner,login_hash) VALUES(?,?)",
                (owner, digest(code)),
            )
            return {"code": code, **session(db, owner)}

    @app.post("/login")
    def login(body: Login):
        with store.transaction() as db:
            row = db.execute(
                "SELECT owner FROM accounts WHERE login_hash=?", (digest(body.code),)
            ).fetchone()
            if not row:
                raise HTTPException(401, "invalid code")
            return session(db, row["owner"])

    @app.post("/logout")
    def logout(authorization: str = Header("")):
        with store.transaction() as db:
            account(db, authorization)
            db.execute(
                "DELETE FROM sessions WHERE digest=?", (digest(authorization[7:]),)
            )
            return {"loggedOut": True}

    @app.get("/me")
    def me(authorization: str = Header("")):
        with store.transaction() as db:
            user = account(db, authorization)
            state = Snapshot.model_validate_json(user["state"])
            return {
                "share": bool(user["epoch"]),
                "wording": bool(user["wording"]),
                "usage": totals(db, user["owner"]),
                "memory": state.model_dump(
                    include={"habits", "measures", "products", "dishes"}
                ),
            }

    @app.put("/consent")
    def consent(body: Consent, authorization: str = Header("")):
        if body.wording and not body.share:
            raise HTTPException(422, "sharing required")
        with store.transaction() as db:
            user = account(db, authorization)
            owner = user["owner"]
            epoch = (user["epoch"] or uuid4().hex) if body.share else None
            db.execute(
                "UPDATE accounts SET epoch=?,wording=? WHERE owner=?",
                (epoch, body.wording, owner),
            )
            if not body.share:
                db.execute("DELETE FROM samples WHERE owner=?", (owner,))
            if not body.wording:
                db.execute("UPDATE samples SET wording=NULL WHERE owner=?", (owner,))
                db.execute("UPDATE turns SET wording=NULL WHERE owner=?", (owner,))
            return body

    @app.get("/samples")
    def shared(authorization: str = Header("")):
        with store.transaction() as db:
            user = account(db, authorization)
            return (
                samples(db, user["owner"], Snapshot.model_validate_json(user["state"]))
                if user["epoch"]
                else []
            )

    @app.get("/ledger/{day}")
    def ledger(day: date, authorization: str = Header("")):
        with store.connection() as db:
            return summary(
                Snapshot.model_validate_json(account(db, authorization)["state"]), day
            )

    @app.get("/pending")
    def pending(authorization: str = Header("")):
        with store.connection() as db:
            owner = account(db, authorization)["owner"]
            return [
                {"id": r["id"], "day": r["day"], **json.loads(r["result"])}
                for r in db.execute(
                    "SELECT id,day,result FROM turns WHERE owner=? AND status='pending' ORDER BY rowid DESC",
                    (owner,),
                )
            ]

    @app.post("/turns")
    def turn(body: Analyze, authorization: str = Header("")):
        # Replay has no network waits. Serialize local fixture execution with its writes.
        try:
            with store.transaction() as db:
                return analyze(db, account(db, authorization), body)
        except (ValidationError, ModelError, ValueError):
            raise HTTPException(422, "invalid replay") from None
        except TimeoutError:
            raise HTTPException(504, "replay timed out") from None

    @app.post("/turns/{tid}/confirm")
    def apply(tid: str, body: Confirm, authorization: str = Header("")):
        with store.transaction() as db:
            user = account(db, authorization)
            return confirm(
                db,
                user,
                Snapshot.model_validate_json(user["state"]),
                get_turn(db, user["owner"], tid),
                body,
            )

    @app.post("/turns/{tid}/discard")
    def discard(tid: str, authorization: str = Header("")):
        with store.transaction() as db:
            owner = account(db, authorization)["owner"]
            if get_turn(db, owner, tid)["status"] != "pending":
                raise HTTPException(409, "not pending")
            db.execute(
                "UPDATE turns SET status='discarded',wording=NULL WHERE owner=? AND id=?",
                (owner, tid),
            )
            return {"status": "discarded"}

    return app
