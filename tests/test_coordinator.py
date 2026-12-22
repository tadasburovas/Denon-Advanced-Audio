"""Lost connection and stale values."""

from homeassistant.config_entries import ConfigEntryState

from .conftest import NOW_PLAYING


def _no_telnet():
    return dict.fromkeys(NOW_PLAYING)


async def test_offline_marks_unavailable_and_recovers(coordinator, receiver, now_playing):
    assert coordinator.last_update_success
    receiver.online = False
    now_playing.side_effect = _no_telnet
    await coordinator.async_refresh()
    assert not coordinator.last_update_success

    receiver.online = True
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert coordinator.data["zone_power_main"] == "1"


async def test_setup_retries_when_offline(hass, receiver, now_playing, config_entry):
    receiver.online = False
    now_playing.side_effect = _no_telnet
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_one_failed_endpoint_keeps_last_value(coordinator, receiver):
    del receiver.xml[("audio", "5")]
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert coordinator.data["restorer"] == "1"


async def test_now_playing_expires_after_two_missed_polls(coordinator, now_playing):
    now_playing.side_effect = _no_telnet
    for _ in range(2):
        await coordinator.async_refresh()
        assert coordinator.data["sound_mode"] == "STEREO"
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert coordinator.data["sound_mode"] is None
