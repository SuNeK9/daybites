"""Serve a disposable, loopback-only API fixture for smoke.mjs."""

import json
import socket
import tempfile
from pathlib import Path

import uvicorn

from daybites.database import Sandbox
from daybites.model import Replay, Response
from daybites.web.app import create_app
from daybites.web.storage import provision


def model():
    item = {
        "name": "苹果",
        "meal": "lunch",
        "unit": "g",
        "amount": 100,
        "category": "food",
        "kcal": 53,
        "carbs": 14,
        "protein": 0.3,
        "fat": 0.2,
        "sodiumMg": 1,
        "fiberG": 2.4,
    }
    content = json.dumps({"reply": "请确认", "action": "update", "foods": [item]})
    return Replay([Response(message={"content": content})])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        store = Sandbox(Path(folder))
        code = provision(store, "demo")
        app = create_app(store, model)
        sock.bind(("127.0.0.1", 0))
        print(json.dumps({"port": sock.getsockname()[1], "code": code}), flush=True)
        uvicorn.Server(uvicorn.Config(app, log_level="error")).run(sockets=[sock])
