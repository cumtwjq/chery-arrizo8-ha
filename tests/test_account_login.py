"""Offline request-shape checks for both account login transports."""

import base64
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


MODULE_PATH = Path(__file__).parents[1] / "custom_components/chery_arrizo8/account_login.py"
PACKAGE = "arrizo8_login_test"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(MODULE_PATH.parent)]
sys.modules[PACKAGE] = package
SPEC = importlib.util.spec_from_file_location(f"{PACKAGE}.account_login", MODULE_PATH)
login = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = login
SPEC.loader.exec_module(login)
AUTH_SPEC = importlib.util.spec_from_file_location(
    f"{PACKAGE}.app_auth", MODULE_PATH.with_name("app_auth.py")
)
app_auth = importlib.util.module_from_spec(AUTH_SPEC)
sys.modules[AUTH_SPEC.name] = app_auth
AUTH_SPEC.loader.exec_module(app_auth)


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
async def test_encrypted_login_uses_bundled_key_and_official_hosts():
    key = login.DEFAULT_BODY_KEY
    session = Session()
    result = await login.password_login(session, "13800000000", "private-password")
    assert result.refresh_token == "refresh"
    assert len(session.calls) == 4
    for method, url, request in session.calls[:2]:
        assert method == "POST" and url.startswith("https://uaa2c.chery.cn/")
        assert decrypt_envelope(request["params"]["encryptParam"], key) == "terminal=3"
    assert json.loads(decrypt_envelope(session.calls[0][2]["data"], key)) == {
        "algorithm": "aes", "username": "13800000000"
    }
    password_request = json.loads(decrypt_envelope(session.calls[1][2]["data"], key))
    assert password_request["username"] == "13800000000"
    assert password_request["password"] != "private-password"
    assert json.loads(decrypt_envelope(session.calls[2][2]["data"], key)) == {"phone": "13800000000"}
    assert decrypt_envelope(session.calls[2][2]["params"]["encryptParam"], key) == "access_token=access&terminal=3"
    assert session.calls[2][1].startswith("https://mobile-consumer-sapp.chery.cn/")
    assert decrypt_envelope(session.calls[3][2]["params"]["encryptParam"], key).startswith("access_token=access&terminal=3&mergeAuthFlag=1")


@pytest.mark.asyncio
async def test_bundled_key_is_used_without_extra_input():
    session = Session()
    await login.password_login(session, "13800000000", "private-password")
    key = login.DEFAULT_BODY_KEY
    assert json.loads(decrypt_envelope(session.calls[0][2]["data"], key)) == {
        "algorithm": "aes", "username": "13800000000"
    }
    assert json.loads(decrypt_envelope(session.calls[2][2]["data"], key)) == {"phone": "13800000000"}


@pytest.mark.asyncio
async def test_login_http_401_is_not_reported_as_network_error():
    with pytest.raises(login.LoginError, match="app_login_rejected"):
        await login.password_login(Session(login_status=401), "13800000000", "private-password")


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


@pytest.mark.asyncio
async def test_renewal_uses_encrypted_official_transport_for_new_entries():
    class RenewalSession:
        def __init__(self):
            self.calls = []

        def post(self, url, **kwargs):
            self.calls.append((url, kwargs))
            if url.endswith("/refresh-token"):
                return Response({"status": 200, "data": {
                    "accessToken": "next-access", "refreshToken": "next-refresh"
                }})
            return Response({"status": 200, "data": {
                "sdk_token": "one.two.three", "dtspUserId": "owner"
            }})

    session = RenewalSession()
    rotated, sdk, owner = await app_auth.renew_vehicle_token(
        session, "old-refresh", "13800000000"
    )
    assert (rotated, sdk, owner) == ("next-refresh", "one.two.three", "owner")
    key = login.DEFAULT_BODY_KEY
    assert json.loads(decrypt_envelope(session.calls[0][1]["data"], key))["refresh_token"] == "old-refresh"
    assert json.loads(decrypt_envelope(session.calls[1][1]["data"], key)) == {"phone": "13800000000"}
    assert decrypt_envelope(session.calls[1][1]["params"]["encryptParam"], key) == "access_token=next-access&terminal=3"


@pytest.mark.asyncio
async def test_existing_entry_keeps_legacy_renewal_without_phone():
    class LegacySession:
        def __init__(self):
            self.calls = []

        def post(self, url, **kwargs):
            self.calls.append((url, kwargs))
            data = (
                {"access_token": "next-access", "refresh_token": "next-refresh"}
                if url.endswith("/refresh-token") else
                {"sdk_token": "one.two.three", "dtspUserId": "owner"}
            )
            return Response({"status": 200, "data": data})

    session = LegacySession()
    await app_auth.renew_vehicle_token(session, "old-refresh")
    assert session.calls[0][1]["json"]["refresh_token"] == "old-refresh"
    assert session.calls[1][1]["data"] == b"{}"
