from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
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
    }
)
MAX_MISSED_NOW_PLAYING = 2


class DenonAdvancedAudioCoordinator(DataUpdateCoordinator):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: DenonAdvancedAudioApi) -> None:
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
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )

    async def _async_update_data(self) -> dict:
        try:
            new_data = await self.api.async_get_all()
            if self.data:
                for key, val in new_data.items():
                    if key in NOW_PLAYING_KEYS:
                        self._missed[key] = 0 if val is not None else self._missed.get(key, 0) + 1
                        if self._missed[key] > MAX_MISSED_NOW_PLAYING:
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
            raise UpdateFailed(f"Failed to update: {err}") from err
