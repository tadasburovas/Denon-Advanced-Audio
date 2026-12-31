from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import DenonAdvancedAudioCoordinator


class DenonBaseEntity(CoordinatorEntity[DenonAdvancedAudioCoordinator]):
    _attr_has_entity_name = True

    def __init__(
        self, coordinator: DenonAdvancedAudioCoordinator, description: EntityDescription
    ) -> None:
        """The description key ends the unique_id, so it must never change."""
        super().__init__(coordinator)
        self.entity_description = description
        self._entry_id = coordinator.config_entry.entry_id
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{self._entry_id}_{description.key}"

    async def _async_write(self, key: str, value: str, write: Awaitable[bool | None]) -> None:
        """Send a setting and show it right away instead of waiting for the next poll.

        A setter returns False if the receiver left the setting unchanged (greyed out).
        """
        if await write is not False:
            self.coordinator.async_set_confirmed(key, value)
        await self.coordinator.async_request_refresh()

    @property
    def device_info(self) -> DeviceInfo:
        d = self.coordinator.device_info_data or {}
        # Only what the receiver reported: an empty value would clear the one HA already has.
        optional: dict[str, Any] = {}
        if d.get("sw_version"):
            optional["sw_version"] = d["sw_version"]
        if d.get("mac"):
            optional["connections"] = {(CONNECTION_NETWORK_MAC, d["mac"])}
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry_id)},
            manufacturer=MANUFACTURER,
            model=d.get("model") or "AVR",
            name=d.get("name") or "Denon Advanced Audio",
            **optional,
        )
