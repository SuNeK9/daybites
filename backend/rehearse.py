"""Offline migration rehearsal. Only accepts a standalone snapshot; discards the target."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from daybites.web.journal import empty, summarize_month, view
from daybites.web.storage import Sandbox, provision, setup, web_totals


def check(ok):
    if not ok:
        raise ValueError("snapshot mismatch")


def replay(src, store, *, live_names=False):
    setup(store)
    check(src.execute("pragma integrity_check").fetchall() == [("ok",)])
    check(not src.execute("pragma foreign_key_check").fetchall())
    fields = (
        "ledgers",
        "requests",
        "analysis_usage",
        "analysis_bonus",
        "token_usage",
        "feedback",
        "feedback_images",
    )
    counts = {k: src.execute(f"select count(*) from {k}").fetchone()[0] for k in fields}
    check(counts["ledgers"] > 0)
    has_refs = src.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='feedback_references'"
    ).fetchone()
    refs = (
        {
            rid: (version, at)
            for rid, version, at in src.execute(
                "SELECT record_id,version,referenced_at FROM feedback_references"
            )
        }
        if has_refs
        else {}
    )
    counts["references"] = len(refs)
    # Keep legacy metadata outside the public API. Never enable the old undo action.
    with store.transaction() as dst:
        dst.execute("create table legacy_undo(owner text primary key, payload text)")
        dst.execute(
            "create table legacy_feedback(owner text, id text, created text, version text, at text, primary key(owner,id))"
        )
    cols = {row[1] for row in src.execute("pragma table_info(token_usage)")}
    voice_cols = (
        "voice_input,voice_output" if {"voice_input", "voice_output"} <= cols else "0,0"
    )
    accounts = set()
    for table in fields[:-1]:
        accounts.update(
            r[0] for r in src.execute(f"select distinct account from {table}")
        )
    totals = {
        "accounts": len(accounts),
        "entries": 0,
        "products": 0,
        "dishes": 0,
        "days": 0,
        "tokens": 0,
    }
    for index, account in enumerate(sorted(accounts)):
        row = src.execute(
            "select data from ledgers where account=?", (account,)
        ).fetchone()
        original = json.loads(row[0]) if row else {"ledger": empty()}
        username = account.removeprefix("invite:") if live_names else f"fixture-{index}"
        if live_names:
            check(account.startswith("invite:"))
        provision(store, username, ledger=original)
        with store.transaction() as dst:
            owner, data = dst.execute(
                "select owner,data from profiles where name=?", (username,)
            ).fetchone()
            if original.get("undo") is not None:
                dst.execute(
                    "insert into legacy_undo values(?,?)",
                    (owner, json.dumps(original["undo"])),
                )
                check(
                    json.loads(
                        dst.execute(
                            "select payload from legacy_undo where owner=?", (owner,)
                        ).fetchone()[0]
                    )
                    == original["undo"]
                )
            saved = json.loads(data)
            check(saved == {**empty(), **original["ledger"]})
            for key in ["entries", "products", "dishes"]:
                totals[key] += len(saved[key])
            for day in {item["day"] for item in saved["entries"]}:
                subset = [e for e in saved["entries"] if e["day"] == day]
                check(view(saved, day)["entries"] == subset)
                summary = summarize_month(day[:7], saved["entries"])["days"]
                meals = [
                    e["nutrition"]["kcal"] for e in subset if e["status"] == "recorded"
                ]
                known = [v for v in meals if v is not None]
                if meals:
                    check(
                        summary[day]
                        == {
                            "kcal": sum(known) if known else None,
                            "partial": bool(known and None in meals),
                        }
                    )
                else:
                    check(day not in summary)
                totals["days"] += 1
            for table, target, cols in (
                ("analysis_usage", "reservations", "day,count"),
                ("analysis_bonus", "bonus", "day,extra"),
            ):
                rows = src.execute(
                    f"select {cols} from {table} where account=? order by day",
                    (account,),
                ).fetchall()
                dst.executemany(
                    f"insert into {target} values(?,?,?)", [(owner, *r) for r in rows]
                )
                check(
                    [
                        tuple(r)[1:]
                        for r in dst.execute(
                            f"select * from {target} where owner=? order by day",
                            (owner,),
                        )
                    ]
                    == rows
                )
            # Old receipts lack payload hashes. Refuse replay instead of recording twice.
            for (rid,) in src.execute(
                "select id from requests where account=?", (account,)
            ):
                dst.execute("insert into mutations values(?,?,'legacy')", (owner, rid))
            for rowid, rid, msg, created in src.execute(
                "select row_id,id,message,created_at from feedback where account=?",
                (account,),
            ):
                meta = (owner, rid, created, *refs.pop(rowid, (None, None)))
                dst.execute("insert into legacy_feedback values(?,?,?,?,?)", meta)
                check(
                    tuple(
                        dst.execute(
                            "select * from legacy_feedback where owner=? and id=?",
                            (owner, rid),
                        ).fetchone()
                    )
                    == meta
                )
                dst.execute("insert into feedback values(?,?,?)", (owner, rid, msg))
                check(
                    dst.execute(
                        "select text from feedback where owner=? and id=?", (owner, rid)
                    ).fetchone()[0]
                    == msg
                )
                images = src.execute(
                    "select jpeg from feedback_images where feedback_id=? order by rowid",
                    (rowid,),
                ).fetchall()
                for i, (blob,) in enumerate(images):
                    dst.execute(
                        "insert into feedback_images values(?,?,?,?)",
                        (owner, rid, i, blob),
                    )
                check(
                    [
                        tuple(r)
                        for r in dst.execute(
                            "select jpeg from feedback_images where owner=? and id=? order by position",
                            (owner, rid),
                        )
                    ]
                    == images
                )
            usage = src.execute(
                f"select input,cached,output,missing,metered,started,{voice_cols} from token_usage where account=?",
                (account,),
            ).fetchone()
            if usage:
                dst.execute(
                    "insert into usage_baseline values(?,?,?,?,?,?,?,?,?)",
                    (owner, *usage),
                )
                result = web_totals(dst, owner)
                check(
                    tuple(
                        result[k]
                        for k in ("input", "cached", "output", "missing", "requests")
                    )
                    == usage[:5]
                )
                totals["tokens"] += result["total"]
    check(not refs)
    with store.connection() as dst:
        for key, target in zip(
            fields[1:],
            (
                "mutations",
                "reservations",
                "bonus",
                "usage_baseline",
                "feedback",
                "feedback_images",
            ),
            strict=True,
        ):
            check(
                dst.execute(f"select count(*) from {target}").fetchone()[0]
                == counts[key]
            )
        check(dst.execute("pragma integrity_check").fetchone()[0] == "ok")
        check(not dst.execute("pragma foreign_key_check").fetchall())
    return {**counts, **totals}


def run(path):
    path = path.resolve(strict=True)
    for suffix in ("-wal", "-journal"):
        side = Path(str(path) + suffix)
        if side.exists() and side.stat().st_size:
            raise ValueError("use a standalone SQLite backup")
    with (
        TemporaryDirectory() as folder,
        closing(
            sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as src,
    ):
        src.execute("PRAGMA trusted_schema=OFF")
        return replay(src, Sandbox(Path(folder)))


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]))))
