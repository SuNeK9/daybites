"""A local-only fixture application. No user-selectable principal or outbound access."""

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from agent_core.contracts import Cancel, Confirm, Display, Fault, Input
from runtime_adapters.storage import MemoryStore

from .aggregate import aggregate
from .app import Example, actor


def create_app(store=None):
    api = FastAPI()
    app = Example(store or MemoryStore())
    who = actor()
    app.seed(who)

    @api.exception_handler(Fault)
    async def failed(_req, exc):
        return JSONResponse({"error": exc.code}, status_code=exc.status)

    @api.get("/reference/aggregate")
    async def summary():
        return await aggregate(who)

    @api.post("/api/v2/turns")
    def send(item: Input):
        return app.run(who, item).data()

    @api.get("/api/v2/turns/by-client/{key}")
    def find(key: str):
        return app.rt.by_client(who, key).data()

    @api.get("/api/v2/tasks")
    def active(conversationId: str):
        return {"tasks": [v.data() for v in app.rt.active(who, conversationId)]}

    @api.get("/api/v2/tasks/{tid}")
    def lookup(tid: str, after: int = 0):
        v, events = app.rt.lookup(who, tid, after=after)
        return {**v.data(), "events": events}

    @api.post("/api/v2/tasks/{tid}/presented")
    def present(tid: str, body: Display):
        return {"presentationId": app.rt.present(who, tid, body)}

    @api.post("/api/v2/tasks/{tid}/confirm")
    def confirm(tid: str, body: Confirm):
        return app.confirm(who, tid, body).data()

    @api.post("/api/v2/tasks/{tid}/cancel")
    def cancel(tid: str, body: Cancel):
        return app.rt.cancel(who, tid, body).data()

    @api.get("/api/v2/receipts/{rid}")
    def receipt(rid: str):
        return app.rt.receipt(who, rid)

    return api
