"""Offline CLI. Only a dedicated scratch database should be supplied."""

import argparse
import json
from pathlib import Path

from agent_core.contracts import Confirm, Display
from runtime_adapters.storage import SQLiteStore

from .app import Example, actor, request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("db", type=Path)
    parser.add_argument("action", choices=["prepare", "confirm", "read"])
    args = parser.parse_args()
    app = Example(SQLiteStore.isolated(args.db))
    who = actor()
    app.seed(who)
    if args.action == "prepare":
        print(json.dumps(app.run(who, request()).data()))
    elif args.action == "confirm":
        t = app.rt.by_client(who, "t1")
        if t.status == "completed":
            print(json.dumps(t.data()))
            return
        p = Display.model_validate(t.result["proposal"])
        pid = app.rt.present(who, t.id, p)
        cmd = Confirm(**p.data(), request_id="final", presentation_id=pid)
        print(json.dumps(app.confirm(who, t.id, cmd).data()))
    else:
        print(json.dumps(app.fetch(who)))


if __name__ == "__main__":
    main()
