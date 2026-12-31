"""Diagnostics download. Addresses and user-chosen names are redacted."""

from __future__ import annotations

from typing import Any

import yarl
from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_BASE_URL, CONF_VERIFY_SSL
from .coordinator import DenonConfigEntry

TO_REDACT = {
    "mac",
    "name",
    "network_ip",
    "network_mac_ethernet",
    "network_mac_wifi",
    "zone_names",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: DenonConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    url = yarl.URL(entry.data[CONF_BASE_URL])
    error = coordinator.last_exception
    return {
        "connection": {
            "scheme": url.scheme,
            "port": url.port,
            "verify_ssl": entry.data[CONF_VERIFY_SSL],
        },
        "device": async_redact_data(coordinator.device_info_data, TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        # Only the type: the message can contain the receiver's address.
        "last_error": type(error).__name__ if error else None,
        "http_answered": coordinator.api.http_answered,
        "data": async_redact_data(coordinator.data, TO_REDACT),
    }
