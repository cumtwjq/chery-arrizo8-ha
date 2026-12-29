"""Set up an Arrizo8 from account login, without captured requests."""

from __future__ import annotations

import hashlib
import json
import asyncio
import logging
from datetime import datetime, timezone

import voluptuous as vol
from aiohttp import ClientError, ClientResponseError

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .account_login import LoginError, LoginResult, password_login
from .api import (
    CaptureAuthError, CaptureFormatError, CaptureRejectedError,
    CaptureSigningError, fetch_vehicle_status,
)
from .const import DOMAIN
from .personal import (
    CONF_AIR_TYPE, CONF_APP_LAST_REFRESH, CONF_APP_REFRESH_TOKEN, CONF_SUNROOF_TYPE, CONF_VIN,
    requests_for_token,
)

CONF_PHONE = "phone"
CONF_PASSWORD = "password"
_LOGGER = logging.getLogger(__name__)
LOGIN_SCHEMA = vol.Schema({
    vol.Required(CONF_PHONE): selector.TextSelector(),
    vol.Required(CONF_PASSWORD): selector.TextSelector(
        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
    ),
})


def _entry_data(result: LoginResult, vin: str) -> dict:
    vehicle = next(car for car in result.vehicles if car.vin == vin)
    data = requests_for_token(result.sdk_token, {
        CONF_VIN: vin, "user_id": result.user_id,
        CONF_SUNROOF_TYPE: vehicle.sunroof_type,
        CONF_AIR_TYPE: vehicle.air_type,
    })
    data[CONF_APP_REFRESH_TOKEN] = result.refresh_token
    data[CONF_PHONE] = result.phone
    data[CONF_APP_LAST_REFRESH] = datetime.now(timezone.utc).isoformat()
    return data


def _vehicle_id(vin: str) -> str:
    return hashlib.sha256(vin.encode("ascii")).hexdigest()


def _configured_vin(entry: ConfigEntry) -> str | None:
    """Read the selected VIN, including a one-time migration from the old entry."""
    vin = entry.data.get(CONF_VIN)
    if isinstance(vin, str) and len(vin) == 17:
        return vin
    try:
        envelope = json.loads(entry.data["capture"]["body"])
        vin = json.loads(envelope["data"])["vin"]
    except (KeyError, TypeError, ValueError):
        return None
    return vin if isinstance(vin, str) and len(vin) == 17 else None


def _status_error(error: Exception) -> str:
    if isinstance(error, CaptureSigningError):
        return "status_signing_failed"
    if isinstance(error, CaptureAuthError):
        return "status_auth_rejected"
    if isinstance(error, CaptureRejectedError):
        return "status_server_rejected"
    if isinstance(error, CaptureFormatError):
        return "status_format_error"
    if isinstance(error, ClientResponseError):
        if error.status in (401, 403):
            return "status_auth_rejected"
        if error.status == 429:
            return "status_rate_limited"
        if 400 <= error.status < 500:
            return "status_http_rejected"
        return "status_server_error"
    if isinstance(error, (ClientError, asyncio.TimeoutError)):
        return "status_network_error"
    return "status_unknown_error"


