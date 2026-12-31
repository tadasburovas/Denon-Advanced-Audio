from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DenonAdvancedAudioApi
from .coordinator import DenonAdvancedAudioCoordinator, DenonConfigEntry
from .entity import DenonBaseEntity
from .telnet import SoundModeEntry

VOLUME_LIMIT_OPTIONS = ["Off"] + [f"-{i}dB" for i in range(20, 0, -1)] + ["0dB"]
POWER_ON_LEVEL_OPTIONS = (
    [f"-{i}dB" for i in range(80, 0, -1)] + ["0dB"] + [f"+{i}dB" for i in range(1, 19)]
)


def _db_option_to_value(option: str) -> str | None:
    if option == "Off":
        return "0"
    if option == "0dB":
        return "80"
    if option.startswith("+"):
        return str(80 + int(option[1:-2]))
    if option.startswith("-"):
        return str(80 - int(option[1:-2]))
    return None


def _value_to_db_option(value: str | None, include_off: bool) -> str | None:
    if value is None:
        return None
    try:
        n = int(value)
    except (ValueError, TypeError):
        return None
    if n == 0 and include_off:
        return "Off"
    db = n - 80
    if db == 0:
        return "0dB"
    return f"+{db}dB" if db > 0 else f"{db}dB"


@dataclass(frozen=True, kw_only=True)
class DenonSelectDescription(SelectEntityDescription):
    """A setting with a fixed list of options."""

    data_key: str
    to_option: Callable[[str | None], str | None]
    to_value: Callable[[str], str | None]
    set_fn: Callable[[DenonAdvancedAudioApi, str], Awaitable[bool | None]]


def _choice(
    key: str,
    data_key: str,
    values: dict[str, str],
    set_fn: Callable[[DenonAdvancedAudioApi, str], Awaitable[bool | None]],
) -> DenonSelectDescription:
    """Describe a select from its option -> receiver value table."""
    options = {value: option for option, value in values.items()}
    return DenonSelectDescription(
        key=key,
        data_key=data_key,
        options=list(values),
        to_option=options.get,
        to_value=values.get,
        set_fn=set_fn,
    )


SELECTS = (
    _choice(
        "speaker_preset",
        "speaker_preset",
        {"Preset 1": "1", "Preset 2": "2"},
        lambda api, value: api.async_set_speaker_preset(value),
    ),
    _choice(
        "restorer",
        "restorer",
        {"Off": "1", "Low": "2", "Medium": "3", "High": "4"},
        lambda api, value: api.async_set_restorer(value),
    ),
    _choice(
        "dynamic_volume",
        "dynamic_volume",
        {"Off": "4", "Light": "3", "Medium": "2", "Heavy": "1"},
        lambda api, value: api.async_set_dynamic_volume(value),
    ),
    _choice(
        "reference_level_offset",
        "reference_level_offset",
        {"0 dB": "0", "5 dB": "5", "10 dB": "10", "15 dB": "15"},
        lambda api, value: api.async_set_reference_level_offset(value),
    ),
    _choice(
        "volume_scale",
        "volume_scale",
        {"0-98": "1", "-79.5dB - 18.0dB": "2"},
        lambda api, value: api.async_set_volume_scale(value),
    ),
    DenonSelectDescription(
        key="volume_limit",
        data_key="volume_limit",
        options=VOLUME_LIMIT_OPTIONS,
        to_option=lambda value: _value_to_db_option(value, include_off=True),
        to_value=_db_option_to_value,
        set_fn=lambda api, value: api.async_set_volume_limit(value),
    ),
    DenonSelectDescription(
        key="power_on_level",
        data_key="volume_power_on_level",
        options=POWER_ON_LEVEL_OPTIONS,
        to_option=lambda value: _value_to_db_option(value, include_off=False),
        to_value=_db_option_to_value,
        set_fn=lambda api, value: api.async_set_volume_power_on_level(value),
    ),
    _choice(
        "mute_level",
        "volume_mute_level",
        {"Full": "1", "-40dB": "2", "-20dB": "3"},
        lambda api, value: api.async_set_volume_mute_level(value),
    ),
    _choice(
        "network_control",
        "network_control",
        {"Off": "2", "Always On": "1"},
        lambda api, value: api.async_set_network_control(value),
    ),
    _choice(
        "multeq",
        "multeq",
        {"Reference": "1", "L/R Bypass": "2", "Flat": "3", "Off": "4"},
        lambda api, value: api.async_set_multeq(value),
    ),
    _choice(
        "eco_mode",
        "eco_mode",
        {"On": "1", "Auto": "2", "Off": "3"},
        lambda api, value: api.async_set_eco_mode(value),
    ),
    _choice(
        "power_on_default",
        "eco_power_on_default",
        {"Last": "1", "On": "3", "Auto": "2", "Off": "4"},
        lambda api, value: api.async_set_power_on_default(value),
    ),
    _choice(
        "on_screen_display",
        "eco_on_screen_display",
        {"Always On": "1", "Auto": "2", "Off": "3"},
        lambda api, value: api.async_set_on_screen_display(value),
    ),
    _choice(
        "auto_standby_main",
        "eco_auto_standby_main",
        {"60 min": "1", "30 min": "2", "15 min": "3", "Off": "4"},
        lambda api, value: api.async_set_auto_standby_main(value),
    ),
    _choice(
        "auto_standby_zone2",
        "eco_auto_standby_zone2",
        {"8 hours": "1", "4 hours": "2", "2 hours": "3", "Off": "4"},
        lambda api, value: api.async_set_auto_standby_zone2(value),
    ),
    _choice(
        "front_display",
        "front_display_dimmer",
        {"Bright": "1", "Dim": "2", "Dark": "3", "Off": "4"},
        lambda api, value: api.async_set_front_display(value),
    ),
)

