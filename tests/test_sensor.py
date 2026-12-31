"""Audio sensors: format classification, channel estimates and their states."""

import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.denon_advanced_audio.sensor import (
    category_from_sysda,
    channels_from_sysda,
    compute_output_channels,
)

from .conftest import NOW_PLAYING


@pytest.mark.parametrize(
    ("sysda", "category", "channels"),
    [
        (None, None, None),
        ("  ", None, None),
        ("Dolby Audio - DD", "Dolby", "5.1"),
        ("Dolby Audio - DD+", "Dolby", "5.1"),
        ("Dolby Atmos", "Dolby", "7.1.4"),
        ("DTS", "DTS", "5.1"),
        ("DTS-HD MA", "DTS", "5.1"),
        ("DTS:X", "DTS", "7.1.4"),
        ("PCM", "PCM", "2.0"),
        ("Multi Ch PCM", "Multi-ch PCM", "7.1"),
        ("Analog", "Analog", "2.0"),
        ("FLAC", "FLAC", None),
        ("MP3", "MP3", None),
        ("something new", "Something New", None),
    ],
)
def test_format_classification(sysda, category, channels):
    assert category_from_sysda(sysda) == category
    assert channels_from_sysda(sysda) == channels


@pytest.mark.parametrize(
    ("mode", "source", "has_sub", "expected"),
    [
        (None, "5.1", True, "5.1"),
        ("STEREO", "5.1", True, "2.1"),
        ("STEREO", "5.1", False, "2.0"),
        ("PURE DIRECT", "5.1", True, "2.1"),
        ("DIRECT", "5.1", True, "5.1"),
        ("DIRECT", None, True, "2.1"),
        ("MCH STEREO", "2.0", True, "7.1"),
        ("NEURAL:X", "2.0", True, "7.1.4"),
        ("DOLBY ATMOS", None, True, "7.1.4"),
        ("AUTO", None, True, "5.1"),
        ("DOLBY AUDIO-DD", "5.1", True, "5.1"),
        ("DOLBY AUDIO-DSUR", None, True, "2.1"),
    ],
)
def test_output_channel_estimate(mode, source, has_sub, expected):
    assert compute_output_channels(mode, source, has_sub=has_sub) == expected


def _state(hass, entry, key):
    eid = er.async_get(hass).async_get_entity_id(
        "sensor", "denon_advanced_audio", f"{entry.entry_id}_{key}"
    )
    return hass.states.get(eid)


async def test_audio_sensor_states(hass, coordinator, now_playing, config_entry):
    now_playing.side_effect = lambda: {
        **NOW_PLAYING,
        "audio_format_raw": "Dolby Audio - DD+",
        "audio_signal_code": "03",
        "audio_category": "Dolby",
        "sound_mode": "DOLBY AUDIO-DD+",
        "input_signal_type": "eARC",
    }
    await coordinator.async_refresh()
    audio_format = _state(hass, config_entry, "audio_format")
    assert audio_format.state == "Dolby Audio - DD+"
    assert audio_format.attributes["signal_code"] == "03"
    assert audio_format.attributes["sample_rate"] == "48 kHz"
    category = _state(hass, config_entry, "audio_category")
    assert category.state == "Dolby"
    assert category.attributes["sysda_raw"] == "Dolby Audio - DD+"
    assert _state(hass, config_entry, "audio_sample_rate").state == "48 kHz"
    assert _state(hass, config_entry, "sound_mode").state == "DOLBY AUDIO-DD+"
    assert _state(hass, config_entry, "input_signal_type").state == "eARC"


async def test_category_falls_back_to_the_signal_code(hass, coordinator, now_playing, config_entry):
    now_playing.side_effect = lambda: {
        **NOW_PLAYING,
        "audio_format_raw": "",
        "audio_category": "DTS",
    }
    await coordinator.async_refresh()
    assert _state(hass, config_entry, "audio_category").state == "DTS"


async def test_audio_sensors_become_unknown_without_telnet(
    hass, coordinator, now_playing, config_entry
):
    now_playing.side_effect = lambda: dict.fromkeys(NOW_PLAYING)
    for _ in range(3):
        await coordinator.async_refresh()
    for key in ("audio_format", "audio_category", "audio_sample_rate", "sound_mode"):
        assert _state(hass, config_entry, key).state == "unknown"
