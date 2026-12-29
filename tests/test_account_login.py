"""Offline request-shape checks for both account login transports."""

import base64
import importlib.util
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


MODULE_PATH = Path(__file__).parents[1] / "custom_components/chery_arrizo8/account_login.py"
SPEC = importlib.util.spec_from_file_location("account_login_test", MODULE_PATH)
login = importlib.util.module_from_spec(SPEC)
import sys

sys.modules[SPEC.name] = login
SPEC.loader.exec_module(login)


def decrypt_envelope(value, key):
    raw = base64.b64decode(value.replace("-", "+"))
    decryptor = Cipher(algorithms.AES(key), modes.CBC(raw[:16])).decryptor()
    padded = decryptor.update(raw[16:]) + decryptor.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return (unpadder.update(padded) + unpadder.finalize()).decode()


class Response:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def json(self, **_):
        return self.payload

    def raise_for_status(self):
        if self.status >= 400:
            raise AssertionError(f"Unexpected HTTP {self.status}")


class Session:
    def __init__(self, login_status=200, tsp_status=200, tsp_payload=None):
        self.calls = []
        self.login_status = login_status
        self.tsp_status = tsp_status
        self.tsp_payload = tsp_payload

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        if url.endswith("/common/secret"):
            return Response({"status": 200, "data": {"random": "0123456789abcdef", "iv": "fedcba9876543210"}})
        if url.endswith("/uaa/mobile/token/secret/app"):
            return Response({"status": 200, "data": {
                "accessToken": "access", "refreshToken": "refresh"
            }}, self.login_status)
        return Response(self.tsp_payload or {"status": 200, "data": {
            "sdk_token": "one.two.three", "dtspUserId": "owner"
        }}, self.tsp_status)

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        return Response({"status": 200, "data": [{"vin": "A" * 17, "standardName": "测试车"}]})


@pytest.mark.asyncio
async def test_encrypted_login_uses_local_key_and_official_hosts():
    key = b"0123456789abcdef"
    session = Session()
    result = await login.password_login(session, "13800000000", "private-password", base64.b64encode(key).decode())
    assert result.refresh_token == "refresh"
    assert len(session.calls) == 4
    for method, url, request in session.calls[:2]:
        assert method == "POST" and url.startswith("https://uaa2c.chery.cn/")
        assert decrypt_envelope(request["params"]["encryptParam"], key) == "terminal=3"
    assert json.loads(decrypt_envelope(session.calls[0][2]["data"], key)) == {}
    password_request = json.loads(decrypt_envelope(session.calls[1][2]["data"], key))
    assert password_request["username"] == "13800000000"
    assert password_request["password"] != "private-password"
    assert session.calls[2][2]["data"] == b"{}"
    assert session.calls[2][1].startswith("https://mobile-consumer-sapp.chery.cn/")


@pytest.mark.asyncio
async def test_legacy_login_remains_available():
    session = Session()
    await login.password_login(session, "13800000000", "private-password")
    assert session.calls[0][2]["json"] == {"algorithm": "aes", "username": "13800000000"}
    assert session.calls[2][2]["data"] == b"{}"


@pytest.mark.asyncio
async def test_login_http_401_is_not_reported_as_network_error():
    with pytest.raises(login.LoginError, match="password_login_rejected"):
        await login.password_login(Session(login_status=401), "13800000000", "private-password")
    key = base64.b64encode(b"0123456789abcdef").decode()
    with pytest.raises(login.LoginError, match="app_login_rejected"):
        await login.password_login(Session(login_status=401), "13800000000", "private-password", key)


def test_invalid_app_key_is_rejected_before_network_request():
    with pytest.raises(login.LoginError, match="app_body_key_format"):
        login._body_key("invalid-key")


@pytest.mark.asyncio
async def test_vehicle_token_failure_stage_is_specific():
    with pytest.raises(login.LoginError, match="vehicle_SDK_token_http_rejected"):
        await login.password_login(Session(tsp_status=401), "13800000000", "private-password")
    with pytest.raises(login.LoginError, match="vehicle_SDK_token_rejected"):
        await login.password_login(
            Session(tsp_payload={"status": 400, "message": "redacted"}),
            "13800000000", "private-password",
        )
    with pytest.raises(login.LoginError, match="sdk_user_id_missing"):
        await login.password_login(
            Session(tsp_payload={"status": 200, "data": {"sdk_token": "one.two.three"}}),
            "13800000000", "private-password",
        )
