"""Web profiles, authentication and per-account usage."""

import secrets
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from ..context import encode
from ..database import totals
from ..domain.journal import (
    context_state,
    empty,
    food,
    meal,
    name,
    product,
    require,
    uid,
    uuid,
    valid_day,
)
from .legacy_auth import digest, login_hash, signed_name

SQL = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS profiles(owner TEXT PRIMARY KEY REFERENCES accounts, name TEXT UNIQUE, data TEXT NOT NULL, daily INTEGER);
CREATE TABLE IF NOT EXISTS usage_baseline(
 owner TEXT PRIMARY KEY REFERENCES accounts,input INTEGER,cached INTEGER,output INTEGER,
 missing INTEGER,metered INTEGER,started TEXT);
CREATE TABLE IF NOT EXISTS mutations(owner TEXT,id TEXT,hash TEXT,PRIMARY KEY(owner,id));
CREATE TABLE IF NOT EXISTS reservations(owner TEXT,day TEXT,n INTEGER,PRIMARY KEY(owner,day));
CREATE TABLE IF NOT EXISTS letters(owner TEXT PRIMARY KEY REFERENCES accounts ON DELETE CASCADE,id TEXT UNIQUE,payload TEXT NOT NULL,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS chat(owner TEXT,day TEXT,id TEXT,payload TEXT,expires INTEGER,PRIMARY KEY(owner,day,id));
CREATE TABLE IF NOT EXISTS media(owner TEXT,day TEXT,id TEXT,position INTEGER,jpeg BLOB,expires INTEGER,PRIMARY KEY(owner,day,id,position));
CREATE TABLE IF NOT EXISTS feedback(owner TEXT,id TEXT,text TEXT,PRIMARY KEY(owner,id));
CREATE TABLE IF NOT EXISTS feedback_images(owner TEXT,id TEXT,position INTEGER,jpeg BLOB,PRIMARY KEY(owner,id,position));
CREATE TABLE IF NOT EXISTS staging(owner TEXT,epoch TEXT,id TEXT,payload TEXT,expires INTEGER,PRIMARY KEY(owner,id));
CREATE TABLE IF NOT EXISTS contributions(owner TEXT,epoch TEXT,id TEXT PRIMARY KEY,payload TEXT);
CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY REFERENCES contributions ON DELETE CASCADE,version TEXT,state TEXT);
CREATE TABLE IF NOT EXISTS sample_images(owner TEXT, batch TEXT, position INTEGER, jpeg BLOB,expires INTEGER, PRIMARY KEY(owner,batch,position));
CREATE TRIGGER IF NOT EXISTS remove_images AFTER DELETE ON contributions BEGIN
 DELETE FROM sample_images WHERE owner=OLD.owner AND batch=OLD.id;
