"""Offline lab only. This application never creates a network model or opens a DB."""

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field

from .context import build
from .harness import Harness
from .model import ModelError, Replay, Response
from .schema import Input, Request, Snapshot

app = FastAPI(title="DayBites · 离线回放", version="0.2.0")


class Case(Input):
    request: Request
    snapshot: Snapshot


class Run(Case):
    responses: list[Response] = Field(min_length=1, max_length=8)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "invalid fixture"}, status_code=422)


@app.get("/health")
def health():
    return {"mode": "replay", "writes": False, "network_model": False}


@app.post("/lab/context")
def context(case: Case):
    return build(case.request, case.snapshot)


@app.post("/lab/replay")
async def replay(case: Run):
    model = Replay(case.responses)
    try:
        result = await Harness(model).run(case.request, case.snapshot)
        model.check()
        return result
    except ModelError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    except TimeoutError:
        raise HTTPException(504, detail="replay timed out") from None
