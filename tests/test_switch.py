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


def _zone3(hass, entry):
    return er.async_get(hass).async_get_entity_id(
        "switch", "denon_advanced_audio", f"{entry.entry_id}_zone_power_zone3"
    )


async def test_missing_zone_leftover_is_removed(hass, receiver, now_playing, config_entry):
    er.async_get(hass).async_get_or_create(
        "switch",
        "denon_advanced_audio",
        f"{config_entry.entry_id}_zone_power_zone3",
        config_entry=config_entry,
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _zone3(hass, config_entry) is None


async def test_leftover_is_kept_if_zones_could_not_be_read(
    hass, receiver, now_playing, config_entry
):
    er.async_get(hass).async_get_or_create(
        "switch",
        "denon_advanced_audio",
        f"{config_entry.entry_id}_zone_power_zone3",
        config_entry=config_entry,
    )
    del receiver.xml[("globals", "4")]
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _zone3(hass, config_entry)


async def test_zone_reported_later_is_added(hass, coordinator, receiver, config_entry):
    assert _zone3(hass, config_entry) is None
    receiver.xml[("globals", "4")] += "<Zone3><Power>1</Power></Zone3>"
    for _ in range(2):
        await coordinator.async_refresh()
        await hass.async_block_till_done()
    assert hass.states.get(_zone3(hass, config_entry)).state == "on"
