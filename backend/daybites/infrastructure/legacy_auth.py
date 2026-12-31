"""Login code and session token digests for local accounts."""

import hashlib
import hmac
import os


def login_hash(code):
    secret = os.getenv("DAYBITES_OWNER_SESSION_KEY")
    if secret:
        return hmac.digest(secret.encode(), b"invite:" + code.encode(), "sha256").hex()
    return hashlib.sha256(code.encode()).hexdigest()


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()
