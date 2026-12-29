"""Vehicle status and controls from an account login and SDK signatures."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging

from aiohttp import ClientError, ClientResponseError

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CaptureAuthError, CaptureError, fetch_vehicle_status
from .app_auth import AppCredentialError, AppTokenError, renew_vehicle_token
from .const import CONF_CAPTURE, CONF_CONTROLS, DOMAIN, POLL_MINUTES
from .credentials import WARNING_BEFORE_EXPIRY, token_expiry
from .personal import (
    CONF_AIR_TYPE, CONF_APP_LAST_REFRESH, CONF_APP_REFRESH_TOKEN,
    requests_for_token, token_from_entry,
)

PLATFORMS = ["sensor", "device_tracker", "button", "switch", "climate"]
_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one vehicle."""
    token = token_from_entry(dict(entry.data))
    if not token:
        raise ConfigEntryAuthFailed("缺少车辆访问令牌，请在集成配置中重新登录")
    try:
        personal_data = requests_for_token(token, dict(entry.data))
    except ValueError as err:
        raise ConfigEntryAuthFailed("请在集成配置中重新登录以完成账号版升级") from err
    if any(entry.data.get(key) != value for key, value in personal_data.items()):
        hass.config_entries.async_update_entry(entry, data={**entry.data, **personal_data})
    session = async_get_clientsession(hass)
    normal_interval = timedelta(minutes=POLL_MINUTES)

    async def renew() -> None:
        refresh = entry.data.get(CONF_APP_REFRESH_TOKEN)
        if not refresh:
            return
        new_refresh, vehicle_token, dtsp_user_id = await renew_vehicle_token(
            session, refresh, entry.data.get("phone")
        )
        identity = dict(entry.data)
        if dtsp_user_id:
            identity["user_id"] = dtsp_user_id
        hass.config_entries.async_update_entry(entry, data={
            **entry.data,
            **requests_for_token(vehicle_token, identity),
            CONF_APP_REFRESH_TOKEN: new_refresh,
            CONF_APP_LAST_REFRESH: datetime.now(timezone.utc).isoformat(),
        })

    async def update() -> dict:
        try:
            if entry.data.get(CONF_APP_REFRESH_TOKEN):
                now = datetime.now(timezone.utc)
                try:
                    last = datetime.fromisoformat(entry.data.get(CONF_APP_LAST_REFRESH, ""))
                except ValueError:
                    last = datetime.min.replace(tzinfo=timezone.utc)
                expiry = token_expiry(entry.data[CONF_CAPTURE])
                if (now - last >= timedelta(days=1) or
                        (expiry is not None and expiry - now <= timedelta(days=1)
                         and now - last >= timedelta(hours=1))):
                    await renew()
            status = await fetch_vehicle_status(session, entry.data[CONF_CAPTURE])
        except CaptureAuthError as err:
            if entry.data.get(CONF_APP_REFRESH_TOKEN):
                try:
                    await renew()
                    status = await fetch_vehicle_status(session, entry.data[CONF_CAPTURE])
                except AppCredentialError as refresh_err:
                    raise ConfigEntryAuthFailed("奇瑞 App 自动续期凭证已失效，请更新") from refresh_err
                except CaptureAuthError as retry_err:
                    raise ConfigEntryAuthFailed("奇瑞车况令牌续期后仍被拒绝") from retry_err
            else:
                raise ConfigEntryAuthFailed("奇瑞车况登录凭证已被拒绝，请重新登录") from err
        except AppCredentialError as err:
            raise ConfigEntryAuthFailed("奇瑞 App 自动续期凭证已失效，请更新") from err
        except AppTokenError as err:
            raise UpdateFailed("奇瑞 App 暂未返回新的车况令牌") from err
        except ClientResponseError as err:
            if err.status == 429:
                coordinator.update_interval = timedelta(hours=1)
                try:
                    failure = UpdateFailed("奇瑞接口返回限流，自动查询暂停约一小时", retry_after=3600)
                except TypeError:
                    failure = UpdateFailed("奇瑞接口返回限流，自动查询暂停约一小时")
                raise failure from err
            raise UpdateFailed(f"奇瑞车况服务器返回 HTTP {err.status}") from err
        except (ClientError, asyncio.TimeoutError) as err:
            raise UpdateFailed("无法连接奇瑞车况服务器，请检查网络") from err
        except CaptureError as err:
            raise UpdateFailed("奇瑞车况响应无效，请稍后重试") from err
        if coordinator.update_interval != normal_interval:
            coordinator.update_interval = normal_interval
        status["_ha_last_successful_fetch"] = datetime.now(timezone.utc)
        return status

    coordinator = DataUpdateCoordinator(
        hass,
        logger=_LOGGER,
        name=DOMAIN,
        update_method=update,
        update_interval=normal_interval,
    )
    await coordinator.async_config_entry_first_refresh()
    # Migrate entries created when the vehicle list reported airType=0/empty.
    # Only offer HVAC when the read-only vehicle status actually has airState.
    if "airState" in coordinator.data and not {"air_on", "air_off"}.issubset(
        entry.data.get(CONF_CONTROLS, {})
    ):
        air_data = requests_for_token(token_from_entry(dict(entry.data)), {
            **entry.data, CONF_AIR_TYPE: "1",
        })
        hass.config_entries.async_update_entry(entry, data={**entry.data, **air_data})
    if entry.data.get(CONF_APP_REFRESH_TOKEN):
        ir.async_delete_issue(hass, DOMAIN, f"credential_expiring_{entry.entry_id}")
    else:
        _schedule_expiry_warning(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _schedule_expiry_warning(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Raise a Repairs warning when the captured JWT has two days left."""
    issue_id = f"credential_expiring_{entry.entry_id}"
    expiry = token_expiry(entry.data[CONF_CAPTURE])
    if expiry is None:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return

    def warn(_now: datetime | None = None) -> None:
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="credential_expiring",
            translation_placeholders={"expiry": expiry.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M") + "（北京时间）"},
        )

    warning_time = expiry - WARNING_BEFORE_EXPIRY
    if warning_time <= datetime.now(timezone.utc):
        warn()
    else:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        entry.async_on_unload(async_track_point_in_utc_time(hass, warn, warning_time))


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the vehicle."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unloaded