class CheryArrizo8ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    def __init__(self) -> None:
        self._pending: LoginResult | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> CheryArrizo8OptionsFlow:
        return CheryArrizo8OptionsFlow()

    async def _login(self, user_input: dict) -> tuple[LoginResult | None, str | None]:
        try:
            result = await password_login(
                async_get_clientsession(self.hass),
                str(user_input[CONF_PHONE]).strip(), user_input[CONF_PASSWORD],
            )
            return result, None
        except LoginError as err:
            _LOGGER.warning("Chery account login stopped at %s (HTTP %s)", err.step, err.http_status)
            if err.step == "app_login_rejected":
                return None, "app_login_rejected"
            if err.step == "password_login_rejected":
                return None, "invalid_auth"
            if err.step in {"login_challenge_rejected", "challenge_format", "login_challenge_format", "login_challenge_http_rejected"}:
                return None, "challenge_failed"
            if err.step in {"password_login_format", "input"}:
                return None, "login_response"
            if err.step == "vehicle_SDK_token_http_rejected":
                return None, "sdk_token_http_rejected"
            if err.step == "vehicle_SDK_token_rejected":
                return None, "sdk_token_business_rejected"
            if err.step == "sdk_token_format":
                return None, "sdk_token_format"
            if err.step == "sdk_user_id_missing":
                return None, "sdk_user_id_missing"
            return None, "vehicle_list_failed"
        except (KeyError, TypeError):
            return None, "login_response"
        except Exception:
            return None, "cannot_connect"

    async def _create(self, result: LoginResult, vin: str) -> FlowResult:
        if vin not in {car.vin for car in result.vehicles}:
            return self.async_show_form(step_id="vehicle", errors={"base": "invalid_vehicle"})
        data = _entry_data(result, vin)
        try:
            await fetch_vehicle_status(async_get_clientsession(self.hass), data["capture"])
        except Exception as err:
            return self.async_show_form(step_id="vehicle", errors={"base": _status_error(err)},
                                        data_schema=self._vehicle_schema(result))
        await self.async_set_unique_id(_vehicle_id(vin))
        self._abort_if_unique_id_configured()
        name = next(car.name for car in result.vehicles if car.vin == vin)
        return self.async_create_entry(title=name, data=data)

    @staticmethod
    def _vehicle_schema(result: LoginResult) -> vol.Schema:
        return vol.Schema({vol.Required(CONF_VIN): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[selector.SelectOptionDict(value=car.vin, label=f"{car.name} · {car.vin[-4:]}")
                         for car in result.vehicles],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )})

    async def async_step_user(self, user_input: dict | None = None) -> FlowResult:
        errors = {}
        if user_input is not None:
            result, error = await self._login(user_input)
            if error:
                errors["base"] = error
            else:
                self._pending = result
                if len(result.vehicles) == 1:
                    return await self._create(result, result.vehicles[0].vin)
                return await self.async_step_vehicle()
        return self.async_show_form(step_id="user", data_schema=LOGIN_SCHEMA, errors=errors)

    async def async_step_vehicle(self, user_input: dict | None = None) -> FlowResult:
        if self._pending is None:
            return await self.async_step_user()
        if user_input is not None:
            return await self._create(self._pending, user_input[CONF_VIN])
        return self.async_show_form(step_id="vehicle", data_schema=self._vehicle_schema(self._pending))

    async def async_step_reconfigure(self, user_input: dict | None = None) -> FlowResult:
        entry = self._get_reconfigure_entry()
        vin = _configured_vin(entry)
        errors = {}
        if user_input is not None:
            result, error = await self._login(user_input)
            if error:
                errors["base"] = error
            elif vin not in {car.vin for car in result.vehicles}:
                errors["base"] = "invalid_vehicle"
            else:
                data = _entry_data(result, vin)
                try:
                    await fetch_vehicle_status(async_get_clientsession(self.hass), data["capture"])
                except Exception as err:
                    errors["base"] = _status_error(err)
                else:
                    return self.async_update_reload_and_abort(entry, data_updates=data)
        return self.async_show_form(step_id="reconfigure", data_schema=LOGIN_SCHEMA, errors=errors)

    async def async_step_reauth(self, entry_data: dict) -> FlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict | None = None) -> FlowResult:
        entry = self._get_reauth_entry()
        vin = _configured_vin(entry)
        errors = {}
        if user_input is not None:
            result, error = await self._login(user_input)
            if error:
                errors["base"] = error
            elif vin not in {car.vin for car in result.vehicles}:
                errors["base"] = "invalid_vehicle"
            else:
                data = _entry_data(result, vin)
                try:
                    await fetch_vehicle_status(async_get_clientsession(self.hass), data["capture"])
                except Exception as err:
                    errors["base"] = _status_error(err)
                else:
                    return self.async_update_reload_and_abort(entry, data_updates=data)
        return self.async_show_form(step_id="reauth_confirm", data_schema=LOGIN_SCHEMA, errors=errors)


class CheryArrizo8OptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict | None = None) -> FlowResult:
        errors = {}
        if user_input is not None:
            try:
                result = await password_login(
                    async_get_clientsession(self.hass),
                    str(user_input[CONF_PHONE]).strip(), user_input[CONF_PASSWORD],
                )
                vin = _configured_vin(self.config_entry)
                if vin not in {car.vin for car in result.vehicles}:
                    errors["base"] = "invalid_vehicle"
                else:
                    data = _entry_data(result, vin)
                    try:
                        await fetch_vehicle_status(async_get_clientsession(self.hass), data["capture"])
                    except Exception as err:
                        errors["base"] = _status_error(err)
                    else:
                        self.hass.config_entries.async_update_entry(
                            self.config_entry, data={**self.config_entry.data, **data}
                        )
                        await self.hass.config_entries.async_reload(self.config_entry.entry_id)
                        return self.async_create_entry(data={})
            except LoginError as err:
                _LOGGER.warning("Chery account login stopped at %s (HTTP %s)", err.step, err.http_status)
                errors["base"] = (
                    "app_login_rejected" if err.step == "app_login_rejected"
                    else "invalid_auth" if err.step == "password_login_rejected"
                    else "challenge_failed" if "challenge" in err.step
                    else "sdk_token_http_rejected" if err.step == "vehicle_SDK_token_http_rejected"
                    else "sdk_token_business_rejected" if err.step == "vehicle_SDK_token_rejected"
                    else "sdk_token_format" if err.step == "sdk_token_format"
                    else "sdk_user_id_missing" if err.step == "sdk_user_id_missing"
                    else "vehicle_list_failed" if "vehicle_list" in err.step
                    else "login_response"
                )
            except Exception:
                errors["base"] = "cannot_connect"
        return self.async_show_form(step_id="init", data_schema=LOGIN_SCHEMA, errors=errors)
