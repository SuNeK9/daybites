"""Validate an additive upgrade and code rollback entirely on a disposable copy.

Only a completed, on-host backup is accepted. The previous and candidate programs
run in separate interpreters with no network, account names or credentials in logs.
"""

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory


def check(value, label):
    if not value:
        raise ValueError(label)


def connect(file):
    return closing(
        sqlite3.connect(file.resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    )


def verify(db):
    check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "integrity")
    check(not db.execute("PRAGMA foreign_key_check").fetchone(), "foreign keys")


def tables(db, names=None):
    result = {}
    names = names or [
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    for table in names:
        quoted = '"' + table.replace('"', '""') + '"'
        digest = hashlib.sha256()
        n = 0
        for row in db.execute(f"SELECT * FROM {quoted} ORDER BY rowid"):
            digest.update(repr(row).encode("utf-8"))
            n += 1
        result[table] = (n, digest.hexdigest())
    return result


def check_copy(folder, code, new, patch=False):
    sys.path.insert(0, str(code.resolve(strict=True)))
    from daybites.context import summary
    from daybites.web.app import create_app
    from daybites.web.journal import context_state, summarize_month, view
    from daybites.web.production import publish
    from daybites.web.storage import Sandbox, web_totals

    store = Sandbox(folder, production=True)
    if new:
        from daybites.domain.nutrition import daily
        from runtime_adapters.storage import TABLES

        for _ in range(2):
            create_app(store, runtime_config={"runtime_assignment": "v1"})
    else:
        create_app(store)
    projections = hashlib.sha256()

    def capture(data):
        projections.update(
            json.dumps(data, sort_keys=True, allow_nan=False).encode("utf-8")
        )

    days = 0
    with store.connection() as db:
        if new and not patch:
            for table in TABLES:
                check(
                    not db.execute("SELECT 1 FROM agent_" + table).fetchone(),
                    "nonempty migration",
                )
        for owner, data in db.execute("SELECT owner,data FROM profiles ORDER BY owner"):
            state = json.loads(data)
            ctx = context_state(state)
            capture(web_totals(db, owner))
            dates = {e["day"] for e in state["entries"]}
            for d in sorted(dates):
                v = view(state, d)
                capture(v)
                days += 1
                if new:
                    metrics = daily(v["entries"])
                    day = summary(ctx, date.fromisoformat(d))
                    check(day["已知合计"] == metrics["totals"], "daily totals")
                    check(
                        set(day["数据不全"])
                        == {k for k, n in metrics["missing"].items() if n},
                        "daily gaps",
                    )
            for month in sorted({d[:7] for d in dates}):
                capture(summarize_month(month, state["entries"]))
    # A consent-bounded mirror can be rebuilt from the snapshot, including after
    # rollback. Never point the exporter at the production dataset.
    with TemporaryDirectory(dir=folder) as scratch:
        store.export = Path(scratch)
        publish(store)
        for file in sorted(store.export.rglob("*")):
            if file.is_file():
                capture(file.relative_to(store.export).as_posix())
                projections.update(file.read_bytes())
    return {"days": days, "signature": projections.hexdigest()}


def child(folder, code, version):
    path = Path(__file__).resolve()
    command = [
        sys.executable,
        "-I",
        "-B",
        "-X",
        "utf8",
        str(path),
        "--child",
        str(folder),
        str(code.resolve(strict=True)),
        version,
    ]
    proc = subprocess.run(
        command,
        capture_output=True,
        check=False,
        timeout=120,
        env={
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("DAYBITES_", "LAB_", "OPENAI_", "PYTHON"))
        },
    )
    if proc.returncode:
        lines = proc.stderr.decode("utf8", "replace").splitlines()
        failure = lines[-1].partition(":")[0] if lines else "failed"
        raise RuntimeError(
            version + " " + (failure if failure.isidentifier() else "check failed")
        )
    return json.loads(proc.stdout)


def run(snapshot, previous, patch=False):
    source = snapshot.resolve(strict=True)
    check(
        (source / "complete.json").exists() and (source / "verified").is_file(),
        "not a backup",
    )
    with connect(source / "tests.snapshot") as counter:
        verify(counter)
    with TemporaryDirectory(prefix="rehearse-", dir=source) as scratch:
        temp = Path(scratch)
        dest = temp / "journal.sqlite3"
        with (
            connect(source / "main.snapshot") as src,
            closing(sqlite3.connect(dest)) as dst,
        ):
            verify(src)
            before = tables(src)
            src.backup(dst)
        candidate = Path(__file__).resolve().parents[2] / "backend"
        if patch:
            check(any(key.startswith("agent_") for key in before), "missing V2 tables")
            with connect(dest) as db:
                schema = db.execute(
                    "SELECT * FROM sqlite_master ORDER BY name"
                ).fetchall()

        def attempt(code, label):
            result = child(temp, code, "patch" if patch else label)
            if patch:
                with connect(dest) as db:
                    check(
                        schema
                        == db.execute(
                            "SELECT * FROM sqlite_master ORDER BY name"
                        ).fetchall(),
                        "schema changed",
                    )
                    check(before == tables(db), "V2 data changed")
            return result

        v1 = attempt(previous, "old")
        v2 = attempt(candidate, "candidate")
        back = attempt(previous, "rollback")
        check(
            v1 == v2 == back,
            "projection, consent export, counters or rollback mismatch",
        )
        with connect(dest) as db:
            verify(db)
            check(
                before == tables(db, before.keys()), "original table contents changed"
            )
            additions = db.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name LIKE 'agent_%'"
            ).fetchone()[0]
        return {
            "legacy_tables": len(before),
            "runtime_tables": additions,
            "account_days": v1["days"],
            "projections": "match",
            "integrity": "ok",
            "rollback": "ok",
            "consent_exports": "match",
        }


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--child":
        tmp, code, version = sys.argv[2:]
        folder = Path(tmp).resolve(strict=True)
        check(
            folder.name.startswith("rehearse-")
            and (folder.parent / "complete.json").is_file(),
            "not a copy",
        )

        def deny_net(event, args):
            if event in {"socket.connect", "socket.getaddrinfo", "socket.bind"}:
                raise PermissionError("offline")

        sys.addaudithook(deny_net)
        print(
            json.dumps(
                check_copy(
                    folder,
                    Path(code),
                    version in ("candidate", "patch"),
                    version == "patch",
                )
            )
        )
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("snapshot", type=Path)
        parser.add_argument("previous_backend", type=Path)
        parser.add_argument("--patch", action="store_true")
        args = parser.parse_args()
        print(json.dumps(run(args.snapshot, args.previous_backend, args.patch)))
