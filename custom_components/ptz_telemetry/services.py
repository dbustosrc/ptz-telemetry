"""Stable integration actions, independent of device setup and availability."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from .const import DOMAIN
from .runtime import not_ready

CONFIRM_SCHEMA = vol.Schema({
    vol.Required("entity_id"): cv.entity_id,
    vol.Required("pan"): vol.Coerce(int), vol.Required("tilt"): vol.Coerce(int),
    vol.Optional("destination", default=""): vol.All(cv.string, vol.Length(max=100)),
    vol.Optional("tolerance", default=25): vol.All(vol.Coerce(int), vol.Range(min=0, max=200)),
    vol.Optional("interval", default=0.25): vol.All(vol.Coerce(float), vol.Range(min=0.1, max=2)),
    vol.Optional("timeout", default=12): vol.All(vol.Coerce(float), vol.Range(min=1, max=60)),
})
READY_SCHEMA = vol.Schema({vol.Required("entity_id"): cv.entity_id})


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    def runtime_for(entity_id):
        entity = er.async_get(hass).async_get(entity_id)
        if entity is None or entity.platform != DOMAIN:
            raise ServiceValidationError("Entity is not a configured PTZ telemetry sensor")
        runtime = hass.data.get(DOMAIN, {}).get(entity.config_entry_id)
        if (runtime is None or runtime.closed or runtime.sensor is None
                or runtime.sensor.entity_id != entity_id):
            return None
        return runtime

    async def async_confirm(call: ServiceCall) -> dict:
        runtime = runtime_for(call.data["entity_id"])
        return not_ready() if runtime is None else await runtime.confirm(call)

    async def async_ready(call: ServiceCall) -> dict:
        runtime = runtime_for(call.data["entity_id"])
        return ({"ready": False, "reason": "not_ready", "measured_at": None}
                if runtime is None else await runtime.check_ready())

    hass.services.async_register(DOMAIN, "confirm_destination", async_confirm,
        schema=CONFIRM_SCHEMA, supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "check_ready", async_ready,
        schema=READY_SCHEMA, supports_response=SupportsResponse.ONLY)
