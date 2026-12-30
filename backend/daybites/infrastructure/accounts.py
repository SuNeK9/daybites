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

ADMIN_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS site_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
)
SQL = (
    """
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
"""
    + ADMIN_SCHEMA
    + """;
CREATE TABLE IF NOT EXISTS attempts(at INTEGER);
COMMIT;
"""
)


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


def has_table(db, table_name):
    return bool(
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
    )


def configured_admin_owner(db):
    if not has_table(db, "site_meta"):
        return None
    row = db.execute("SELECT value FROM site_meta WHERE key='admin_owner'").fetchone()
    return row[0] if row and row[0] else None


def is_active_account(db, owner):
    if not owner:
        return False
    row = db.execute(
        """SELECT 1 FROM profiles p
        JOIN accounts a USING(owner)
        LEFT JOIN membership m USING(owner)
        WHERE p.owner=? AND a.login_hash NOT LIKE 'disabled:%'
          AND coalesce(m.active, 1)=1""",
        (owner,),
    ).fetchone()
    return bool(row)


def admin_owner(db):
    owner = configured_admin_owner(db)
    return owner if is_active_account(db, owner) else None


def has_valid_admin(db):
    return admin_owner(db) is not None


def is_admin(db, owner):
    return bool(owner) and owner == admin_owner(db)


def _write_admin_meta(db, owner):
    db.execute(ADMIN_SCHEMA)
    db.execute(
        """INSERT INTO site_meta(key,value) VALUES('admin_owner',?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
        (owner,),
    )
    db.execute(
        """INSERT INTO site_meta(key,value) VALUES('auth_schema_version','1')
        ON CONFLICT(key) DO UPDATE SET value=excluded.value"""
    )


def set_admin(store, identifier, *, by_owner=False):
    key = (identifier or "").strip()
    require(bool(key), "请指定目标账号")
    column = "p.owner" if by_owner else "p.name"
    with store.transaction() as db:
        row = db.execute(
            f"""SELECT p.owner, p.name, a.login_hash, coalesce(m.active, 1) AS active
            FROM profiles p
            JOIN accounts a USING(owner)
            LEFT JOIN membership m USING(owner)
            WHERE {column}=? COLLATE BINARY""",
            (key,),
        ).fetchone()
        require(row, "目标账号不存在", 404)
        require(
            not row["login_hash"].startswith("disabled:") and row["active"] == 1,
            "目标账号已停用或不可登录，无法设为管理员",
            409,
        )
        previous = configured_admin_owner(db)
        _write_admin_meta(db, row["owner"])
        return {"owner": row["owner"], "name": row["name"], "previous": previous}


def migrate_legacy_admin(store, *, legacy_name="本人"):
    with store.transaction() as db:
        existing = configured_admin_owner(db)
        if existing:
            require(
                is_active_account(db, existing),
                "当前已配置的管理员账号缺失或不可登录，请核对后使用 set-admin 修复",
                409,
            )
            row = db.execute(
                "SELECT name FROM profiles WHERE owner=?", (existing,)
            ).fetchone()
            return {
                "status": "already_migrated",
                "owner": existing,
                "name": row["name"] if row else "",
            }
        row = db.execute(
            """SELECT p.owner, p.name, a.login_hash, coalesce(m.active, 1) AS active
            FROM profiles p
            JOIN accounts a USING(owner)
            LEFT JOIN membership m USING(owner)
            WHERE p.name=? COLLATE BINARY""",
            (legacy_name,),
        ).fetchone()
        require(
            row,
            f"未找到旧管理员账号「{legacy_name}」，已停止自动授权；请先核对账号并用 set-admin 指定",
            404,
        )
        require(
            not row["login_hash"].startswith("disabled:") and row["active"] == 1,
            f"旧管理员账号「{legacy_name}」已停用或不可登录，已停止自动授权；请先恢复或用 set-admin 指定其他账号",
            409,
        )
        _write_admin_meta(db, row["owner"])
        return {"status": "migrated", "owner": row["owner"], "name": row["name"]}


def admin_status(store):
    with store.connection() as db:
        configured = configured_admin_owner(db)
        valid = admin_owner(db)
        row = (
            db.execute(
                "SELECT name FROM profiles WHERE owner=?", (configured,)
            ).fetchone()
            if configured
            else None
        )
        version = (
            db.execute(
                "SELECT value FROM site_meta WHERE key='auth_schema_version'"
            ).fetchone()
            if has_table(db, "site_meta")
            else None
        )
        pending = db.execute(
            "SELECT count(*) FROM applications WHERE rejected IS NULL"
        ).fetchone()[0]
        return {
            "migrationRequired": not has_table(db, "site_meta"),
            "configured": bool(configured),
            "valid": bool(valid),
            "owner": configured,
            "name": row["name"] if row else None,
            "schemaVersion": version[0] if version else None,
            "pendingApplications": pending,
        }


def provision(store, username, limit=20, ledger=None, *, admin=False):
    setup(store)
    username = name(username)
    require(limit is None or (type(limit) is int and 0 < limit <= 100))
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
        if admin:
            require(
                configured_admin_owner(db) is None,
                "管理员已初始化，如需变更请使用 set-admin 转交",
                409,
            )
        db.execute(
            "INSERT INTO accounts(owner,login_hash) VALUES(?,?)",
            (owner, login_hash(code)),
        )
        db.execute(
            "INSERT INTO profiles VALUES(?,?,?,?)",
            (owner, username, encode(data), limit),
        )
        if admin:
            _write_admin_meta(db, owner)
    return code


def today():
    return datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()


def purge(db):
    now = int(time.time())
    for table in ("chat", "letters", "media", "staging", "sessions", "sample_images"):
        db.execute(f"DELETE FROM {table} WHERE expires<=?", (now,))
    if has_table(db, "applications"):
        db.execute(
            "DELETE FROM applications WHERE rejected IS NOT NULL AND rejected < ?",
            (now - 7 * 86400,),
        )
    # V1 traffic must also retire V2 data if assignment has been turned off.
    if has_table(db, "agent_tasks"):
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
    alias = db.execute(
        "SELECT alias FROM membership WHERE owner=?", (p["owner"],)
    ).fetchone()
    stats = {"self": web_totals(db, p["owner"]), "since": None}
    started = db.execute(
        "SELECT started FROM usage_baseline WHERE owner=?", (p["owner"],)
    ).fetchone()
    if started and started[0]:
        stats["since"] = started[0][:16]
    admin = is_admin(db, p["owner"])
    if admin:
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
            "capabilities": {
                "members": admin,
                "dataset": admin,
                "siteUsage": admin,
            },
            "quota": {**quota(db, p), "tokens": stats},
        }
    }
