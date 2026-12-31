from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import DenonAdvancedAudioApi
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

# Telnet values: one missed answer is normal (the receiver has a single telnet slot), so the last
# value is kept for a few polls and then dropped instead of being shown forever.
NOW_PLAYING_KEYS = frozenset(
    {
        "audio_format_raw",
        "audio_signal_code",
        "audio_category",
        "audio_sample_rate",
        "video_input_res",
        "video_output_res",
        "sound_mode",
        "input_signal_type",
        "sound_mode_list",
    }
)
MAX_MISSED_NOW_PLAYING = 2
# Same for the settings when only telnet still answers. Zone names stay: they name the switches.
MAX_MISSED_HTTP = 2
# HA's default of 10 s would leave the UI behind when several settings are changed in a row.
REFRESH_COOLDOWN = 3.0
# Zone names and network details rarely change, so they are not read on every poll.
SLOW_INTERVAL = 600.0

type DenonConfigEntry = ConfigEntry[DenonAdvancedAudioCoordinator]


class DenonAdvancedAudioCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(
        self, hass: HomeAssistant, entry: DenonConfigEntry, api: DenonAdvancedAudioApi
    ) -> None:
        self.api = api
        self.device_info_data: dict = {"model": None, "name": None, "mac": None, "sw_version": None}
        # Best-effort memory of which Sound Mode quick-select category (Movie/Music/Game/Pure)
        # is active. The receiver only reports the resolved concrete mode, which is ambiguous
        # for modes shared across categories -- see select.py's SOUND_MODE_* comments. Not
        # persisted across restarts, and self-heals whenever an unambiguous mode is observed.
        self.last_sound_mode_family: str | None = None
        # Best-effort memory of which Pure submode (Direct/Pure Direct/Auto) was last active.
        # Unlike Movie/Music/Game, Pure has no working "jump to category, keep last submode"
        # telnet command -- probing found MSPURE is simply a no-op, not a real category-select
        # -- so the Sound Mode (Quick) Pure button sends whichever submode is remembered here
        # instead. Not persisted across restarts.
        self.last_pure_submode: str | None = None
        self._missed: dict[str, int] = {}
        self._missed_http = 0
        self._slow_due = 0.0  # event loop time of the next slow read; 0 = at the next poll
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
            request_refresh_debouncer=Debouncer(
                hass, _LOGGER, cooldown=REFRESH_COOLDOWN, immediate=True
            ),
        )

    @callback
    def async_set_confirmed(self, key: str, value: str) -> None:
        """Show a value the receiver has just accepted; the next poll verifies it."""
        self.data = {**self.data, key: value}
        self.async_update_listeners()

    @callback
    def async_forget_active_sound_mode(self) -> None:
        """After a mode change the list still holds, but not its mark of the active mode.

        The receiver needs a few seconds before it can send the list again.
        """
        if modes := self.data.get("sound_mode_list"):
            modes = [mode._replace(active=False) for mode in modes]
            self.data = {**self.data, "sound_mode_list": modes}

    def _changed(self, new_data: dict[str, Any], *keys: str) -> bool:
        return any(new_data[key] not in (None, self.data.get(key)) for key in keys)

    async def _async_update_data(self) -> dict:
        try:
            now = self.hass.loop.time()
            include_slow = now >= self._slow_due
            new_data = await self.api.async_get_all(include_slow=include_slow)
            self._missed_http = 0 if self.api.http_answered else self._missed_http + 1
            if self._missed_http:
                self._slow_due = 0.0  # read again after a reconnect: the address may have changed
            elif include_slow and new_data["network_ip"] and new_data["zone_names"]["main"]:
                self._slow_due = now + SLOW_INTERVAL  # otherwise incomplete: retry next poll
            if self.data:
                if self._changed(new_data, "audio_format_raw", "input_signal_type"):
                    # Other modes may be possible now.
                    self.data = {**self.data, "sound_mode_list": None}
                elif self._changed(new_data, "sound_mode"):
                    self.async_forget_active_sound_mode()
                for key, val in new_data.items():
                    if key in NOW_PLAYING_KEYS:
                        self._missed[key] = 0 if val is not None else self._missed.get(key, 0) + 1
                        if self._missed[key] > MAX_MISSED_NOW_PLAYING:
                            continue
                    elif key != "zone_names" and self._missed_http > MAX_MISSED_HTTP:
                        continue
                    if val is None and self.data.get(key) is not None:
                        new_data[key] = self.data[key]
                    elif isinstance(val, dict) and isinstance(self.data.get(key), dict):
                        # Merge nested dictionaries like zone_names
                        for sub_key, sub_val in val.items():
                            if sub_val is None and self.data[key].get(sub_key) is not None:
                                val[sub_key] = self.data[key][sub_key]
            return new_data
        except Exception as err:
            self._slow_due = 0.0
            raise UpdateFailed(f"Failed to update: {err}") from err
