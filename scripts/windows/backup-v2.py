"""Take an on-host, administrator-only snapshot. Never restores or writes live data."""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def check_db(db):
    if db.execute("pragma integrity_check").fetchall() != [("ok",)]:
        raise RuntimeError("integrity check")
    if db.execute("pragma foreign_key_check").fetchone() is not None:
        raise RuntimeError("foreign key check")


def backup_db(source, destination):
    if destination.exists():
        raise FileExistsError(destination)
    with (
        closing(
            sqlite3.connect(source.resolve(strict=True).as_uri() + "?mode=ro", uri=True)
        ) as src,
        closing(sqlite3.connect(destination)) as dst,
    ):
        src.backup(dst, pages=256)
        check_db(dst)


def snapshot(root, release):
    if os.name != "nt" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{1,62}", release):
        raise ValueError("expected host-local Windows release id")
    root = root.resolve(strict=True)
    if root != Path(r"C:\DayBites"):
        raise ValueError("unexpected service root")
    target = root / "maintenance" / release
    if target.parent.resolve() != target.parent:
        raise ValueError("invalid snapshot parent")
    target.mkdir(parents=True)
    subprocess.run(
        [
            "icacls",
            str(target),
            "/inheritance:r",
            "/grant:r",
            "*S-1-5-32-544:(OI)(CI)F",
            "*S-1-5-18:(OI)(CI)F",
        ],
        check=True,
        capture_output=True,
    )
    # Do not put secrets in generated commands, task output, or the repository.
    for task in ("DayBites-App", "DayBites-API", "DayBites-Tunnel"):
        exported = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$ErrorActionPreference='Stop'; Export-ScheduledTask -TaskName "
                + task
                + " | Out-File -Encoding Unicode -LiteralPath '"
                + str(target / (task + ".xml"))
                + "'",
            ],
            check=True,
            capture_output=True,
        )
        if exported.stderr or not (target / (task + ".xml")).stat().st_size:
            raise RuntimeError("task export failed")
    config = root / "config"
    for name in ("production.env", "frontend.env", "runtime-v2.json"):
        if name != "runtime-v2.json" or (config / name).exists():
            shutil.copyfile(config / name, target / name)
    live = root / "data" / "py-live"
    shutil.copyfile(live / "verified", target / "verified")
    backup_db(live / "journal.sqlite3", target / "main.snapshot")
    backup_db(root / "data" / "journal.sqlite.tests.sqlite", target / "tests.snapshot")
    stamp = {
        "release": release,
        "build": (root / "web-py6/.next/BUILD_ID").read_text().strip(),
        "verified": True,
    }
    (target / "complete.json").write_text(json.dumps(stamp), encoding="utf-8")
    return stamp


if __name__ == "__main__":
    print(json.dumps(snapshot(Path.cwd(), sys.argv[1])))
