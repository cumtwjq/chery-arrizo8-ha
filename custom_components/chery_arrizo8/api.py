"""Only the verified vehicle status endpoint is called."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

from aiohttp import ClientSession

from .credentials import token_expiry
from .personal import signing_key
from .signing import sign_capture
from datetime import datetime, timezone


class CaptureError(ValueError):
    """The captured read-only request cannot be used."""


class CaptureAuthError(CaptureError):
    """The status server rejected the captured credential."""


class CaptureRejectedError(CaptureError):
    """The status server rejected a signed request at the business layer."""

    def __init__(self, code: object, message: object) -> None:
        self.code = str(code)[:16] if re.fullmatch(r"[A-Za-z0-9_-]{1,16}", str(code)) else "未知"
        reason = str(message) if isinstance(message, str) else ""
        reason = re.sub(r"[A-Za-z0-9_.-]{12,}", "[已隐藏]", reason)
        reason = re.sub(r"1\d{10}", "[已隐藏]", reason)
        self.reason = reason[:80] or "服务器未说明原因"
        super().__init__("vehicle status request rejected")


class CaptureFormatError(CaptureError):
    """The status server replied, but its data could not be read."""


class CaptureSigningError(CaptureError):
    """The local signing configuration could not produce a request."""


def parse_capture(raw: str) -> dict[str, Any]:
    """Validate an imported request before storing or sending it."""
    try:
        capture = json.loads(raw)
        if not isinstance(capture, dict):
            raise CaptureError("not an object")
        url = capture["url"]
        headers = capture["headers"]
        body = capture["body"]
        parsed_url = urlparse(url)
        if (
            parsed_url.scheme != "https"
            or parsed_url.hostname != "cloudrivechery.mychery.com"
            or parsed_url.port not in (None, 443)
            or not parsed_url.path.startswith("/cheryAppData/vehicleRealtimeData/")
            or parsed_url.username
            or parsed_url.password
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise CaptureError("unexpected URL")
        if not isinstance(headers, dict) or not isinstance(body, str):
            raise CaptureError("invalid headers or body")
        envelope = json.loads(body)
        if not isinstance(envelope, dict):
            raise CaptureError("invalid envelope")
        normalized_headers = {
            str(key): str(value)
            for key, value in headers.items()
            if key.lower() in {"access_token", "userid", "content-type", "timestamp", "x-sermant-group"}
        }
        if not any(key.lower() == "access_token" for key in normalized_headers):
            raise CaptureError("missing access_token")
        for key in ("sign", "requestId", "appId", "version", "data"):
            if not isinstance(envelope.get(key), str):
                raise CaptureError("missing envelope field")
        inner = json.loads(envelope["data"])
        if not isinstance(inner, dict) or not isinstance(inner.get("vin"), str):
            raise CaptureError("missing vehicle identifier")
        return {"url": url, "headers": normalized_headers, "body": body}
    except (KeyError, TypeError, json.JSONDecodeError, ValueError) as err:
        if isinstance(err, CaptureError):
            raise
        raise CaptureError("invalid capture") from err


async def fetch_vehicle_status(session: ClientSession, capture: dict[str, Any]) -> dict[str, Any]:
    """Fetch status with a fresh signature; no control commands."""
    try:
        request = sign_capture(capture, signing_key())
    except (KeyError, TypeError, ValueError, OSError) as err:
        raise CaptureSigningError("vehicle status signer unavailable") from err
    async with session.post(
        request["url"],
        headers=request["headers"],
        data=request["body"].encode("utf-8"),
        timeout=20,
    ) as response:
        if response.status in (401, 403):
            raise CaptureAuthError("vehicle status authentication rejected")
        response.raise_for_status()
        try:
            payload = await response.json(content_type=None)
        except (TypeError, ValueError) as err:
            raise CaptureFormatError("vehicle status response is not JSON") from err
    if isinstance(payload, dict) and str(payload.get("resultCode")) == "999":
        # The VCK API uses 999 for a rejected token or dtspUserId. Renewal
        # refreshes both values before the coordinator retries once.
        raise CaptureAuthError("vehicle status credential or identity rejected")
    if isinstance(payload, dict) and payload.get("resultCode") is not None and str(payload["resultCode"]) not in {"0", "200"}:
        raise CaptureRejectedError(payload["resultCode"], payload.get("resultMessage"))
    if not isinstance(payload, dict) or not payload.get("data"):
        expiry = token_expiry(capture)
        if expiry is not None and expiry <= datetime.now(timezone.utc):
            raise CaptureAuthError("vehicle status credential expired")
        raise CaptureFormatError("vehicle status response has no data")
    try:
        status = json.loads(payload["data"]) if isinstance(payload["data"], str) else payload["data"]
    except (TypeError, ValueError) as err:
        raise CaptureFormatError("vehicle status data is not JSON") from err
    if not isinstance(status, dict):
        raise CaptureFormatError("vehicle status data is not an object")
    return status
