"""Password login and vehicle discovery based on the inspected Android APK."""

from __future__ import annotations

import base64
import re
import uuid
from dataclasses import dataclass

from aiohttp import ClientSession
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .app_protocol import DEFAULT_BODY_KEY, app_request

BASE = "https://uaa2c.chery.cn/api/v1"
TSP_URL = "https://mobile-consumer-sapp.chery.cn/web/chery/car-service/v2/car-appsdk/getTspSdkToken"
CARS_URL = "https://mobile-consumer-sapp.chery.cn/web/chery/car-service/v2/car-manage/list"


class LoginError(ValueError):
    """A login step failed without exposing credentials or response bodies."""

    def __init__(self, step: str, http_status: int | None = None) -> None:
        self.step = step
        self.http_status = http_status
        super().__init__(step)


@dataclass(frozen=True)
class Vehicle:
    vin: str
    name: str
    sunroof_type: str | None = None
    air_type: str | None = None


@dataclass(frozen=True)
class LoginResult:
    phone: str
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


def _login_request(session: ClientSession, path: str, payload: dict, key: bytes):
    return app_request(session, "POST", BASE + path, {"terminal": "3"}, payload, key=key)


async def password_login(
    session: ClientSession, phone: str, password: str,
) -> LoginResult:
    """Log in once; only refresh and SDK tokens are returned for storage."""
    if not re.fullmatch(r"1\d{10}", phone) or not password:
        raise LoginError("input")
    key = DEFAULT_BODY_KEY

    async with _login_request(session, "/common/secret", {"algorithm": "aes", "username": phone}, key) as response:
        if response.status >= 400:
            raise LoginError("login_challenge_http_rejected", response.status)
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
        {"username": phone, "password": encrypted, "client_id": "bigapp",
         "source": 20, "deviceCode": "Google", "deviceType": "android",
         "deviceId": str(uuid.uuid4())}, key,
    ) as response:
        if response.status in (400, 401, 403):
            raise LoginError("app_login_rejected", response.status)
        response.raise_for_status()
        try:
            tokens = _data(await response.json(content_type=None), "password login")
        except LoginError as err:
            if err.step == "password_login_rejected":
                raise LoginError("app_login_rejected") from err
            raise
    if not isinstance(tokens, dict):
        raise LoginError("password_login_format")
    access = tokens.get("accessToken") or tokens.get("access_token")
    refresh = tokens.get("refreshToken") or tokens.get("refresh_token")
    if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
        raise LoginError("password_login_format")

    async with app_request(
        session, "POST", TSP_URL,
        {"access_token": access, "terminal": "3"}, {"phone": phone}, key=key,
    ) as response:
        if response.status >= 400:
            raise LoginError("vehicle_SDK_token_http_rejected", response.status)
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

    async with app_request(
        session, "GET", CARS_URL,
        {"access_token": access, "terminal": "3", "mergeAuthFlag": "1", "ntspUrlFlag": "1"},
        key=key,
    ) as response:
        if response.status >= 400:
            raise LoginError("vehicle_list_http_rejected", response.status)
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
    return LoginResult(phone, refresh, sdk_token, user_id, tuple(vehicles))