# The receiver publishes its own list of modes for the current source and signal (telnet OPSMLALL),
# with the active one marked. That list is used whenever it is available: it is always right, and
# it covers modes that exist only for some signals (e.g. Dolby Digital). The tables below are the
# fallback for when the list is missing.
#
# Ground-truth verified by probing telnet MS<mode>/MS? directly against a Denon AVR-X3700H and
# cross-checking against the receiver's own web UI "Sound Mode" menu. Two things that aren't
# obvious from the (legacy) protocol docs:
#
# 1. Movie/Music/Game/Pure are *categories*, not modes. The receiver's UI opens a submenu of
#    concrete modes under each one; sending the bare category command (e.g. "MSMOVIE") just
#    jumps to whatever concrete mode was last selected within that category -- it does not set
#    a distinct "Movie" state, and the MS? readback afterwards reports that concrete mode, not
#    the category. Movie/Music/Game share a common pool of modes plus 1-3 exclusive to each;
#    Pure is a fully separate, disjoint pool of its own three modes.
# 2. The SET command string doesn't always match the GET/MS? readback string. "STANDARD" sets
#    what the UI calls "Dolby Audio - Dolby Surround" (readback "DOLBY AUDIO-DSUR"); "DTS
#    SURROUND" sets "DTS Neural:X" (readback "NEURAL:X"). Neither is gated by the current
#    source's format -- both are upmixers that work on any source, confirmed by probing with no
#    signal present at all.
#
# "DTS Virtual:X" (readback "VIRTUAL:X") has no MS<mode> command; it can only be picked from the
# receiver's list. So it is recognized here, but left out of SOUND_MODE_SET/GROUPS.

SOUND_MODE_SET = {
    "Stereo": "STEREO",
    "Direct": "DIRECT",
    "Pure Direct": "PURE DIRECT",
    "Auto": "AUTO",
    "Dolby Surround": "STANDARD",
    "DTS Neural:X": "DTS SURROUND",
    "Multi Ch Stereo": "MCH STEREO",
    "Virtual": "VIRTUAL",
    "Mono Movie": "MONO MOVIE",
    "Rock Arena": "ROCK ARENA",
    "Jazz Club": "JAZZ CLUB",
    "Matrix": "MATRIX",
    "Video Game": "VIDEO GAME",
}
SOUND_MODE_OPTIONS = list(SOUND_MODE_SET.keys())

SOUND_MODE_FROM_RAW = {
    "STEREO": "Stereo",
    "DIRECT": "Direct",
    "PURE DIRECT": "Pure Direct",
    "AUTO": "Auto",
    "DOLBY AUDIO-DSUR": "Dolby Surround",
    "DOLBY AUDIO-DD": "Dolby Digital",
    "NEURAL:X": "DTS Neural:X",
    "MCH STEREO": "Multi Ch Stereo",
    "VIRTUAL": "Virtual",
    "VIRTUAL:X": "DTS Virtual:X",
    "MONO MOVIE": "Mono Movie",
    "ROCK ARENA": "Rock Arena",
    "JAZZ CLUB": "Jazz Club",
    "MATRIX": "Matrix",
    "VIDEO GAME": "Video Game",
}

_SOUND_MODE_COMMON = ["Stereo", "Dolby Surround", "DTS Neural:X", "Multi Ch Stereo", "Virtual"]
SOUND_MODE_GROUPS = {
    "Movie": _SOUND_MODE_COMMON + ["Mono Movie"],
    "Music": _SOUND_MODE_COMMON + ["Rock Arena", "Jazz Club", "Matrix"],
    "Game": _SOUND_MODE_COMMON + ["Video Game"],
    "Pure": ["Direct", "Pure Direct", "Auto"],
}

