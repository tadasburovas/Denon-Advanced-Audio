"""Zone power: telnet first, HTTP fallback, failures reported."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er


async def _call(hass, entry, service):
    eid = er.async_get(hass).async_get_entity_id(
        "switch", "denon_advanced_audio", f"{entry.entry_id}_zone_power_main"
    )
    await hass.services.async_call("switch", service, {"entity_id": eid}, blocking=True)


def _patch(api, *, sent, reached, state="1", http=None):
    return patch.multiple(
        api,
        async_telnet_zone_power=AsyncMock(return_value=sent),
        async_wait_zone_power=AsyncMock(side_effect=reached),
        async_set_zone_power=AsyncMock(side_effect=http),
        async_get_zone_power=AsyncMock(return_value={"main": state}),
    )


async def test_telnet_is_enough(hass, coordinator, config_entry):
    with _patch(coordinator.api, sent=True, reached=[True]):
        await _call(hass, config_entry, "turn_on")
        coordinator.api.async_set_zone_power.assert_not_awaited()


async def test_http_fallback(hass, coordinator, config_entry):
    with _patch(coordinator.api, sent=False, reached=[True]):
        await _call(hass, config_entry, "turn_on")
        coordinator.api.async_set_zone_power.assert_awaited_once_with("MainZone", True)


async def test_ignored_command_raises(hass, coordinator, config_entry):
    with (
        _patch(coordinator.api, sent=True, reached=[False, False], state="3"),
        pytest.raises(HomeAssistantError, match="did not turn on"),
    ):
        await _call(hass, config_entry, "turn_on")


async def test_off_with_web_ui_gone_is_not_an_error(hass, coordinator, config_entry):
    err = HomeAssistantError("gone")
    with _patch(coordinator.api, sent=True, reached=[False], state=None, http=err):
        await _call(hass, config_entry, "turn_off")


async def test_unreachable_raises(hass, coordinator, config_entry):
    err = HomeAssistantError("gone")
    with (
        _patch(coordinator.api, sent=False, reached=[False], http=err),
        pytest.raises(HomeAssistantError, match="gone"),
    ):
        await _call(hass, config_entry, "turn_off")
