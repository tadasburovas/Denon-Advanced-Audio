"""Fixtures: a fake receiver behind HA's aiohttp mock, telnet replaced by a stub."""

from __future__ import annotations

import re
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.denon_advanced_audio.api import DenonAdvancedAudioApi
from custom_components.denon_advanced_audio.const import DOMAIN

BASE_URL = "http://192.0.2.10"
NOW_PLAYING = {
    "audio_format_raw": "PCM",
    "audio_signal_code": "02",
    "audio_category": "PCM",
    "audio_sample_rate": "48 kHz",
    "video_input_res": "1080p60",
    "video_output_res": "1080p60",
    "sound_mode": "STEREO",
    "input_signal_type": "HDMI",
}


class FakeReceiver:
    """Answers /ajax/ requests; like the real one, a same-value write gives HTTP 500."""

    def __init__(self) -> None:
        self.online = True
        self.reject_writes = False
        self.writes: list[str] = []
        self.reads: list[tuple[str, str]] = []
        self.only_port: int | None = None
        self.xml = {
            (
                "globals",
                "4",
            ): "<MainZone><Power>1</Power></MainZone><Zone2><Power>3</Power></Zone2>",
            ("globals", "6"): "<MainZone>Main</MainZone><Zone2>Zone2</Zone2>",
            ("speakers", "11"): "<SpeakerPreset>1</SpeakerPreset>",
            ("audio", "3"): "<SubwooferLevel1>0</SubwooferLevel1>"
            "<SubwooferLevel2>5</SubwooferLevel2>",
            ("audio", "5"): "<Restorer>1</Restorer>",
            ("audio", "6"): "<AutoLipSync>1</AutoLipSync><Adjust>10</Adjust>",
            ("audio", "7"): "<Scale>1</Scale><Limit>70</Limit><PowerOnLevel>40</PowerOnLevel>"
            "<MuteLevel>1</MuteLevel>",
            ("audio", "9"): '<DynamicEQ gray="0">1</DynamicEQ>',
            ("general", "3"): "<Mode>2</Mode><PowerOnDefault>1</PowerOnDefault>"
            "<OnScreenDisplay>1</OnScreenDisplay>"
            "<AutoStandby><MainZone>4</MainZone><Zone2>4</Zone2></AutoStandby>",
            ("general", "10"): "<Dimmer>1</Dimmer>",
            ("network", "5"): "<Control>1</Control>",
            ("network", "9"): "<AirPlay><Value>1</Value></AirPlay>",
        }

    async def handle(self, method, url, data):
        if not self.online or self.only_port not in (None, url.port):
            raise aiohttp.ClientConnectionError("offline")
        _, _, section, action = url.path.split("/")
        key = (section, url.query["type"])
        if action == "get_config":
            self.reads.append(key)
            return AiohttpClientMockResponse(method, url, text=self.xml.get(key, "<x/>"))
        payload = url.query["data"]
        self.writes.append(payload)
        same = payload in self.xml.get(key, "")
        status = 500 if same or self.reject_writes else 200
        if status == 200 and (m := re.fullmatch(r"<(\w+)>([^<]*)</\1>", payload)):
            self.xml[key] = re.sub(rf"<{m[1]}>[^<]*</{m[1]}>", payload, self.xml[key])
        return AiohttpClientMockResponse(method, url, text="", status=status)


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    return


@pytest.fixture
def receiver(aioclient_mock) -> FakeReceiver:
    fake = FakeReceiver()
    aioclient_mock.get(re.compile(r".*"), side_effect=fake.handle)
    return fake


@pytest.fixture
def now_playing():
    with patch(
        "custom_components.denon_advanced_audio.telnet.DenonTelnetClient.async_query_now_playing",
        AsyncMock(side_effect=lambda: dict(NOW_PLAYING)),
    ) as mock:
        yield mock


@pytest.fixture
def api(hass, receiver, now_playing) -> DenonAdvancedAudioApi:
    return DenonAdvancedAudioApi(BASE_URL, False, async_get_clientsession(hass, verify_ssl=False))


@pytest.fixture
def config_entry(hass) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, data={"base_url": BASE_URL, "verify_ssl": False}, unique_id=BASE_URL
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def coordinator(hass, receiver, now_playing, config_entry):
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    yield config_entry.runtime_data
    await hass.config_entries.async_unload(config_entry.entry_id)