# "Auto" (like Movie/Music/Game) resolves to whichever concrete mode best fits current content
# rather than reading back under its own name -- confirmed live: selecting Auto with PCM content
# playing read back as "Dolby Audio - Dolby Surround", one of the modes _SOUND_MODE_COMMON already
# lists as shared by Movie/Music/Game. So Pure is *not* fully disjoint from the other three after
# all -- only Direct and Pure Direct reliably identify Pure on their own.
_SOUND_MODE_RESOLVING = _SOUND_MODE_COMMON + ["Auto"]

# Only these modes unambiguously identify a single category. A mode in _SOUND_MODE_RESOLVING is
# reachable from more than one category (Auto's resolved mode is indistinguishable from the same
# mode reached via Movie/Music/Game) -- the receiver's MS? readback can't tell us which is active.
SOUND_MODE_EXCLUSIVE_TO_GROUP = {
    mode: group
    for group, modes in SOUND_MODE_GROUPS.items()
    for mode in modes
    if mode not in _SOUND_MODE_RESOLVING
}

# Movie/Music/Game have a working "jump to category, keep last submode" telnet command (bare
# MSMOVIE/MSMUSIC/MSGAME). Pure does not -- probing found MSPURE is simply a no-op rather than a
# real category-select, so there's no single command to put here for it. The Quick select handles
# "Pure" as a special case instead, using coordinator.last_pure_submode.
SOUND_MODE_QUICK_OPTIONS = ["Movie", "Music", "Game", "Pure"]
SOUND_MODE_QUICK_SET = {
    "Movie": "MOVIE",
    "Music": "MUSIC",
    "Game": "GAME",
}


GENRE_TO_FAMILY = {"MOV": "Movie", "MUS": "Music", "GAM": "Game", "PUR": "Pure"}


def _mode_label(name: str) -> str:
    """Option name for a mode from the receiver's list: "Dolby Audio - Dolby Surround" is long."""
    return name.removeprefix("Dolby Audio - ")


def _mode_list(coordinator: DenonAdvancedAudioCoordinator) -> list[SoundModeEntry]:
    return coordinator.data.get("sound_mode_list") or []


def _active_mode(coordinator: DenonAdvancedAudioCoordinator) -> SoundModeEntry | None:
    return next((mode for mode in _mode_list(coordinator) if mode.active), None)


def _resolved_sound_mode_family(coordinator: DenonAdvancedAudioCoordinator) -> str | None:
    """Best-effort "which quick category is active", with self-healing memory.

    The receiver only reports the resolved concrete mode. When that mode uniquely identifies a
    category, trust it and refresh coordinator.last_sound_mode_family -- this self-heals even if
    the mode changed via the receiver's own remote/app, not just this integration. When it's one
    of the modes in _SOUND_MODE_RESOLVING (reachable from more than one category -- either shared
    by Movie/Music/Game directly, or reached via Pure's Auto), fall back to whichever category
    was last known, from an earlier unambiguous reading or from picking a Quick option directly.

    Also self-heals coordinator.last_pure_submode whenever the mode is confidently "Direct" or
    "Pure Direct" (both reliably read back under their own name). "Auto" never does -- it's a
    resolving mode itself -- so it can only be remembered by picking it explicitly.
    """
    if active := _active_mode(coordinator):
        family = GENRE_TO_FAMILY[active.genre]
        coordinator.last_sound_mode_family = family
        if family == "Pure":
            coordinator.last_pure_submode = _mode_label(active.name)
        return family
    raw = (coordinator.data.get("sound_mode") or "").upper()
    current = SOUND_MODE_FROM_RAW.get(raw)
    group = SOUND_MODE_EXCLUSIVE_TO_GROUP.get(current) if current else None
    if group:
        coordinator.last_sound_mode_family = group
        if group == "Pure":
            coordinator.last_pure_submode = current
        return group
    if current in _SOUND_MODE_RESOLVING:
        return coordinator.last_sound_mode_family
    return None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DenonConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            *(DenonSelect(coordinator, description) for description in SELECTS),
            DenonSoundModeQuickSelect(coordinator, SelectEntityDescription(key="sound_mode_quick")),
            DenonSoundModeSelect(
                coordinator,
                SelectEntityDescription(
                    key="sound_mode_full", entity_registry_enabled_default=False
                ),
            ),
        ]
    )


