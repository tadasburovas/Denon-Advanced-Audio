from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import DenonConfigEntry
from .entity import DenonBaseEntity
from .telnet import NO_SIGNAL

CONNECTION_MAP = {"1": "Wi-Fi", "2": "Not connected", "3": "Wired (Ethernet)"}
DHCP_MAP = {"1": "On", "2": "Off"}
DIAG_MAP = {"1": "OK", "2": "Failed", "3": "OK"}


def category_from_sysda(sysda: str | None) -> str | None:
    if not sysda:
        return None
    s = sysda.upper().strip()
    if not s:
        return None
    if (
        "ATMOS" in s
        or "DOLBY" in s
        or "TRUEHD" in s
        or s == "DD"
        or s.startswith("DD ")
        or s.startswith("DD+")
    ):
        return "Dolby"
    if "DTS" in s:
        return "DTS"
    if "PCM" in s:
        if "MULTI" in s:
            return "Multi-ch PCM"
        return "PCM"
    if "ANALOG" in s:
        return "Analog"
    for token in ("MPEG", "AAC", "MP3", "FLAC", "ALAC", "WAV", "DSD", "WMA"):
        if token in s:
            return token
    return sysda.strip().title()


def channels_from_sysda(sysda: str | None) -> str | None:
    if not sysda:
        return None
    s = sysda.upper()
    if "ATMOS" in s or "DTS:X" in s or "TRUEHD" in s:
        return "7.1.4"
    if "DD+" in s or "DTS-HD" in s:
        return "5.1"
    if s.startswith("DD") or s == "DTS" or " DD" in s or " DTS" in s:
        return "5.1"
    if "MULTI" in s:
        return "7.1"
    if "PCM" in s:
        return "2.0"
    if "ANALOG" in s:
        return "2.0"
    return None


def compute_output_channels(
    sound_mode: str | None, input_channels: str | None, has_sub: bool = True
) -> str | None:
    if not sound_mode:
        return input_channels
    m = sound_mode.upper()
    sub = ".1" if has_sub else ".0"

    if m in ("STEREO", "PURE DIRECT"):
        return f"2{sub}"
    if "MCH STEREO" in m or "MULTI CH STEREO" in m:
        return f"7{sub}"
    if m == "DIRECT":
        return input_channels or f"2{sub}"
    if "ATMOS" in m or (input_channels and ".4" in input_channels):
        return f"7{sub}.4"
    if "DTS:X" in m or "NEURAL" in m:
        return f"7{sub}.4"
    if m in ("MOVIE", "MUSIC", "GAME", "AUTO"):
        return input_channels or f"5{sub}"
    return input_channels or f"2{sub}"


def _mac(raw: str | None) -> str | None:
    if raw and len(raw) == 12:
        return ":".join(raw[i : i + 2] for i in range(0, 12, 2))
    return raw


def _resolution_rank(res: str) -> int:
    if "480" in res:
        return 1
    if "576" in res:
        return 2
    if "720" in res:
        return 3
    if "1080" in res:
        return 4
    if "2160" in res or "4K" in res:
        return 5
    if "4320" in res or "8K" in res:
        return 6
    return 0


def _video_scaling(data: dict[str, Any]) -> str | None:
    video_in, video_out = data.get("video_input_res"), data.get("video_output_res")
    if not video_in or not video_out:
        return None  # no telnet answer: unknown, not "no signal"
    if video_out == NO_SIGNAL:
        return NO_SIGNAL  # e.g. the TV is off
    if video_in == NO_SIGNAL:
        return "TV Audio (ARC)"
    if video_in == video_out:
        return "Passthrough"
    rank_in, rank_out = _resolution_rank(video_in), _resolution_rank(video_out)
    if rank_out > rank_in:
        return "Upscaling"
    if rank_out < rank_in:
        return "Downscaling"
    return "Different"


def _video_output_attributes(data: dict[str, Any]) -> dict[str, Any]:
    video_in, video_out = data.get("video_input_res"), data.get("video_output_res")
    return {
        "input_res": video_in,
        "output_res": video_out,
        "passthrough": video_in not in (None, NO_SIGNAL) and video_in == video_out,
    }


