"""Read-only PTZ telemetry with entry-independent actions."""
from __future__ import annotations

import asyncio
from contextlib import suppress
from homeassistant.config_entries import ConfigEntry, ConfigEntryNotReady
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import CONF_BAICHUAN_PORT, CONF_CHANNEL, CONF_CONNECTION, DOMAIN
from .reader import ReolinkPositionReader
from .runtime import PTZRuntime
from .services import CONFIRM_SCHEMA, async_setup_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register actions before any device connection or setup retry."""
    hass.data.setdefault(DOMAIN, {})
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = entry.data
    reader = ReolinkPositionReader(
        data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD],
        data[CONF_BAICHUAN_PORT], data[CONF_CONNECTION], data[CONF_CHANNEL],
    )
    try:
        initial = await reader.async_open()
    except (Exception, asyncio.CancelledError) as error:
        with suppress(Exception):
            await reader.async_close()
        if isinstance(error, asyncio.CancelledError):
            raise
        raise ConfigEntryNotReady("PTZ position is not available") from error
    runtimes = hass.data.setdefault(DOMAIN, {})
    runtime = runtimes[entry.entry_id] = PTZRuntime(reader, initial)
    try:
        await hass.config_entries.async_forward_entry_setups(entry, ["sensor"])
    except (Exception, asyncio.CancelledError):
        runtimes.pop(entry.entry_id, None)
        await runtime.async_close()
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, ["sensor"]):
        return False
    runtime = hass.data[DOMAIN].pop(entry.entry_id)
    await runtime.async_close()
    return True