class DenonSelect(DenonBaseEntity, SelectEntity):
    entity_description: DenonSelectDescription

    @property
    def current_option(self) -> str | None:
        description = self.entity_description
        return description.to_option(self.coordinator.data.get(description.data_key))

    async def async_select_option(self, option: str) -> None:
        description = self.entity_description
        value = description.to_value(option)
        if value is not None:
            await self._async_write(
                description.data_key, value, description.set_fn(self.coordinator.api, value)
            )


class DenonSoundModeQuickSelect(DenonBaseEntity, SelectEntity):
    _attr_options = SOUND_MODE_QUICK_OPTIONS

    @property
    def current_option(self) -> str | None:
        return _resolved_sound_mode_family(self.coordinator)

    async def async_select_option(self, option: str) -> None:
        if option == "Pure":
            # No working "jump to Pure, keep last submode" command exists (MSPURE is a no-op) --
            # send whichever submode was last remembered instead, defaulting to Pure Direct.
            submode = self.coordinator.last_pure_submode or "Pure Direct"
            v = SOUND_MODE_SET.get(submode)
        else:
            v = SOUND_MODE_QUICK_SET.get(option)
        if v:
            await self.coordinator.api.async_set_sound_mode(v)
            # Remember the picked category immediately -- if it resolves to a mode shared with
            # other categories (e.g. Music landing on Stereo), this is the only way to still
            # show "Music" instead of unknown afterwards.
            self.coordinator.last_sound_mode_family = option
            self.coordinator.async_forget_active_sound_mode()
            await self.coordinator.async_request_refresh()


class DenonSoundModeSelect(DenonBaseEntity, SelectEntity):
    @property
    def options(self) -> list[str]:
        raw = (self.coordinator.data.get("sound_mode") or "").upper()
        current = SOUND_MODE_FROM_RAW.get(raw)
        modes = _mode_list(self.coordinator)
        group = _resolved_sound_mode_family(self.coordinator) if current or modes else None
        if modes:
            options = [
                _mode_label(mode.name)
                for mode in modes
                if group is None or GENRE_TO_FAMILY[mode.genre] == group
            ]
            if group in (None, "Pure"):
                options.append("Auto")  # works (MSAUTO), but the receiver does not list it
            options = list(dict.fromkeys(options))
            current = self.current_option
        elif group:
            options = list(SOUND_MODE_GROUPS[group])
        else:
            # Unrecognized, or a resolving mode with no remembered category either. Pure's Auto
            # can land on the same shared pool as Movie/Music/Game, so nothing can safely be
            # ruled out -- offer the full known set.
            options = list(SOUND_MODE_OPTIONS)
        if current and current not in options:
            options.append(current)
        return options

    @property
    def current_option(self) -> str | None:
        if active := _active_mode(self.coordinator):
            return _mode_label(active.name)
        raw = self.coordinator.data.get("sound_mode")
        return SOUND_MODE_FROM_RAW.get((raw or "").upper())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        raw = (self.coordinator.data.get("sound_mode") or "").upper()
        return {
            "raw_sound_mode": raw or None,
            "mode_group": _resolved_sound_mode_family(self.coordinator),
        }

    async def async_select_option(self, option: str) -> None:
        family = _resolved_sound_mode_family(self.coordinator)
        active = _active_mode(self.coordinator)
        # The same mode is usually listed in several categories: stay in the current one.
        listed = sorted(
            (
                mode
                for mode in _mode_list(self.coordinator)
                if mode.genre != "PUR" and _mode_label(mode.name) == option
            ),
            key=lambda mode: GENRE_TO_FAMILY[mode.genre] != family,
        )
        if listed:
            mode = listed[0]
            await self.coordinator.api.async_select_sound_mode(
                mode.genre, mode.name, switch_genre=not active or active.genre != mode.genre
            )
            self.coordinator.last_sound_mode_family = GENRE_TO_FAMILY[mode.genre]
            self.coordinator.async_forget_active_sound_mode()
            await self.coordinator.async_request_refresh()
            return
        v = SOUND_MODE_SET.get(option)
        if v:
            await self.coordinator.api.async_set_sound_mode(v)
            self.coordinator.async_forget_active_sound_mode()
            if option in SOUND_MODE_GROUPS["Pure"]:
                # "Auto" never reads back under its own name (it's a resolving mode itself), so
                # picking it explicitly is the only way the Quick select's Pure button can ever
                # learn about it -- and the only way to know "Pure" is active right away too.
                self.coordinator.last_pure_submode = option
                self.coordinator.last_sound_mode_family = "Pure"
            else:
                group = SOUND_MODE_EXCLUSIVE_TO_GROUP.get(option)
                if group:
                    self.coordinator.last_sound_mode_family = group
            await self.coordinator.async_request_refresh()
