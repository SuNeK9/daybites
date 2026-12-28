"""Validate already issued cookies without persisting invite secrets."""

import base64
import hashlib
import hmac
import json
import os
import re
import time


def invites():
    codes = json.loads(os.environ["DAYBITES_INVITES"])
    if not codes or len(set(codes.values())) != len(codes):
        raise ValueError("invalid invite configuration")
    for name, code in codes.items():
        if not name.strip() or not (
            re.fullmatch(r"[!-~]{24,128}", code)
            or (
                name == "本人"
                and re.fullmatch("[0-9]{11}", code)
                and re.fullmatch(
                    "[a-f0-9]{64}", os.environ.get("DAYBITES_OWNER_SESSION_KEY", "")
                )
            )
        ):
            raise ValueError("invalid invite")
    return codes


def signed_name(token):
    if not os.getenv("DAYBITES_INVITES") or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,220}\.[0-9]{1,12}\.[A-Za-z0-9_-]{43}", token
    ):
        return None
    encoded, expires, sig = token.split(".")
    if int(expires) <= time.time():
        return None
    try:
        name = base64.urlsafe_b64decode(encoded + "===").decode()
    except ValueError:
        return None
    code = invites().get(name)
    if not code:
        return None
    key = code.encode()
    if name == "本人" and len(code) == 11:
        key = hmac.digest(
            os.environ["DAYBITES_OWNER_SESSION_KEY"].encode(),
            b"owner-session:" + key,
            "sha256",
        )
    expected = hmac.digest(key, (encoded + "." + expires).encode(), "sha256")
    return (
        name
        if hmac.compare_digest(
            base64.urlsafe_b64encode(expected).decode().rstrip("="), sig
        )
        else None
    )


def login_hash(code):
    secret = os.getenv("DAYBITES_OWNER_SESSION_KEY")
    if secret:
        return hmac.digest(secret.encode(), b"invite:" + code.encode(), "sha256").hex()
    return hashlib.sha256(code.encode()).hexdigest()


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()
