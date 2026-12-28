"""Two implementations of the same short, serializable unit of work."""

import json
import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing, contextmanager
from copy import deepcopy
from pathlib import Path

from agent_core.contracts import Fault, encode

TABLES = (
    "conversations",
    "tasks",
    "events",
    "turns",
    "runs",
    "steps",
    "proposals",
    "presentations",
    "receipts",
    "requests",
    "reservations",
    "evidence",
    "outbox",
)
MIGRATION = "runtime_v1"


def table_name(name: str):
    if name not in TABLES:
        raise ValueError("unregistered storage collection")
    return "agent_" + name


def install(db: sqlite3.Connection):
    """Caller owns the transaction. No change to user_version or application_id."""
    db.execute(
        "CREATE TABLE IF NOT EXISTS app_schema_migrations (name TEXT PRIMARY KEY, applied INTEGER)"
    )
    if db.execute(
        "SELECT 1 FROM app_schema_migrations WHERE name=?", (MIGRATION,)
    ).fetchone():
        return
    for tag in TABLES:
        table = table_name(tag)
        db.execute(f"""CREATE TABLE {table} (
            owner TEXT NOT NULL, key TEXT NOT NULL, task TEXT NOT NULL,
            expires REAL, payload TEXT NOT NULL, PRIMARY KEY(owner,key)
        )""")
        db.execute(f"CREATE INDEX {table}_task ON {table}(owner,task)")
        db.execute(
            f"CREATE INDEX {table}_ttl ON {table}(expires) WHERE expires IS NOT NULL"
        )
    db.execute("INSERT INTO app_schema_migrations VALUES(?,unixepoch())", (MIGRATION,))


class SQLiteUnit:
    def __init__(self, conn):
        self.conn = conn

    def read(self, table, owner, key):
        row = self.conn.execute(
            f"SELECT payload FROM {table_name(table)} WHERE owner=? AND key=?",
            (owner, key),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, table, owner, key, value, *, task="", expires=None, new=False):
        sql = f"INSERT INTO {table_name(table)} (owner,key,task,expires,payload) VALUES(?,?,?,?,?)"
        if not new:
            sql += (
                " ON CONFLICT(owner,key) DO UPDATE SET task=excluded.task,"
                " expires=excluded.expires,payload=excluded.payload"
            )
        try:
            self.conn.execute(sql, (owner, key, task, expires, encode(value)))
        except sqlite3.IntegrityError as exc:
            raise Fault("duplicate") from exc

    def rows(self, table, owner, task=None):
        sql = f"SELECT payload FROM {table_name(table)} WHERE owner=?"
        params = [owner]
        if task is not None:
            sql += " AND task=?"
            params.append(task)
        return [json.loads(r[0]) for r in self.conn.execute(sql, params)]

    def purge(self, now):
        for tag in TABLES:
            self.conn.execute(f"DELETE FROM {table_name(tag)} WHERE expires<=?", (now,))


class SQLiteStore:
    """Use an application transaction factory to share the commit boundary."""

    def __init__(self, transaction: Callable):
        self._transaction = transaction

    def install(self):
        with self._transaction() as db:
            install(db)

    @contextmanager
    def transaction(self):
        with self._transaction() as db:
            yield SQLiteUnit(db)

    @classmethod
    def isolated(cls, path: Path):
        @contextmanager
        def transaction():
            with closing(sqlite3.connect(path, timeout=10)) as db, db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("BEGIN IMMEDIATE")
                yield db

        store = cls(transaction)
        store.install()
        return store


class MemoryUnit:
    def __init__(self, rows):
        self._rows = rows

    def read(self, table, owner, key):
        row = self._rows.get((table_name(table), owner, key))
        return deepcopy(row[2]) if row else None

    def put(self, table, owner, key, value, *, task="", expires=None, new=False):
        index = (table_name(table), owner, key)
        if new and index in self._rows:
            raise Fault("duplicate")
        self._rows[index] = (task, expires, json.loads(encode(value)))

    def rows(self, table, owner, task=None):
        name = table_name(table)
        return [
            deepcopy(v)
            for (t, o, _), (task_id, _, v) in self._rows.items()
            if t == name and owner == o and (task is None or task == task_id)
        ]

    def purge(self, now):
        for key, (_, expires, _) in list(self._rows.items()):
            if expires is not None and expires <= now:
                del self._rows[key]


class MemoryStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._rows = {}

    @contextmanager
    def transaction(self):
        with self._lock:
            working = deepcopy(self._rows)
            yield MemoryUnit(working)
            self._rows = working
