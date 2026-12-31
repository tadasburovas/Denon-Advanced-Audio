from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DenonAdvancedAudioApi
from .const import DOMAIN
from .coordinator import DenonConfigEntry
from .entity import DenonBaseEntity

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class DenonSwitchDescription(SwitchEntityDescription):
    """An on/off setting; the receiver uses 1 for on and 2 for off."""

    data_key: str
    set_fn: Callable[[DenonAdvancedAudioApi, bool], Awaitable[bool | None]]


@dataclass(frozen=True, kw_only=True)
class DenonZoneDescription(SwitchEntityDescription):
    zone_key: str  # element name in the receiver's XML
    name_key: str  # key in zone_names and in the api's zone power result

    @property
    def data_key(self) -> str:
        return f"zone_power_{self.name_key}"


SWITCHES = (
    DenonSwitchDescription(
        key="dynamic_eq",
        data_key="dynamic_eq",
        set_fn=lambda api, on: api.async_set_dynamic_eq(on),
    ),
    DenonSwitchDescription(
        key="lfc",
        data_key="lfc",
        set_fn=lambda api, on: api.async_set_lfc(on),
    ),
    DenonSwitchDescription(
        key="airplay",
        data_key="airplay",
        set_fn=lambda api, on: api.async_set_airplay("1" if on else "2"),
    ),
    DenonSwitchDescription(
        key="auto_lip_sync",
        data_key="auto_lip_sync",
        set_fn=lambda api, on: api.async_set_auto_lip_sync("1" if on else "2"),
    ),
)
ZONES = (
    DenonZoneDescription(key="zone_power_main", zone_key="MainZone", name_key="main"),
    DenonZoneDescription(key="zone_power_zone2", zone_key="Zone2", name_key="zone2"),
)
# Zones 3 and 4 exist only on some models.
OPTIONAL_ZONES = (
    DenonZoneDescription(key="zone_power_zone3", zone_key="Zone3", name_key="zone3"),
    DenonZoneDescription(key="zone_power_zone4", zone_key="Zone4", name_key="zone4"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DenonConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(DenonSwitch(coordinator, description) for description in SWITCHES)
    async_add_entities(DenonZonePowerSwitch(coordinator, description) for description in ZONES)

    # A zone missing from the first answer (e.g. the request failed) is added as soon as the
    # receiver reports it.
    pending = list(OPTIONAL_ZONES)

    @callback
    def add_reported_zones() -> None:
        found = [zone for zone in pending if coordinator.data.get(zone.data_key) is not None]
        if found:
            pending[:] = [zone for zone in pending if zone not in found]
            async_add_entities(DenonZonePowerSwitch(coordinator, zone) for zone in found)

    add_reported_zones()
    entry.async_on_unload(coordinator.async_add_listener(add_reported_zones))

    # Earlier versions created both switches for every model. Remove the leftovers only when the
    # receiver did answer; HA restores the entity id if the zone is reported later after all.
    if coordinator.data.get("zone_power_main") is not None:
        registry = er.async_get(hass)
        for zone in pending:
            unique_id = f"{entry.entry_id}_{zone.key}"
            if entity_id := registry.async_get_entity_id("switch", DOMAIN, unique_id):
                registry.async_remove(entity_id)


class DenonSwitch(DenonBaseEntity, SwitchEntity):
    entity_description: DenonSwitchDescription

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.data.get(self.entity_description.data_key)
        return {"1": True, "2": False}.get(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)

    async def _set(self, on: bool) -> None:
        description = self.entity_description
        await self._async_write(
            description.data_key,
            "1" if on else "2",
            description.set_fn(self.coordinator.api, on),
        )


class DenonZonePowerSwitch(DenonBaseEntity, SwitchEntity):
    entity_description: DenonZoneDescription

    @property
    def name(self) -> str | None:
        """The receiver's own zone name if it has one, else the translated default."""
        zone_names = self.coordinator.data.get("zone_names") or {}
        custom_name = (zone_names.get(self.entity_description.name_key) or "").strip()
        return f"{custom_name} Power" if custom_name else super().name

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.data.get(self.entity_description.data_key)
        return {"1": True, "2": False, "3": False}.get(value)

    @property
    def available(self) -> bool:
        return (
            super().available
            and self.coordinator.data.get(self.entity_description.data_key) is not None
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set_power(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set_power(False)

    async def _set_power(self, on: bool) -> None:
        api = self.coordinator.api
        # Telnet first: it answers in well under a second and, unlike the /ajax/ Power request (accepted with HTTP 200 but
        # ignored by the receiver in some standby states), it always works. Fast power-up matters: the receiver's HDMI
        # re-sync must finish before the TV shows its picture. The HTTP request is the fallback (telnet busy/unreachable).
        try:
            sent = await api.async_telnet_zone_power(self.entity_description.zone_key, on)
            if sent and await api.async_wait_zone_power(
                self.entity_description.zone_key, on, timeout=4.0
            ):
                return
            try:
                await api.async_set_zone_power(self.entity_description.zone_key, on)
            except HomeAssistantError as err:
                if on or not sent:
                    raise
                # Depending on Network Control, the web UI goes away together with the power.
                _LOGGER.debug(
                    "No HTTP answer after switching %s off: %s",
                    self.entity_description.zone_key,
                    err,
                )
                return
            if await api.async_wait_zone_power(self.entity_description.zone_key, on, timeout=6.0):
                return
            state = (await api.async_get_zone_power()).get(self.entity_description.name_key)
            if state is None:
                _LOGGER.warning(
                    "Could not confirm the power state of %s", self.entity_description.zone_key
                )
            elif (state == "1") != on:
                raise HomeAssistantError(
                    f"The receiver did not turn {'on' if on else 'off'} {self.entity_description.zone_key}"
                )
        finally:
            await self.coordinator.async_request_refresh()
