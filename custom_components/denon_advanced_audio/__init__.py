from __future__ import annotations

import logging

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DenonAdvancedAudioApi
from .const import CONF_BASE_URL, CONF_VERIFY_SSL
from .coordinator import DenonAdvancedAudioCoordinator, DenonConfigEntry

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.NUMBER, Platform.SELECT, Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: DenonConfigEntry) -> bool:
    session = async_get_clientsession(hass, verify_ssl=entry.data[CONF_VERIFY_SSL])
    api = DenonAdvancedAudioApi(
        base_url=entry.data[CONF_BASE_URL],
        verify_ssl=entry.data[CONF_VERIFY_SSL],
        session=session,
    )
    coordinator = DenonAdvancedAudioCoordinator(hass=hass, entry=entry, api=api)
    await coordinator.async_config_entry_first_refresh()

    try:
        coordinator.device_info_data = await api.async_get_device_info()
    except Exception as err:
        _LOGGER.warning("Could not retrieve Denon device info: %s", err)

    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DenonConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
