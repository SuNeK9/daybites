"""Production settings, signed-in profiles and derived research exports."""

import json
import os
import sqlite3
import threading
from contextlib import closing
from hashlib import sha256
from pathlib import Path

from ..context import encode
from ..database import summarize
from .contributions import safe_note

lock = threading.Lock()


def test_usage():
    path = os.getenv("DAYBITES_PY_COUNTERS")
    if not path:
        return None
    with closing(sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        baseline = db.execute("""select sum(input) input,sum(cached) cached,sum(output) output,sum(missing) missing,
          sum(metered) metered,sum(case when source='voice' then input else 0 end) voice_input,
          sum(case when source='voice' then output else 0 end) voice_output from counters having count(*)>0""").fetchone()
    if not baseline:
        return None
    return {"name": "test", **summarize((0, 0, 0, 0, 0, 0, 0), baseline)}


def publish(store):
    """Only mirror consented final records. SQLite remains authoritative."""
    root = getattr(store, "export", None)
    if not root:
        return
    with lock, store.connection() as db:
        db.execute("BEGIN")
        files = set()
        partitions = {}
        for row in db.execute("""select c.*,p.data from contributions c join accounts a using(owner)
              join profiles p using(owner) where c.epoch=a.epoch order by c.rowid"""):
            o = json.loads(row["payload"])
            items = {e["id"]: e for e in json.loads(row["data"])["entries"]}
            labels = [
                {
                    k: items[i].get(k)
                    for k in (
                        "day",
                        "meal",
                        "name",
                        "amount",
                        "unit",
                        "nutrition",
                        "source",
                        "note",
                        "explicitAmount",
                    )
                }
                for i in o["ids"]
            ]
            for item in labels:
                item["note"] = safe_note(item, o["corrected"])
            day = labels[0]["day"]
            from datetime import date

            date.fromisoformat(day)
            import uuid

            sid = str(uuid.UUID(row["id"]))
            pictures = []
            for i, img in enumerate(o["images"]):
                rel = f"images/{day.replace('-', '/')}/meal_{sid}/{i + 1:02}.jpg"
                path = root / rel
                files.add(path)
                if not path.exists():
                    data = db.execute(
                        "select jpeg from sample_images where owner=? and batch=? and position=? and expires is null",
                        (row["owner"], sid, i),
                    ).fetchone()[0]
                    path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = path.with_suffix(".tmp")
                    tmp.write_bytes(data)
                    tmp.replace(path)
                pictures.append(dict(img, path=rel))
            kind = "images" if pictures else "text"
            sample = {
                "id": sid,
                "user": sha256(row["epoch"].encode()).hexdigest(),
                "kind": kind,
                "items": labels,
                "images": pictures,
                "original_input": o["original"],
                "corrections": o["corrections"],
                "manual_edits": o["manual"],
                "corrected": o["corrected"],
                "model": o["model"],
                "finalText": "、".join(x["name"] for x in labels),
            }
            partitions.setdefault(
                root / "annotations" / kind / (day + ".jsonl"), []
            ).append(encode(sample))
        for path, lines in partitions.items():
            files.add(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text("\n".join(lines) + "\n", encoding="utf8")
            tmp.replace(path)
        for pattern in ("annotations/*/*.jsonl", "images/*/*/*/meal_*/*.jpg"):
            for path in root.glob(pattern):
                if path not in files:
                    path.unlink()