END;
CREATE TABLE IF NOT EXISTS bonus(owner TEXT,day TEXT,extra INTEGER,PRIMARY KEY(owner,day));
CREATE TABLE IF NOT EXISTS applications(
 id TEXT PRIMARY KEY, name TEXT NOT NULL, note TEXT NOT NULL, credential TEXT UNIQUE NOT NULL,
 created INTEGER NOT NULL, rejected INTEGER, source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS membership(
 owner TEXT PRIMARY KEY REFERENCES accounts ON DELETE CASCADE,
 registered INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1,
 alias TEXT, revision INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS attempts(at INTEGER);
COMMIT;
"""


def setup(store):
    with store.connection() as db:
        db.executescript(SQL)
        columns = {
            row["name"] for row in db.execute("pragma table_info(usage_baseline)")
        }
        for key in ("voice_input", "voice_output"):
            if key not in columns:
                db.execute(
                    f"alter table usage_baseline add column {key} integer not null default 0"
                )


def provision(store, username, limit=20, ledger=None):
    setup(store)
    username = name(username)
    require(0 < limit <= 100)
    data = empty()
    if ledger is not None:
        require(isinstance(ledger, dict))
        if "ledger" in ledger:
            require("entries" not in ledger)
            ledger = ledger["ledger"]
        require(
            isinstance(ledger, dict) and isinstance(ledger.get("entries"), list),
            "缺少账本记录数组，已停止导入",
        )
        for k in data:
            if k in ledger:
                data[k] = ledger[k]
        seen = set()
        for e in data["entries"]:
            valid_day(e["day"])
            meal(e["meal"])
            require(uuid(e["id"]) not in seen)
            seen.add(e["id"])
            uuid(e["groupId"])
            food(e)
        for p in data["products"]:
            uuid(p["id"])
            product(p)
        for skip in data["skipped"]:
            valid_day(skip["day"])
            meal(skip["meal"])
        context_state(data)
    code = secrets.token_urlsafe(32)
    owner = uid()
    with store.transaction() as db:
        db.execute(
            "INSERT INTO accounts(owner,login_hash) VALUES(?,?)",
            (owner, login_hash(code)),
        )
        db.execute(
            "INSERT INTO profiles VALUES(?,?,?,?)",
            (owner, username, encode(data), None if username == "本人" else limit),
        )
    return code


def today():
    return datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()


def purge(db):
    now = int(time.time())
    for table in ("chat", "letters", "media", "staging", "sessions", "sample_images"):
        db.execute(f"DELETE FROM {table} WHERE expires<=?", (now,))
    # V1 traffic must also retire V2 data if assignment has been turned off.
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='agent_tasks'"
    ).fetchone():
        from runtime_adapters.storage import SQLiteUnit

        SQLiteUnit(db).purge(now)


def identity(db, token, required=True):
    name = signed_name(token)
    if name:
        row = db.execute(
            "SELECT p.*,a.epoch,a.wording FROM profiles p JOIN accounts a USING(owner) WHERE name=? AND owner NOT IN (SELECT owner FROM membership WHERE active=0)",
            (name,),
        ).fetchone()
        require(row or not required, "请先登录", 401)
        return row
    row = db.execute(
        """SELECT p.*,a.epoch,a.wording FROM sessions s JOIN profiles p USING(owner) JOIN accounts a USING(owner)
    WHERE digest=? AND expires>? AND s.owner NOT IN (SELECT owner FROM membership WHERE active=0)""",
        (digest(token), int(time.time())),
    ).fetchone()
    require(row or not required, "请先登录", 401)
    return row


def quota(db, p):
    d = today()
    row = db.execute(
        "SELECT n FROM reservations WHERE day=? AND owner=?", (d, p["owner"])
    ).fetchone()
    used = row[0] if row else 0
    bonus = db.execute(
        "SELECT extra FROM bonus WHERE owner=? AND day=?", (p["owner"], d)
    ).fetchone()
    extra = bonus[0] if bonus else 0
    limit = p["daily"] + extra if p["daily"] is not None else None
    return {
        "day": d,
        "used": used,
        "extra": extra,
        "total": limit,
        "remaining": None if limit is None else max(0, limit - used),
    }


def reserve(db, p):
    q = quota(db, p)
    require(q["remaining"] != 0, "今日识别次数已用完", 429)
    db.execute(
        "INSERT INTO reservations VALUES(?,?,1) ON CONFLICT(owner,day) DO UPDATE SET n=n+1",
        (p["owner"], q["day"]),
    )


def web_totals(db, owner):
    row = db.execute("SELECT * FROM usage_baseline WHERE owner=?", (owner,)).fetchone()
    return totals(db, owner, row)


def info(db, p):
    if not p:
        return {"account": None}
    alias = db.execute("SELECT alias FROM membership WHERE owner=?", (p["owner"],)).fetchone()
    stats = {"self": web_totals(db, p["owner"]), "since": None}
    started = db.execute(
        "SELECT started FROM usage_baseline WHERE owner=?", (p["owner"],)
    ).fetchone()
    if started and started[0]:
        stats["since"] = started[0][:16]
    if p["name"] == "本人":
        users = [
            {"name": r["name"], **web_totals(db, r["owner"])}
            for r in db.execute("SELECT * FROM profiles")
        ]
        from .exports import test_usage

        tests = test_usage()
        if tests:
            for u in users:
                if u["name"] == "test":
                    u["name"] = "test（用户）"
            users.append(tests)
        stats["users"] = sorted(users, key=lambda x: -x["total"])
        stats["site"] = {
            "since": db.execute(
                "select substr(min(started),1,16) from usage_baseline"
            ).fetchone()[0],
            **{
                k: sum(x[k] for x in users)
                for k in ("total", "requests", "missing", "yuan")
            },
        }
    return {
        "account": {
            "id": "invite:" + p["name"],
            "name": (alias and alias[0]) or p["name"],
            "local": False,
            "quota": {**quota(db, p), "tokens": stats},
        }
    }
