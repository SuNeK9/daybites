import asyncio
import base64
import json

import httpx
import pytest
from fastapi import HTTPException

from daybites.infrastructure.site_model import Update
from daybites.web import voice

SETTINGS = Update(provider="paratera", model="mock", apiKey="glm-key")


@pytest.fixture
def providers(monkeypatch):
    monkeypatch.setenv("DAYBITES_TENCENT_SECRET_ID", "test-id")
    monkeypatch.setenv("DAYBITES_TENCENT_SECRET_KEY", "test-key")
    monkeypatch.setattr(voice, "_exhausted_month", None)
    calls, results = [], []

    async def send(self, request, **kwargs):
        calls.append(request.url.host)
        if request.url.host == "asr.tencentcloudapi.com":
            payload = json.loads(request.content)
            assert base64.b64decode(payload["Data"]) == b"audio"
            assert payload["DataLen"] == 5
            assert payload["EngSerViceType"] == "16k_zh"
            assert request.headers["X-TC-Action"] == "SentenceRecognition"
            assert "Credential=test-id/" in request.headers["Authorization"]
            return httpx.Response(
                200, json={"Response": results.pop(0)}, request=request
            )
        assert request.url.host == "llmapi.paratera.com"
        assert request.headers["Authorization"] == "Bearer glm-key"
        body = await request.aread()
        assert b"GLM-ASR-2512" in body and b"\r\n\r\naudio\r\n" in body
        return httpx.Response(200, json={"text": "GLM"}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    return calls, results


def run(settings=SETTINGS):
    return asyncio.run(voice.transcribe(b"audio", settings))


@pytest.mark.parametrize(
    "code", ["FailedOperation.UserHasNoAmount", "FailedOperation.UserHasNoFreeAmount"]
)
def test_quota(providers, monkeypatch, code):
    calls, results = providers
    results.extend([{"Error": {"Code": code}}, {"Result": "两碗饭"}])
    monkeypatch.setattr(voice, "today", lambda: "2026-12-31")
    assert run()["text"] == run()["text"] == "GLM"
    monkeypatch.setattr(voice, "today", lambda: "2027-01-01")
    assert run() == {"text": "两碗饭", "provider": "tencent"}
    assert calls == [
        "asr.tencentcloudapi.com",
        "llmapi.paratera.com",
        "llmapi.paratera.com",
        "asr.tencentcloudapi.com",
    ]


def test_no_cross_provider_retry(providers, monkeypatch):
    calls, results = providers
    results.extend(
        [{"Error": {"Code": "AuthFailure.SignatureFailure"}}, {}, {"Result": ""}]
    )
    for _ in range(2):
        with pytest.raises((ValueError, httpx.DecodingError)):
            run()
    assert run()["text"] == ""
    assert calls == ["asr.tencentcloudapi.com"] * 3
    monkeypatch.delenv("DAYBITES_TENCENT_SECRET_KEY")
    assert run()["text"] == "GLM"
    with pytest.raises(HTTPException):
        run(None)
    assert len(calls) == 4
