"""Take independent snapshots, verify the import and run a single loopback worker."""

import hmac
import json
import os
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from daybites.context import encode
from daybites.lab import digest
from daybites.schema import Turn
from daybites.web.media import collection
from daybites.web.production import configure, profiles, server
from daybites.web.storage import Sandbox
from rehearse import check, replay


def snapshot(path, target):
    check(not target.exists())
    with (
        closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as src,
        closing(sqlite3.connect(target)) as dst,
    ):
        src.backup(dst)
        check(dst.execute("pragma integrity_check").fetchone()[0] == "ok")


def migrate(root, folder):
    path = configure(root)
    folder.mkdir(parents=True, exist_ok=False)
    samples = Path(os.environ["DAYBITES_DATASET_DIR"])
    for name, source in [
        ("journal", path),
        ("chat", Path(str(path) + ".chat")),
        ("index", samples / "index.sqlite"),
        ("tests", Path(str(path) + ".tests.sqlite")),
    ]:
        snapshot(source, folder / (name + ".bak"))
    store = Sandbox(folder, production=True)
    with closing(sqlite3.connect(folder / "journal.bak")) as src:
        stats = replay(src, store, live_names=True)
    profiles(store)
    with (
        store.transaction() as db,
        closing(sqlite3.connect(folder / "index.bak")) as ds,
        closing(sqlite3.connect(folder / "chat.bak")) as chat,
    ):
        code = {
            "invite:" + r["name"]: r["owner"]
            for r in db.execute("select * from profiles")
        }
        salt = ds.execute("select secret from salt where id=1").fetchone()[0]
        epochs = {}
        for acct, owner in code.items():
            grant = ds.execute(
                "select epoch,exists(select 1 from wording_grants w where w.epoch=g.epoch) from grants g where owner=?",
                (hmac.digest(salt, acct.encode(), "sha256").hex(),),
            ).fetchone()
            if grant:
                epochs[grant[0]] = owner
                db.execute(
                    "update accounts set epoch=?,wording=? where owner=?",
                    (*grant, owner),
                )
        check(len(epochs) == ds.execute("select count(*) from grants").fetchone()[0])
        now = time.time() * 1000
        for acct, day, i, body, expires in chat.execute(
            "select * from turns where expires>? order by rowid", (now,)
        ):
            Turn.model_validate_json(body)
            db.execute(
                "insert into chat values(?,?,?,?,?)",
                (code[acct], day, i, body, expires // 1000),
            )
        for acct, day, i, n, blob, expires in chat.execute(
            "select * from chat_photos where expires>?", (now,)
        ):
            db.execute(
                "insert into media values(?,?,?,?,?,?)",
                (code[acct], day, i, n, blob, expires // 1000),
            )
        tables = {
            r[0]
            for r in ds.execute("select name from sqlite_master where type='table'")
        }
        if "samples_references" in tables:
            db.execute(
                "create table legacy_sample_refs(id text primary key,version text,at text)"
            )
            db.executemany(
                "insert into legacy_sample_refs values(?,?,?)",
                ds.execute(
                    "select record_id,version,referenced_at from samples_references"
                ),
            )
        reviews = {}
        for sid, epoch, links, payload in ds.execute(
            "select id,epoch,links,payload from samples order by rowid"
        ):
            owner = epochs[epoch]
            obj = json.loads(payload)
            images = []
            for idx, img in enumerate(obj.get("images", [])):
                filename = (samples / img["path"]).resolve()
                check(
                    filename.is_relative_to(samples.resolve() / "images")
                    and filename.name == f"{idx + 1:02}.jpg"
                )
                data = filename.read_bytes()
                check(data.startswith(b"\xff\xd8"))
                db.execute(
                    "insert into sample_images values(?,?,?,?,null)",
                    (owner, sid, idx, data),
                )
                images.append({k: img[k] for k in ("width", "height", "role")})
            ids = json.loads(links)
            corrected = bool(obj.get("corrected"))
            record = {
                "ids": ids,
                "images": images,
                "original": obj.get("original_input")
                if obj.get("schema") == 2
                else None
                if corrected
                else obj.get("input"),
                "manual": obj.get("manual_edits", []),
                "corrections": obj.get("corrections", []),
                "model": obj.get("model"),
                "corrected": corrected,
            }
            db.execute(
                "insert into contributions values(?,?,?,?)",
                (owner, epoch, sid, encode(record)),
            )
            if "reviews" in tables:
                rev = ds.execute(
                    "select state from reviews where id=? and version=?",
                    (sid, digest(payload)),
                ).fetchone()
                if rev:
                    reviews[sid] = rev[0]
        report = collection(db, {})
        check(
            report["total"] == ds.execute("select count(*) from samples").fetchone()[0]
        )
        check(
            report["imageCount"]
            == db.execute("select count(*) from sample_images").fetchone()[0]
        )
        for page in range(1, report["pages"] + 1):
            for row in collection(db, {"page": page})["rows"]:
                if row["id"] in reviews:
                    db.execute(
                        "insert into reviews values(?,?,?)",
                        (row["id"], row["version"], reviews[row["id"]]),
                    )
        stats.update(
            samples=report["total"],
            images=report["imageCount"],
            grants=len(epochs),
            chat=db.execute("select count(*) from chat").fetchone()[0],
        )
        check(db.execute("pragma integrity_check").fetchone()[0] == "ok")
        check(not db.execute("pragma foreign_key_check").fetchall())
    (folder / "verified").write_text(json.dumps(stats))
    print(stats)


if __name__ == "__main__":
    root = Path(sys.argv[2]).resolve()
    folder = Path(sys.argv[3]).resolve()
    if sys.argv[1] == "migrate":
        migrate(root, folder)
    elif sys.argv[1] == "serve":
        server(root, folder, int(sys.argv[4]))
