"""Build vehicle requests from account login and a selected car."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .const import CONF_CAPTURE, CONF_CONTROLS

CONF_PERSONAL_TOKEN = "personal_access_token"
CONF_APP_REFRESH_TOKEN = "app_refresh_token"
CONF_APP_LAST_REFRESH = "app_last_refresh"
CONF_PHONE = "phone"
CONF_VIN = "vin"
CONF_USER_ID = "user_id"
CONF_SUNROOF_TYPE = "sunroof_type"
CONF_AIR_TYPE = "air_type"

BASE_URL = "https://cloudrivechery.mychery.com"
STATUS_PATH = "/cheryAppData/vehicleRealtimeData/getVehicleConditionData"
CONTROL_PREFIX = "/cheryAppControl/vehicleRemoteControl/vehicleCommand/"


@lru_cache(maxsize=1)
def signing_key() -> str:
    """Read the SDK key extracted from the official APK, never an owner capture."""
    path = Path(__file__).with_name("sdk_config.json")
    key = json.loads(path.read_text(encoding="utf-8")).get("signing_key")
    if not isinstance(key, str) or not key:
        raise ValueError("SDK signing key missing")
    return key


def token_from_entry(data: dict[str, Any]) -> str | None:
    token = data.get(CONF_PERSONAL_TOKEN)
    return token if isinstance(token, str) and token else None


def _request(path: str, token: str, user_id: str, vin: str, *, status: bool = False,
             **extra: str) -> dict[str, Any]:
    # The Android client sends only VIN for status; controls also carry userId.
    inner = {"vin": vin} if status else {"userId": user_id, "vin": vin, **extra}
    envelope = {
        "appId": "356309228802482809",
        "data": json.dumps(inner, ensure_ascii=False, separators=(",", ":")),
        "requestId": "pending",
        "version": "0100",
        "sign": "pending",
    }
    return {
        "url": BASE_URL + path,
        "headers": {
            "timestamp": "0",
            "nonce": "pending",
            "userId": user_id,
            "Content-Type": "application/json; charset=UTF8",
            "User-Agent": "okhttp/5.2.1",
            "access_token": token,
        },
        "body": json.dumps(envelope, ensure_ascii=False, separators=(",", ":")),
    }


def requests_for_token(token: str, source: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create requests without using an old owner-specific request template."""
    if not isinstance(token, str) or not token or any(char.isspace() for char in token):
        raise ValueError("invalid SDK token")
    if not isinstance(source, dict):
        raise ValueError("vehicle identity missing")
    vin, user_id = source.get(CONF_VIN), source.get(CONF_USER_ID)
    if not isinstance(vin, str) or len(vin) != 17 or not isinstance(user_id, str) or not user_id:
        raise ValueError("invalid vehicle identity")
    status = _request(STATUS_PATH, token, user_id, vin, status=True)
    controls = {
        "find_car": _request(CONTROL_PREFIX + "findCar", token, user_id, vin),
        "unlock": _request(CONTROL_PREFIX + "doorState", token, user_id, vin, doorState="1"),
        "lock": _request(CONTROL_PREFIX + "doorState", token, user_id, vin, doorState="0"),
        "windows_open": _request(CONTROL_PREFIX + "windowState", token, user_id, vin, windowState="3"),
        "windows_vent": _request(CONTROL_PREFIX + "windowState", token, user_id, vin, windowState="1"),
        "windows_close": _request(CONTROL_PREFIX + "windowState", token, user_id, vin, windowState="0"),
        "trunk_open": _request(CONTROL_PREFIX + "liftgateOperateState", token, user_id, vin,
                               liftgateOperateState="1"),
        "trunk_close": _request(CONTROL_PREFIX + "liftgateOperateState", token, user_id, vin,
                                liftgateOperateState="0"),
    }
    roof_type = source.get(CONF_SUNROOF_TYPE)
    if isinstance(roof_type, str) and roof_type.isdigit() and int(roof_type) > 0:
        for kind, code in (("sunroof_open", "1"), ("sunroof_close", "0"),
                           ("sunroof_tilt", "2")):
            controls[kind] = _request(
                CONTROL_PREFIX + "sunroofOperateState", token, user_id, vin,
                sunroofType=roof_type, sunroofOperateState=code, sunroofState="11",
            )
    # The inspected Android client sends airType, airState, airTemperature and
    # airTime. Only expose these commands when the car list supplies airType.
    air_type = source.get(CONF_AIR_TYPE)
    if isinstance(air_type, str) and air_type.isdigit() and int(air_type) > 0:
        for kind, state in (("air_on", "1"), ("air_off", "0")):
            controls[kind] = _request(
                CONTROL_PREFIX + "airState", token, user_id, vin,
                airType=int(air_type), airState=int(state),
                airTemperature="22.0", airTime="15",
            )
    return {
        CONF_PERSONAL_TOKEN: token,
        CONF_VIN: vin,
        CONF_USER_ID: user_id,
        CONF_SUNROOF_TYPE: roof_type,
        CONF_AIR_TYPE: air_type,
        CONF_CAPTURE: status,
        CONF_CONTROLS: controls,
    }


def air_control_for_temperature(control: dict[str, Any], temperature: float) -> dict[str, Any]:
    """Set the requested temperature before signing a fresh HVAC command."""
    envelope = json.loads(control["body"])
    data = json.loads(envelope["data"])
    data["airTemperature"] = f"{temperature:.1f}"
    envelope["data"] = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return {**control, "body": json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))}
