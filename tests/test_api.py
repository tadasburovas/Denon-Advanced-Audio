"""Writes: same-value skip, error handling."""

import pytest
from homeassistant.exceptions import HomeAssistantError

# setter, value the fake receiver already has, another value
SETTERS = [
    ("speaker_preset", "1", None),  # a real preset change waits 3 s, covered by the skip only
    ("restorer", "1", "2"),
    ("volume_scale", "1", "2"),
    ("volume_limit", "70", "60"),
    ("volume_power_on_level", "40", "41"),
    ("volume_mute_level", "1", "2"),
    ("network_control", "1", "2"),
    ("airplay", "1", "2"),
    ("subwoofer_level_1", "0", "10"),
    ("subwoofer_level_2", "5", "10"),
    ("auto_lip_sync", "1", "2"),
    ("audio_delay_adjust", "10", "20"),
    ("eco_mode", "2", "1"),
    ("power_on_default", "1", "2"),
    ("on_screen_display", "1", "2"),
    ("auto_standby_main", "4", "1"),
    ("auto_standby_zone2", "4", "1"),
    ("front_display", "1", "2"),
]


@pytest.mark.parametrize(("name", "same", "other"), SETTERS)
async def test_write_only_when_changed(api, receiver, name, same, other):
    setter = getattr(api, f"async_set_{name}")
    await setter(same)
    assert receiver.writes == []
    if other is not None:
        await setter(other)
        assert len(receiver.writes) == 1
        assert f">{other}<" in receiver.writes[0]


async def test_rejected_write_raises(api, receiver):
    receiver.reject_writes = True
    with pytest.raises(HomeAssistantError, match="HTTP 500"):
        await api.async_set_restorer("3")


async def test_write_applied_despite_error(api, receiver):
    receiver.reject_writes = True
    values = iter(["1", "3"])

    async def read():
        return next(values)

    assert await api._set_if_changed("audio", 5, "<Restorer>3</Restorer>", "3", read)


async def test_zone_power_http_error_is_ha_error(api, receiver):
    receiver.online = False
    with pytest.raises(HomeAssistantError):
        await api.async_set_zone_power("MainZone", True)


async def test_unreadable_power_state_is_not_reported_as_off(api, receiver):
    receiver.online = False
    with pytest.raises(HomeAssistantError, match="could not read the power state"):
        await api.async_set_restorer("3")


async def test_all_zones_off_is_reported(api, receiver):
    receiver.xml[("globals", "4")] = "<MainZone><Power>3</Power></MainZone>"
    with pytest.raises(HomeAssistantError, match="no zone powered on"):
        await api.async_set_restorer("3")


async def test_names_are_unescaped(api, receiver):
    receiver.xml[("globals", "6")] = "<MainZone>TV &amp; Sub</MainZone>"
    receiver.xml[("network", "6")] = "<CurrentName>Tom&apos;s AVR</CurrentName>"
    assert (await api.async_get_zone_names())["main"] == "TV & Sub"
    assert (await api.async_get_device_info())["name"] == "Tom's AVR"
