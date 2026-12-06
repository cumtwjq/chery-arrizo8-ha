"""Create a fresh Lion request signature for this owner's private integration."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import string
import time
from typing import Any


_ALPHABET = string.digits + string.ascii_uppercase + string.ascii_lowercase


def _request_random() -> str:
    """Match the Android client's 32-character requestId and nonce."""
    return "".join(secrets.choice(_ALPHABET) for _ in range(32))


def sign_capture(capture: dict[str, Any], secret_key: str) -> dict[str, Any]:
    """Return a new request without changing the saved template or its data JSON."""
    if not secret_key:
        raise ValueError("missing private signing key")
    envelope = json.loads(capture["body"])
    if not all(isinstance(envelope.get(name), str) and envelope[name] for name in
               ("appId", "data", "version")):
        raise ValueError("invalid signed request template")
    envelope["requestId"] = _request_random()
    message = (
        f'appId={envelope["appId"]}&data={envelope["data"]}'
        f'&requestId={envelope["requestId"]}&version={envelope["version"]}'
        f'&secretKey={secret_key}'
    )
    envelope["sign"] = base64.b64encode(
        hashlib.sha256(message.encode("utf-8")).digest()
    ).decode("ascii").upper()
    headers = dict(capture["headers"])
    timestamp_key = next((key for key in headers if key.lower() == "timestamp"), "timestamp")
    headers[timestamp_key] = str(int(time.time() * 1000))
    if "nonce" in headers:
        headers["nonce"] = _request_random()
    return {
        "url": capture["url"],
        "headers": headers,
        "body": json.dumps(envelope, ensure_ascii=False, separators=(",", ":")),
    }
