from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DenonAdvancedAudioApi
from .coordinator import DenonConfigEntry
from .entity import DenonBaseEntity


@dataclass(frozen=True, kw_only=True)
class DenonNumberDescription(NumberEntityDescription):
    """A number setting; the receiver stores it as an integer, `scale` times the shown value."""

    data_key: str
    set_fn: Callable[[DenonAdvancedAudioApi, str], Awaitable[bool | None]]
    scale: int = 1
    enabled_key: str | None = None


def _subwoofer_level(
    number: int, set_fn: Callable[[DenonAdvancedAudioApi, str], Awaitable[bool | None]]
) -> DenonNumberDescription:
    return DenonNumberDescription(
        key=f"subwoofer_level_{number}",
        data_key=f"subwoofer_level_{number}",
        native_min_value=-12.0,
        native_max_value=12.0,
        native_step=0.5,
        native_unit_of_measurement="dB",
        mode=NumberMode.SLIDER,
        scale=10,
        set_fn=set_fn,
    )


NUMBERS = (
    _subwoofer_level(1, lambda api, value: api.async_set_subwoofer_level_1(value)),
    _subwoofer_level(2, lambda api, value: api.async_set_subwoofer_level_2(value)),
    DenonNumberDescription(
        key="audio_delay_adjust",
        data_key="audio_delay_adjust",
        native_min_value=0,
        native_max_value=999,
        native_step=1,
        native_unit_of_measurement="ms",
        mode=NumberMode.BOX,
        set_fn=lambda api, value: api.async_set_audio_delay_adjust(value),
    ),
    DenonNumberDescription(
        key="containment_amount",
        data_key="containment_amount",
        native_min_value=1,
        native_max_value=7,
        native_step=1,
        mode=NumberMode.SLIDER,
        enabled_key="containment_amount_enabled",
        set_fn=lambda api, value: api.async_set_containment_amount(value),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DenonConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(DenonNumber(entry.runtime_data, description) for description in NUMBERS)


class DenonNumber(DenonBaseEntity, NumberEntity):
    entity_description: DenonNumberDescription

    @property
    def available(self) -> bool:
        enabled_key = self.entity_description.enabled_key
        return super().available and (
            enabled_key is None or bool(self.coordinator.data.get(enabled_key))
        )

    @property
    def native_value(self) -> float | None:
        raw = self.coordinator.data.get(self.entity_description.data_key)
        try:
            value = int(raw)
        except (ValueError, TypeError):
            return None
        scale = self.entity_description.scale
        return value if scale == 1 else value / scale

    async def async_set_native_value(self, value: float) -> None:
        description = self.entity_description
        raw = str(int(round(value * description.scale)))
        await self._async_write(
            description.data_key, raw, description.set_fn(self.coordinator.api, raw)
        )
