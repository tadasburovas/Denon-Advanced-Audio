"""Entity states: confirmed writes shown at once, unknown values not reported as real ones."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .conftest import NOW_PLAYING


def _eid(hass, entry, platform, key):
    eid = er.async_get(hass).async_get_entity_id(
        platform, "denon_advanced_audio", f"{entry.entry_id}_{key}"
    )
    assert eid
    return eid


# platform, unique_id suffix, service, service data, expected state
WRITES = [
    ("select", "restorer", "select_option", {"option": "Medium"}, "Medium"),
    ("select", "volume_scale", "select_option", {"option": "-79.5dB - 18.0dB"}, "-79.5dB - 18.0dB"),
    ("select", "volume_limit", "select_option", {"option": "-20dB"}, "-20dB"),
    ("select", "power_on_level", "select_option", {"option": "-30dB"}, "-30dB"),
    ("select", "mute_level", "select_option", {"option": "-20dB"}, "-20dB"),
    ("select", "network_control", "select_option", {"option": "Off"}, "Off"),
    ("select", "eco_mode", "select_option", {"option": "On"}, "On"),
    ("select", "power_on_default", "select_option", {"option": "On"}, "On"),
    ("select", "on_screen_display", "select_option", {"option": "Off"}, "Off"),
    ("select", "auto_standby_main", "select_option", {"option": "15 min"}, "15 min"),
    ("select", "auto_standby_zone2", "select_option", {"option": "2 hours"}, "2 hours"),
    ("select", "front_display", "select_option", {"option": "Dark"}, "Dark"),
    ("switch", "dynamic_eq", "turn_off", {}, "off"),
    ("switch", "airplay", "turn_off", {}, "off"),
    ("switch", "auto_lip_sync", "turn_off", {}, "off"),
    ("number", "subwoofer_level_1", "set_value", {"value": 1.5}, "1.5"),
    ("number", "subwoofer_level_2", "set_value", {"value": -2}, "-2.0"),
    ("number", "audio_delay_adjust", "set_value", {"value": 40}, "40"),
]


@pytest.mark.parametrize(("platform", "key", "service", "data", "expected"), WRITES)
async def test_write_is_shown_without_a_poll(
    hass, coordinator, receiver, config_entry, platform, key, service, data, expected
):
    eid = _eid(hass, config_entry, platform, key)
    assert hass.states.get(eid).state != expected
    with patch.object(coordinator, "async_request_refresh", AsyncMock()) as refresh:
        await hass.services.async_call(platform, service, {"entity_id": eid, **data}, blocking=True)
    assert hass.states.get(eid).state == expected
    assert len(receiver.writes) == 1
    refresh.assert_awaited_once()


async def test_greyed_out_setting_is_not_shown_as_changed(
    hass, coordinator, receiver, config_entry
):
    receiver.xml[("audio", "9")] = '<DynamicEQ gray="1">1</DynamicEQ>'
    eid = _eid(hass, config_entry, "switch", "dynamic_eq")
    with (
        patch.object(coordinator, "async_request_refresh", AsyncMock()),
        patch.object(coordinator.api, "AUDYSSEY_WAIT_S", 0),
    ):
        await hass.services.async_call("switch", "turn_off", {"entity_id": eid}, blocking=True)
    assert receiver.writes == []
    assert hass.states.get(eid).state == "on"


async def test_containment_survives_one_failed_request(hass, coordinator, receiver, config_entry):
    eid = _eid(hass, config_entry, "number", "containment_amount")
    receiver.xml[("audio", "9")] = '<Containmentamount display="3">4</Containmentamount>'
    await coordinator.async_refresh()
    assert hass.states.get(eid).state == "4"
    with patch.object(coordinator.api, "async_get_audyssey_config", side_effect=TimeoutError):
        await coordinator.async_refresh()
    assert hass.states.get(eid).state == "4"


@pytest.mark.parametrize(
    ("video_in", "video_out", "states"),
    [
        (None, None, ("unknown", "unknown", "unknown")),
        ("No signal", "No signal", ("No signal", "No signal", "No signal")),
        ("No signal", "2160p60", ("No signal", "2160p60", "TV Audio (ARC)")),
        ("1080p60", "2160p60", ("1080p60", "2160p60", "Upscaling")),
        ("2160p50", "No signal", ("2160p50", "No signal", "No signal")),
    ],
)
async def test_video_unknown_is_not_no_signal(
    hass, coordinator, now_playing, config_entry, video_in, video_out, states
):
    now_playing.side_effect = lambda: {
        **NOW_PLAYING,
        "video_input_res": video_in,
        "video_output_res": video_out,
    }
    for _ in range(3):  # a missing answer is dropped on the third poll
        await coordinator.async_refresh()
    keys = ("video_input_res", "video_output_res", "video_scaling")
    assert (
        tuple(hass.states.get(_eid(hass, config_entry, "sensor", k)).state for k in keys) == states
    )


# Users have automations on these: a unique_id must never change or disappear.
ENTITIES = {
    "number/audio_delay_adjust": "Audio Delay",
    "number/containment_amount": "Containment Amount",
    "number/subwoofer_level_1": "Subwoofer Level 1",
    "number/subwoofer_level_2": "Subwoofer Level 2",
    "select/auto_standby_main": "Auto Standby Main Zone",
    "select/auto_standby_zone2": "Auto Standby Zone 2",
    "select/dynamic_volume": "Dynamic Volume",
    "select/eco_mode": "ECO Mode",
    "select/front_display": "Front Display",
    "select/multeq": "MultEQ XT32",
    "select/mute_level": "Mute Level",
    "select/network_control": "Network Control",
    "select/on_screen_display": "On Screen Display",
    "select/power_on_default": "Power On Default",
    "select/power_on_level": "Power On Level",
    "select/reference_level_offset": "Reference Level Offset",
    "select/restorer": "Restorer",
    "select/sound_mode_full": "Sound Mode",
    "select/sound_mode_quick": "Sound Mode (Quick)",
    "select/speaker_preset": "Speaker Preset",
    "select/volume_limit": "Volume Limit",
    "select/volume_scale": "Volume Scale",
    "sensor/audio_category": "Audio Category",
    "sensor/audio_format": "Audio Format",
    "sensor/audio_sample_rate": "Audio Sample Rate",
    "sensor/connection_type": "Connection Type",
    "sensor/dhcp": "DHCP",
    "sensor/input_signal_type": "Input Signal Type",
    "sensor/internet_access": "Internet Access",
    "sensor/ip_address": "IP Address",
    "sensor/mac_ethernet": "MAC Address (Ethernet)",
    "sensor/mac_wifi": "MAC Address (Wi-Fi)",
    "sensor/output_channels": "Output Channels (Estimated)",
    "sensor/physical_connection": "Physical Connection",
    "sensor/router_access": "Router Access",
    "sensor/sound_mode": "Sound Mode",
    "sensor/video_input_res": "Video Input Resolution",
    "sensor/video_output_res": "Video Output Resolution",
    "sensor/video_scaling": "Video Scaling",
    "switch/airplay": "AirPlay",
    "switch/auto_lip_sync": "Auto Lip Sync",
    "switch/dynamic_eq": "Dynamic EQ",
    "switch/lfc": "LFC",
    "switch/zone_power_main": "Main Zone Power",
    "switch/zone_power_zone2": "Zone 2 Power",
    "switch/zone_power_zone3": "Zone 3 Power",
    "switch/zone_power_zone4": "Zone 4 Power",
}


async def test_unique_ids_and_names(hass, receiver, now_playing, config_entry):
    receiver.xml[("globals", "4")] += (
        "<Zone3><Power>1</Power></Zone3><Zone4><Power>3</Power></Zone4>"
    )
    receiver.xml[("globals", "6")] = "<x/>"  # no names of its own: the default ones are used
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    entries = er.async_entries_for_config_entry(er.async_get(hass), config_entry.entry_id)
    prefix = f"{config_entry.entry_id}_"
    assert {
        f"{e.domain}/{e.unique_id.removeprefix(prefix)}": e.original_name for e in entries
    } == ENTITIES


async def test_device_info(hass, receiver, now_playing, config_entry):
    receiver.xml[("network", "2")] = "<MacAddress><Ethernet>0005cd112233</Ethernet></MacAddress>"
    receiver.xml[("network", "6")] = (
        "<DefaultName>Denon AVR-X3700H</DefaultName><CurrentName>Den</CurrentName>"
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), config_entry.entry_id)
    assert device.identifiers == {("denon_advanced_audio", config_entry.entry_id)}
    assert (device.manufacturer, device.model, device.name) == ("Denon", "AVR-X3700H", "Den")
    assert device.connections == {(dr.CONNECTION_NETWORK_MAC, "00:05:cd:11:22:33")}
