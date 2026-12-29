"""Encrypted App/BFF transport used by the official Chery client."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from aiohttp import ClientSession
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


# The fixed interoperability parameter is bundled with chery-cloud-sdk (MIT).
# Load it during module import, before Home Assistant's event loop calls us.
DEFAULT_BODY_KEY = base64.b64decode(
    json.loads(Path(__file__).with_name("app_protocol.json").read_text(encoding="utf-8"))[
        "app_body_key_base64"
    ],
    validate=True,
)
APP_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json; charset=UTF-8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "agent": "android",
    "request-channel": "app",
    "appVersion": "3.8.7",
    "appVersionCode": "26112601",
    "encryptFlag": "true",
    "User-Agent": "Dart/3.10 (dart:io)",
}


def app_encrypt(value: str, key: bytes) -> str:
    """AES-CBC/PKCS7 with the random IV prefixed to the ciphertext."""
    iv = os.urandom(16)
    padder = padding.PKCS7(128).padder()
    data = padder.update(value.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return base64.b64encode(iv + encryptor.update(data) + encryptor.finalize()).decode("ascii").replace("+", "-")


def app_request(
    session: ClientSession, method: str, url: str, query: dict[str, str],
    body: dict | None = None, *, key: bytes = DEFAULT_BODY_KEY,
):
    """Construct one encrypted request; never log token-bearing query text."""
    query_text = "&".join(f"{name}={value}" for name, value in query.items())
    kwargs = {
        "params": {"encryptParam": app_encrypt(query_text, key)},
        "headers": APP_HEADERS,
        "timeout": 20,
    }
    if body is not None:
        kwargs["data"] = app_encrypt(
            json.dumps(body, ensure_ascii=False, separators=(",", ":")), key
        )
    if method == "POST":
        return session.post(url, **kwargs)
    if method == "GET":
        return session.get(url, **kwargs)
    raise ValueError("unsupported App request method")