def _has_subwoofer(data: dict[str, Any]) -> bool:
    return data.get("subwoofer_level_1") is not None or data.get("subwoofer_level_2") is not None


def _output_channels(data: dict[str, Any]) -> str | None:
    return compute_output_channels(
        data.get("sound_mode"),
        channels_from_sysda(data.get("audio_format_raw")),
        has_sub=_has_subwoofer(data),
    )


@dataclass(frozen=True, kw_only=True)
class DenonSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], str | None]
    attributes_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    entity_category: EntityCategory | None = EntityCategory.DIAGNOSTIC


def _mapped(key: str, data_key: str, values: dict[str, str]) -> DenonSensorDescription:
    """Describe a sensor with coded values; an unknown code is shown as it is."""
    return DenonSensorDescription(
        key=key, value_fn=lambda data: values.get(data.get(data_key), data.get(data_key))
    )


SENSORS = (
    DenonSensorDescription(key="ip_address", value_fn=lambda data: data.get("network_ip")),
    DenonSensorDescription(
        key="mac_ethernet", value_fn=lambda data: _mac(data.get("network_mac_ethernet"))
    ),
    DenonSensorDescription(
        key="mac_wifi", value_fn=lambda data: _mac(data.get("network_mac_wifi"))
    ),
    _mapped("connection_type", "network_connection", CONNECTION_MAP),
    _mapped("dhcp", "network_dhcp", DHCP_MAP),
    _mapped("physical_connection", "diag_physical", DIAG_MAP),
    _mapped("router_access", "diag_router", DIAG_MAP),
    _mapped("internet_access", "diag_internet", DIAG_MAP),
    DenonSensorDescription(
        key="audio_format",
        value_fn=lambda data: data.get("audio_format_raw"),
        attributes_fn=lambda data: {
            "signal_code": data.get("audio_signal_code"),
            "signal_category_raw": data.get("audio_category"),
            "sample_rate": data.get("audio_sample_rate"),
        },
    ),
    DenonSensorDescription(
        key="audio_category",
        value_fn=lambda data: (
            category_from_sysda(data.get("audio_format_raw")) or data.get("audio_category")
        ),
        attributes_fn=lambda data: {
            "signal_code": data.get("audio_signal_code"),
            "category_from_ssinfaissig": data.get("audio_category"),
            "sysda_raw": data.get("audio_format_raw"),
        },
    ),
    DenonSensorDescription(
        key="audio_sample_rate", value_fn=lambda data: data.get("audio_sample_rate")
    ),
    DenonSensorDescription(
        key="video_input_res", value_fn=lambda data: data.get("video_input_res") or None
    ),
    DenonSensorDescription(
        key="video_output_res",
        value_fn=lambda data: data.get("video_output_res") or None,
        attributes_fn=_video_output_attributes,
    ),
    DenonSensorDescription(key="video_scaling", value_fn=_video_scaling),
    DenonSensorDescription(key="sound_mode", value_fn=lambda data: data.get("sound_mode") or None),
    DenonSensorDescription(
        key="input_signal_type", value_fn=lambda data: data.get("input_signal_type") or None
    ),
    DenonSensorDescription(
        key="output_channels",
        entity_registry_enabled_default=False,
        value_fn=_output_channels,
        attributes_fn=lambda data: {
            "source_channels": channels_from_sysda(data.get("audio_format_raw")),
            "sound_mode": data.get("sound_mode"),
            "subwoofer_detected": _has_subwoofer(data),
            "is_derived": True,
            "note": "Estimated from format/mode heuristics; not reported by the receiver.",
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DenonConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(DenonSensor(entry.runtime_data, description) for description in SENSORS)


class DenonSensor(DenonBaseEntity, SensorEntity):
    entity_description: DenonSensorDescription

    @property
    def native_value(self) -> str | None:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        attributes_fn = self.entity_description.attributes_fn
        return attributes_fn(self.coordinator.data) if attributes_fn else None
