"""Approval queue and membership changes. Never return credential hashes."""

import os
import re
import secrets
import time
import unicodedata

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from ..context import encode
from ..domain.journal import empty
from .compat import login_hash
from .journal import require, uid
from .storage import identity


class Application(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=24)
    note: str = Field(min_length=1, max_length=160)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["approve", "reject", "rename", "disable", "enable"]
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(default="", max_length=24)
    revision: int = Field(default=0, ge=0)


def nickname(value):
    value = unicodedata.normalize("NFKC", value).strip()
    require(
        re.fullmatch(r"[\w· -]{1,24}", value)
        and value not in {"本人", "管理员", "系统", "食迹"}
        and value.lower() not in {"admin", "daybites"},
        "请使用 1–24 位普通昵称，不能使用系统保留名称",
    )
    return value


def check_status(db, credential):
    row = db.execute(
        "SELECT rejected FROM applications WHERE credential=?", (credential,)
    ).fetchone()
    if row:
        require(not row[0], "申请未通过，可重新申请", 403)
        require(False, "申请待审批，请稍后用同一登录码再试", 403)


def check_active(db, owner):
    require(
        not db.execute(
            "SELECT 1 FROM membership WHERE owner=? AND active=0", (owner,)
        ).fetchone(),
        "账号已停用，请联系管理员",
        403,
    )


def roster(db):
    pending = db.execute(
        "SELECT id,name,note,created FROM applications WHERE rejected IS NULL ORDER BY created"
    )
    members = db.execute("""SELECT p.owner AS id,p.name AS original,coalesce(m.alias,p.name) AS name,
        coalesce(m.active,1) AS active,coalesce(m.revision,0) AS revision
        FROM profiles p JOIN accounts a USING(owner) LEFT JOIN membership m USING(owner)
        WHERE p.name!='本人' AND a.login_hash NOT LIKE 'disabled:%' ORDER BY active DESC,p.rowid DESC""")
    return {
        "pending": [dict(x) for x in pending],
        "members": [dict(x) for x in members],
    }


def available(db, value, owner=""):
    taken = db.execute(
        """SELECT 1 FROM profiles p LEFT JOIN membership m USING(owner)
        WHERE p.owner<>? AND (p.name=? COLLATE NOCASE OR m.alias=? COLLATE NOCASE)""",
        (owner, value, value),
    ).fetchone()
    require(not taken, "昵称已使用，请修改后再保存", 409)


def decide(db, change):
    row = db.execute(
        "SELECT * FROM applications WHERE id=? AND rejected IS NULL", (change.id,)
    ).fetchone()
    require(row, "该申请已处理，请刷新", 409)
    if change.action == "reject":
        db.execute(
            "UPDATE applications SET rejected=?,name='',note='' WHERE id=?",
            (int(time.time()), change.id),
        )
        return
    value = nickname(change.name or row["name"])
    available(db, value)
    owner = uid()
    db.execute(
        "INSERT INTO accounts(owner,login_hash) VALUES(?,?)", (owner, row["credential"])
    )
    db.execute(
        "INSERT INTO profiles(owner,name,data,daily) VALUES(?,?,?,?)",
        (
            owner,
            value,
            encode(empty()),
            int(os.getenv("DAYBITES_AI_DAILY_LIMIT", "20")),
        ),
    )
    db.execute("INSERT INTO membership(owner,registered) VALUES(?,1)", (owner,))
    db.execute("DELETE FROM applications WHERE id=?", (change.id,))


def modify(db, change):
    owner = change.id
    row = db.execute("SELECT name FROM profiles WHERE owner=?", (owner,)).fetchone()
    require(row and row[0] != "本人", "无法修改此账号", 403)
    db.execute("INSERT OR IGNORE INTO membership(owner) VALUES(?)", (owner,))
    if change.action == "rename":
        alias = nickname(change.name)
        available(db, alias, owner)
        db.execute("UPDATE membership SET alias=? WHERE owner=?", (alias, owner))
    else:
        active = change.action == "enable"
        db.execute("UPDATE membership SET active=? WHERE owner=?", (active, owner))
        if not active:
            db.execute("DELETE FROM sessions WHERE owner=?", (owner,))
    updated = db.execute(
        "UPDATE membership SET revision=revision+1 WHERE owner=? AND revision=?",
        (owner, change.revision),
    )
    require(updated.rowcount == 1, "名单有变化，请刷新后再操作", 409)


def register(app, store, token):
    @app.post("/api/applications")
    def apply(req: Request, form: Application):
        value = nickname(form.name)
        note = form.note.strip()
        require(
            note and all(c.isprintable() or c == "\n" for c in note),
            "请填写简短申请说明",
        )
        address = (
            req.headers.get("cf-connecting-ip")
            if os.getenv("DAYBITES_PUBLIC_ORIGIN", "").startswith("https://")
            else None
        )
        source = login_hash(
            "signup/" + (address or (req.client.host if req.client else "local"))
        )
        now = int(time.time())
        code = secrets.token_urlsafe(24)
        with store.transaction() as db:
            db.execute(
                "DELETE FROM applications WHERE rejected < ?", (now - 7 * 86400,)
            )
            count = db.execute(
                "SELECT count(*) FROM applications WHERE created>? AND source=?",
                (now - 3600, source),
            ).fetchone()[0]
            require(
                count < 5
                and db.execute(
                    "SELECT count(*) FROM applications WHERE rejected IS NULL"
                ).fetchone()[0]
                < 200,
                "申请较多，请稍后再试",
                429,
            )
            db.execute(
                "INSERT INTO applications(id,name,note,credential,created,source) VALUES(?,?,?,?,?,?)",
                (uid(), value, note, login_hash(code), now, source),
            )
        return {"code": code}

    def admin(db, req):
        require(identity(db, token(req))["name"] == "本人", "仅管理员可操作", 403)

    @app.get("/api/members")
    def read_members(req: Request):
        with store.transaction() as db:
            admin(db, req)
            return roster(db)

    @app.post("/api/members")
    def update_members(req: Request, change: Change):
        with store.transaction() as db:
            admin(db, req)
            if change.action in ("approve", "reject"):
                decide(db, change)
            else:
                modify(db, change)
            return roster(db)
