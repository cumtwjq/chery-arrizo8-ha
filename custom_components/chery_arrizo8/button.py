"""Manual vehicle commands. Each press sends at most one signed request."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from aiohttp import ClientError

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers import entity_registry as er

from .api import CaptureError
from .const import CONF_CAPTURE, CONF_CONTROLS, CONTROL_REFRESH_DELAY_SECONDS, DOMAIN
from .control import _header, _vehicle, send_control
from .credentials import token_expiry


NAMES = {
    "find_car": "寻车闪灯",
    "windows_open": "全部车窗打开（实验）",
    "windows_vent": "全部车窗通风（实验）",
    "windows_close": "全部车窗关闭（实验）",
    "engine_start": "远程启动发动机（实验）",
    "sunroof_open": "打开天窗（实验）",
    "sunroof_close": "关闭天窗（实验）",
    "sunroof_tilt": "翘起天窗（实验）",
}
ICONS = {
    "find_car": "mdi:car-light-high",
    "windows_open": "mdi:car-door",
    "windows_vent": "mdi:car-door",
    "windows_close": "mdi:car-door-lock",
    "engine_start": "mdi:engine",
    "sunroof_open": "mdi:car-convertible",
    "sunroof_close": "mdi:car-convertible",
    "sunroof_tilt": "mdi:car-convertible",
}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    registry = er.async_get(hass)
    retired = {f"{entry.unique_id}_{kind}_button" for kind in ("trunk_open", "trunk_close")}
    for registered in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (registered.domain == "button" and registered.platform == DOMAIN
                and registered.unique_id in retired):
            registry.async_remove(registered.entity_id)
    controls = entry.data.get(CONF_CONTROLS, {})
    async_add_entities([
        CheryControlButton(hass, entry, kind) for kind in NAMES if kind in controls
    ])


class CheryControlButton(ButtonEntity):
    """A user-triggered command; no automatic retries or background execution."""

    _attr_has_entity_name = True

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, kind: str) -> None:
        self.hass = hass
        self.entry = entry
        self.kind = kind
        self._last_press: datetime | None = None
        self._attr_name = NAMES[kind]
        self._attr_icon = ICONS[kind]
        self._attr_unique_id = f"{entry.unique_id}_{kind}_button"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
            name="奇瑞艾瑞泽8", manufacturer="奇瑞汽车", model="艾瑞泽8",
        )

    @property
    def available(self) -> bool:
        """Refuse use after a credential or vehicle mismatch."""
        status = self.entry.data[CONF_CAPTURE]
        control = self.entry.data.get(CONF_CONTROLS, {}).get(self.kind)
        if not control or _header(control, "access_token") != _header(status, "access_token"):
            return False
        expiry = token_expiry(status)
        if expiry is not None and expiry <= datetime.now(timezone.utc):
            return False
        try:
            return _vehicle(control) == _vehicle(status)
        except (KeyError, TypeError, ValueError):
            return False

    async def async_press(self) -> None:
        if not self.available:
            raise HomeAssistantError("控制凭证已失效，请在集成配置中重新登录")
        now = datetime.now(timezone.utc)
        if self.kind == "engine_start":
            coordinator = self.hass.data[DOMAIN][self.entry.entry_id]
            try:
                await coordinator.async_request_refresh()
            except Exception as err:
                raise HomeAssistantError("无法确认车辆当前状态，未发送启动命令") from err
            from .measurement import numeric_value
            if (not coordinator.last_update_success
                    or str(coordinator.data.get("engineState")) != "0"
                    or numeric_value(coordinator.data.get("speedCar")) != 0):
                raise HomeAssistantError("车辆未确认熄火或静止，未发送启动命令")
        if self._last_press and now - self._last_press < timedelta(seconds=60):
            raise HomeAssistantError("请至少等待 60 秒再操作车辆")
        # Set before network I/O so a timeout cannot cause an immediate duplicate command.
        self._last_press = now
        try:
            await send_control(async_get_clientsession(self.hass), self.entry.data[CONF_CONTROLS][self.kind])
        except (CaptureError, ClientError, TimeoutError) as err:
            raise HomeAssistantError("控制请求未获服务器确认；请在 App 核对车辆状态后再操作") from err
        # The server accepts the command before the vehicle reports its new
        # state. Read once after a short delay; never assume that accepted
        # means the requested physical action actually happened.
        await asyncio.sleep(CONTROL_REFRESH_DELAY_SECONDS)
        try:
            await self.hass.data[DOMAIN][self.entry.entry_id].async_request_refresh()
        except Exception:
            pass
        self.async_write_ha_state()
