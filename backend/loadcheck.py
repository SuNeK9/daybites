"""Bounded loopback-only load check. No model, external HTTP, or existing database."""

import asyncio
import json
import socket
import tempfile
import time
from pathlib import Path

import httpx
import uvicorn

from daybites.database import Sandbox
from daybites.web.app import create_app
from daybites.web.storage import provision, today, uid


async def exercise(url, code):
    day = today()
    ledger = f"/api/ledger?day={day}"
    async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=10) as c:
        (await c.post("/api/session", json={"code": code})).raise_for_status()
        limit = asyncio.Semaphore(24)
        latencies = []

        async def send(i):
            async with limit:
                start = time.perf_counter()
                if i % 4 == 0:
                    m = {
                        "kind": "save",
                        "requestId": shared if i % 8 == 0 else uid(),
                        "day": day,
                        "meal": "lunch",
                        "status": "recorded",
                        "changes": [
                            {
                                "entryId": None,
                                "food": {
                                    "name": "苹果" if i % 8 == 0 else uid(),
                                    "amount": 100,
                                    "unit": "g",
                                    "category": "food",
                                    "weight": "unknown",
                                    "note": "",
                                    "source": "manual",
                                    "explicitAmount": True,
                                    "nutrition": {
                                        "kcal": 53,
                                        "carbs": 14,
                                        "fat": 0.2,
                                        "protein": 0.3,
                                    },
                                },
                            }
                        ],
                    }
                    r = await c.post(ledger, json=m)
                else:
                    r = await c.get(
                        [
                            ledger,
                            "/api/session",
                            "/api/history?month=" + day[:7],
                            ledger,
                        ][i % 4]
                    )
                latencies.append((time.perf_counter() - start) * 1000)
                r.raise_for_status()

        shared = uid()
        start = time.perf_counter()
        await asyncio.gather(*(send(i) for i in range(480)))
        elapsed = time.perf_counter() - start
        entries = (await c.get(ledger)).raise_for_status().json()["entries"]
        if len(entries) != 61 or len({e["id"] for e in entries}) != 61:
            raise RuntimeError("lost or duplicate writes")
        print(
            json.dumps(
                {
                    "requests": len(latencies),
                    "entries": len(entries),
                    "rps": round(480 / elapsed),
                    "p95_ms": round(sorted(latencies)[455], 1),
                    "max_ms": round(max(latencies), 1),
                }
            )
        )


async def run(sock, store, code):
    server = uvicorn.Server(uvicorn.Config(create_app(store), log_level="error"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(30):
            while not server.started:
                if task.done():
                    raise RuntimeError("startup failed")
                await asyncio.sleep(0.01)
            await exercise(f"http://127.0.0.1:{sock.getsockname()[1]}", code)
    finally:
        server.should_exit = True
        await task


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        store = Sandbox(Path(folder))
        code = provision(store, "synthetic")
        asyncio.run(run(sock, store, code))
