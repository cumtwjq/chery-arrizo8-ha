"""Password login and vehicle discovery based on the inspected Android APK."""

from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass

from aiohttp import ClientSession
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

BASE = "https://uaa2c.chery.cn/api/v1"
TSP_URL = "https://mobile-consumer-sapp.chery.cn/web/chery/car-service/v2/car-appsdk/getTspSdkToken"
CARS_URL = "https://mobile-consumer-sapp.chery.cn/web/chery/car-service/v2/car-manage/list"
HEADERS = {
    "Content-Type": "application/json; charset=utf-8",
    "User-Agent": "okhttp/5.2.1",
    "Accept-Language": "zh-CN",
}
ENCRYPTED_HEADERS = {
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


class LoginError(ValueError):
    """A login step failed without exposing credentials or response bodies."""

    def __init__(self, step: str) -> None:
        self.step = step
        super().__init__(step)


@dataclass(frozen=True)
class Vehicle:
    vin: str
    name: str
    sunroof_type: str | None = None
    air_type: str | None = None


@dataclass(frozen=True)
class LoginResult:
    refresh_token: str
    sdk_token: str
    user_id: str
    vehicles: tuple[Vehicle, ...]


def _data(payload: object, label: str) -> object:
    if not isinstance(payload, dict):
        raise LoginError(label.replace(" ", "_") + "_format")
    status = payload.get("status")
    if status is not None and str(status) not in {"0", "200"}:
        raise LoginError(label.replace(" ", "_") + "_rejected")
    data = payload.get("data")
    if data is None:
        raise LoginError(label.replace(" ", "_") + "_format")
    return data


def _encrypt_password(password: str, random: str, iv: str) -> str:
    key, vector = random.encode("utf-8"), iv.encode("utf-8")
    if len(key) not in (16, 24, 32) or len(vector) != 16:
        raise LoginError("challenge_format")
    padder = padding.PKCS7(128).padder()
    data = padder.update((password + "|" + random).encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(vector)).encryptor()
    return base64.b64encode(encryptor.update(data) + encryptor.finalize()).decode("ascii")


def _body_key(value: str | None) -> bytes | None:
    if not value:
        return None
    try:
        key = base64.b64decode(value.strip(), validate=True)
    except (ValueError, base64.binascii.Error) as err:
        raise LoginError("app_body_key_format") from err
    if len(key) not in (16, 24, 32):
        raise LoginError("app_body_key_format")
    return key


def _app_encrypt(value: str, key: bytes) -> str:
    """App/BFF envelope: random IV followed by AES-CBC PKCS7 ciphertext."""
    iv = os.urandom(16)
    padder = padding.PKCS7(128).padder()
    data = padder.update(value.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return base64.b64encode(iv + encryptor.update(data) + encryptor.finalize()).decode("ascii")


def _login_request(session: ClientSession, path: str, payload: dict, key: bytes | None):
    if key is None:
        return session.post(BASE + path, json=payload, headers=HEADERS, timeout=20)
    # The current Android client encrypts the body and terminal query separately.
    query = _app_encrypt("terminal=3", key).replace("+", "-")
    body = _app_encrypt(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), key)
    return session.post(
        BASE + path, params={"encryptParam": query}, data=body,
        headers=ENCRYPTED_HEADERS, timeout=20,
    )


async def password_login(
    session: ClientSession, phone: str, password: str, app_body_key: str | None = None,
) -> LoginResult:
    """Log in once; only refresh and SDK tokens are returned for storage."""
    if not re.fullmatch(r"1\d{10}", phone) or not password:
        raise LoginError("input")
    key = _body_key(app_body_key)

    challenge_body = {} if key is not None else {"algorithm": "aes", "username": phone}
    async with _login_request(session, "/common/secret", challenge_body, key) as response:
        if response.status >= 400:
            raise LoginError("login_challenge_http_rejected")
        challenge = _data(await response.json(content_type=None), "login challenge")
    if not isinstance(challenge, dict):
        raise LoginError("challenge_format")
    nested = challenge.get("data")
    params = nested if isinstance(nested, dict) else challenge
    random, iv = params.get("random"), params.get("iv")
    if not isinstance(random, str) or not isinstance(iv, str):
        raise LoginError("challenge_format")
    encrypted = _encrypt_password(password, random, iv)

    async with _login_request(
        session, "/uaa/mobile/token/secret/app",
        {"username": phone, "password": encrypted, "client_id": "bigapp"}, key,
    ) as response:
        if response.status in (400, 401, 403):
            raise LoginError("app_login_rejected" if key is not None else "password_login_rejected")
        response.raise_for_status()
        try:
            tokens = _data(await response.json(content_type=None), "password login")
        except LoginError as err:
            if key is not None and err.step == "password_login_rejected":
                raise LoginError("app_login_rejected") from err
            raise
    if not isinstance(tokens, dict):
        raise LoginError("password_login_format")
    access = tokens.get("accessToken") or tokens.get("access_token")
    refresh = tokens.get("refreshToken") or tokens.get("refresh_token")
    if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
        raise LoginError("password_login_format")

    async with session.post(
        TSP_URL, params={"access_token": access, "terminal": "3"},
        data=b"{}", headers=HEADERS, timeout=20,
    ) as response:
        if response.status >= 400:
            raise LoginError("vehicle_SDK_token_http_rejected")
        response.raise_for_status()
        tsp = _data(await response.json(content_type=None), "vehicle SDK token")
    if not isinstance(tsp, dict):
        raise LoginError("sdk_token_format")
    sdk_token = tsp.get("sdk_token")
    # VCK vehicle-status/control requests use dtspUserId, not TSP's userId.
    user_id = tsp.get("dtspUserId")
    if not isinstance(sdk_token, str) or sdk_token.count(".") != 2:
        raise LoginError("sdk_token_format")
    if user_id is None or not str(user_id).strip():
        raise LoginError("sdk_user_id_missing")
    user_id = str(user_id)

    async with session.get(
        CARS_URL,
        params={"mergeAuthFlag": "1", "ntspUrlFlag": "1", "access_token": access, "terminal": "3"},
        headers=HEADERS, timeout=20,
    ) as response:
        if response.status >= 400:
            raise LoginError("vehicle_list_http_rejected")
        response.raise_for_status()
        cars = _data(await response.json(content_type=None), "vehicle list")
    if isinstance(cars, dict):
        cars = cars.get("list") or cars.get("records")
    if not isinstance(cars, list):
        raise LoginError("vehicle_list_format")
    vehicles = []
    for car in cars:
        if not isinstance(car, dict):
            continue
        vin = car.get("vin")
        if not isinstance(vin, str) or len(vin) != 17:
            continue
        name = car.get("standardName") or car.get("carName") or "奇瑞汽车"
        roof = car.get("sunroofType")
        # The Android client defaults the remote HVAC type to 1 when absent.
        air = car.get("airType")
        # This vehicle exposes remote HVAC even when the car list omits the
        # control type or reports zero; the Android client uses type 1 then.
        if air is None or str(air) == "0":
            air = 1
        vehicles.append(Vehicle(vin=vin, name=str(name),
                                sunroof_type=str(roof) if roof is not None else None,
                                air_type=str(air) if air is not None else None))
    if not vehicles:
        raise LoginError("vehicle_list_empty")
    return LoginResult(refresh, sdk_token, user_id, tuple(vehicles))
