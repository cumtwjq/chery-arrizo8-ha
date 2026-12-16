"""Experimental remote HVAC with adjustable target temperature."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import math

from aiohttp import ClientError
from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import CaptureError
from .const import CONF_CAPTURE, CONF_CONTROLS, CONTROL_REFRESH_DELAY_SECONDS, DOMAIN
from .control import _header, _vehicle, send_control
from .credentials import token_expiry
from .measurement import numeric_value
from .personal import air_control_for_temperature


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    controls = entry.data.get(CONF_CONTROLS, {})
    if "air_on" in controls and "air_off" in controls:
        async_add_entities([CheryClimate(hass, entry)])


class CheryClimate(CoordinatorEntity, ClimateEntity):
    """Read HVAC state from the car; send one signed command per user action."""

    _attr_has_entity_name = True
    _attr_name = "智能空调（实验）"
    _attr_icon = "mdi:air-conditioner"
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.AUTO]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = 16
    _attr_max_temp = 30
    _attr_target_temperature_step = 0.5

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass.data[DOMAIN][entry.entry_id])
        self.hass = hass
        self.entry = entry
        self._attr_unique_id = f"{entry.unique_id}_climate"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
            name="奇瑞艾瑞泽8", manufacturer="奇瑞汽车", model="艾瑞泽8",
        )
        self._operation_lock = asyncio.Lock()
        self._last_command: datetime | None = None
        self._requested_temperature: float | None = None

    @property
    def available(self) -> bool:
        status = self.entry.data[CONF_CAPTURE]
        expiry = token_expiry(status)
        if expiry is not None and expiry <= datetime.now(timezone.utc):
            return False
        controls = self.entry.data.get(CONF_CONTROLS, {})
        try:
            return all(
                _header(controls[kind], "access_token") == _header(status, "access_token")
                and _vehicle(controls[kind]) == _vehicle(status)
                for kind in ("air_on", "air_off")
            )
        except (KeyError, TypeError, ValueError):
            return False

    @property
    def hvac_mode(self) -> HVACMode | None:
        code = str(self.coordinator.data.get("airState", ""))
        return HVACMode.AUTO if code == "0" else HVACMode.OFF if code == "1" else None

    @property
    def native_target_temperature(self) -> float | None:
        observed = numeric_value(self.coordinator.data.get("lAreaTemp"))
        if observed is not None and 16 <= observed <= 30:
            return float(observed)
        return self._requested_temperature or 22.0

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self._operate(False)
        elif hvac_mode == HVACMode.AUTO:
            await self._operate(True, self.native_target_temperature)
        else:
            raise HomeAssistantError("暂不支持该空调模式")

    async def async_turn_on(self) -> None:
        await self._operate(True, self.native_target_temperature)

    async def async_turn_off(self) -> None:
        await self._operate(False)

    async def async_set_temperature(self, **kwargs) -> None:
        value = kwargs.get("temperature")
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise HomeAssistantError("空调温度无效")
        if not 16 <= value <= 30 or value * 2 != int(value * 2):
            raise HomeAssistantError("空调温度需为 16～30°C，间隔 0.5°C")
        await self._operate(True, float(value))

    async def _operate(self, on: bool, temperature: float | None = None) -> None:
        async with self._operation_lock:
            if not self.available:
                raise HomeAssistantError("空调控制凭证不可用，请先更新车况或重新登录")
            now = datetime.now(timezone.utc)
            if self._last_command and now - self._last_command < timedelta(seconds=10):
                raise HomeAssistantError("请等待 10 秒后再调整空调")
            kind = "air_on" if on else "air_off"
            control = self.entry.data[CONF_CONTROLS][kind]
            if on:
                control = air_control_for_temperature(control, temperature)
            self._last_command = now
            try:
                await send_control(async_get_clientsession(self.hass), control)
            except (CaptureError, ClientError, TimeoutError) as err:
                raise HomeAssistantError("空调命令未获服务器确认，请在奇瑞 App 核对状态") from err
            if on:
                self._requested_temperature = temperature
            await asyncio.sleep(CONTROL_REFRESH_DELAY_SECONDS)
            try:
                await self.coordinator.async_request_refresh()
            except Exception:
                pass
            self.async_write_ha_state()
