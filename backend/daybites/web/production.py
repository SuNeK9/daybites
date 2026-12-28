"""Load production settings and start the single-writer service."""

import os
from pathlib import Path

from ..database import Sandbox
from ..infrastructure.exports import publish, test_usage
from .compat import invites, login_hash
from .storage import provision, setup


def configure(root):
    from dotenv import dotenv_values

    config = dotenv_values(root / "config" / "production.env", interpolate=False)
    for k, v in config.items():
        if v and k.startswith(("DAYBITES_", "LAB_")):
            os.environ[k] = v
    if not config["DAYBITES_PUBLIC_ORIGIN"].startswith("https://") or not config.get(
        "DAYBITES_OWNER_SESSION_KEY"
    ):
        raise RuntimeError("invalid production config")
    os.environ.update(
        DAYBITES_PY_KEY=config["LAB_API_KEY"],
        DAYBITES_PY_MODEL=config["LAB_MODEL"],
        DAYBITES_PY_LIVE="1",
        DAYBITES_PY_OFFICIAL="1",
        DAYBITES_ANDROID_DIR=str(root / "android-release"),
    )
    if config.get("HTTPS_PROXY"):
        os.environ["DAYBITES_PY_PROXY"] = config["HTTPS_PROXY"]
    invites()
    return Path(config["DAYBITES_DB_PATH"])


def profiles(store):
    setup(store)
    codes = invites()
    with store.connection() as db:
        names = {r[0] for r in db.execute("select name from profiles")}
    for name in codes.keys() - names:
        provision(store, name)
    with store.transaction() as db:
        for owner, name, old in db.execute(
            "select owner,name,login_hash from profiles join accounts using(owner) WHERE owner NOT IN (SELECT owner FROM membership WHERE registered=1)"
        ).fetchall():
            new = login_hash(codes[name]) if name in codes else "disabled:" + owner
            if new != old:
                db.execute("DELETE FROM sessions WHERE owner=?", (owner,))
                db.execute(
                    "UPDATE accounts SET login_hash=? WHERE owner=?", (new, owner)
                )
            limit = (
                None
                if "invite:" + name == os.getenv("DAYBITES_AI_UNLIMITED_ACCOUNT")
                else int(os.getenv("DAYBITES_AI_DAILY_LIMIT", "20"))
            )
            db.execute("update profiles set daily=? where owner=?", (limit, owner))


def server(root, folder, port):
    import uvicorn

    from .app import create_app

    source = configure(root)
    if (
        not (folder / "journal.sqlite3").is_file()
        or not (folder / "verified").is_file()
    ):
        raise RuntimeError("migration incomplete")
    store = Sandbox(folder, production=True)
    profiles(store)
    store.export = Path(os.environ["DAYBITES_DATASET_DIR"]) / ("python-" + folder.name)
    os.environ["DAYBITES_PY_COUNTERS"] = str(source) + ".tests.sqlite"
    publish(store)
    uvicorn.run(
        create_app(store, runtime_config=root / "config" / "runtime-v2.json"),
        host="127.0.0.1",
        port=port,
        access_log=False,
        proxy_headers=False,
    )


__all__ = ["configure", "profiles", "publish", "server", "test_usage"]
