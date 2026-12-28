"""Tencent Cloud SentenceRecognition using the existing async HTTP client."""

import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime

import httpx

HOST = "asr.tencentcloudapi.com"
EXHAUSTED = {"FailedOperation.UserHasNoAmount", "FailedOperation.UserHasNoFreeAmount"}


def headers(body, secret_id, secret_key):
    # TC3 signs the exact bytes sent, with a UTC date even for China accounts.
    timestamp = int(time.time())
    date = datetime.fromtimestamp(timestamp, UTC).date().isoformat()
    scope = f"{date}/asr/tc3_request"
    signed = "content-type;host"
    canonical = (
        f"POST\n/\n\ncontent-type:application/json\nhost:{HOST}\n\n{signed}\n"
        + hashlib.sha256(body).hexdigest()
    )
    message = (
        f"TC3-HMAC-SHA256\n{timestamp}\n{scope}\n"
        + hashlib.sha256(canonical.encode()).hexdigest()
    )
    key = ("TC3" + secret_key).encode()
    for part in (date, "asr", "tc3_request"):
        key = hmac.digest(key, part.encode(), "sha256")
    signature = hmac.digest(key, message.encode(), "sha256").hex()
    return {
        "Content-Type": "application/json",
        "X-TC-Action": "SentenceRecognition",
        "X-TC-Version": "2019-06-14",
        "X-TC-Timestamp": str(timestamp),
        "Authorization": (
            f"TC3-HMAC-SHA256 Credential={secret_id}/{scope}, "
            f"SignedHeaders={signed}, Signature={signature}"
        ),
    }


async def recognize(audio, secret_id, secret_key):
    """Return None only when Tencent reports exhausted resources."""
    body = json.dumps(
        {
            "EngSerViceType": "16k_zh",
            "SourceType": 1,
            "VoiceFormat": "wav",
            "DataLen": len(audio),
            "Data": base64.b64encode(audio).decode("ascii"),
        }
    ).encode()
    async with httpx.AsyncClient(trust_env=False, timeout=20) as client:
        response = await client.post(
            f"https://{HOST}/",
            content=body,
            headers=headers(body, secret_id, secret_key),
        )
    payload = response.json()
    result = payload.get("Response") if isinstance(payload, dict) else None
    if not isinstance(result, dict):
        raise httpx.DecodingError("Invalid ASR response")
    if "Error" in result:
        error = result["Error"]
        if isinstance(error, dict) and error.get("Code") in EXHAUSTED:
            return None
        raise ValueError("Tencent ASR failed")
    response.raise_for_status()
    if not isinstance(result.get("Result"), str):
        raise httpx.DecodingError("Missing transcription")
    return result["Result"]
