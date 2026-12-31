"""Sound modes from the receiver's own list (replies recorded on an AVR-X3700H, stereo source)."""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.denon_advanced_audio.telnet import DenonTelnetClient, parse_sound_modes

from .conftest import NOW_PLAYING

SHARED = ["Stereo", "Dolby Audio - Dolby Surround", "DTS Neural:X", "DTS Virtual:X"]
GENRES = {
    "MOV": [*SHARED, "Multi Ch Stereo", "Mono Movie", "Virtual"],
    "MUS": [*SHARED, "Multi Ch Stereo", "Rock Arena", "Jazz Club", "Matrix", "Virtual"],
    "GAM": [*SHARED, "Multi Ch Stereo", "Video Game", "Virtual"],
    "PUR": ["Direct", "Pure Direct"],
}


def _full(active=("MUS", "Stereo")) -> str:
    entries = [(g, n) for g, names in GENRES.items() for n in names]
    lines = [
        f"OPSMLALL {g}{i:02d}{int((g, n) == active)}{n}      "
        for i, (g, n) in enumerate(entries, 1)
    ]
    return "\r".join([*lines, "OPSMLALL END", ""])


def test_full_list_is_parsed():
    modes = parse_sound_modes("MSSTEREO\r" + _full(), full=True)
    assert len(modes) == 25
    assert [(m.genre, m.name) for m in modes if m.active] == [("MUS", "Stereo")]


def test_fragments_are_ignored():
    text = _full()
    lines = text.split("\r")
    assert parse_sound_modes("\r".join(lines[:-2]), full=True) is None  # no END yet
    assert parse_sound_modes("\r".join(lines[5:]), full=True) is None  # start is missing
    assert len(parse_sound_modes("\r".join(lines[20:]) + text, full=True)) == 25
    assert parse_sound_modes("", full=True) is None


class FakeTelnet:
    """Reader and writer in one: answers the mode commands like the receiver."""

    def __init__(self, genre="MUS", mode="STEREO", silent=False):
        self.genre = genre
        self.mode = mode
        self.silent = silent
        self.commands = []
        self.closed = False
        self._out = b""

    def write(self, data):
        for command in data.decode().split("\r"):
            if command:
                self.commands.append(command)
                self._answer(command)

    def _answer(self, command):
        if command in ("MSMOVIE", "MSMUSIC", "MSGAME"):
            self.genre = {"MSMOVIE": "MOV", "MSMUSIC": "MUS", "MSGAME": "GAM"}[command]
        elif command == "MS?":
            self._out += f"MS{self.mode}\r".encode()
        elif command == "OPSMLALL ?" and not self.silent:
            self._out += _full().encode()
        elif command == "OPSML ?" and not self.silent:
            lines = [f"OPSML {i:02d}0{n}" for i, n in enumerate(GENRES[self.genre], 1)]
            self._out += "\r".join(["SYSMI Stereo", *lines, "OPSML END", ""]).encode()

    async def read(self, _):
        if not self._out:
            await asyncio.sleep(10)
        # Small pieces: the real receiver sends about one line at a time.
        out, self._out = self._out[:40], self._out[40:]
        return out

    async def drain(self): ...

    def close(self):
        self.closed = True

    async def wait_closed(self): ...


@pytest.fixture(autouse=True)
def _short_times():
    module = "custom_components.denon_advanced_audio.telnet"
    with (
        patch(f"{module}.MODE_LIST_TIMEOUT", 0.3),
        patch(f"{module}.GENRE_SWITCH_TIME", 0.01),
        patch(f"{module}.MODE_CHANGE_PAUSE", 0.05),
    ):
        yield


async def test_poll_reads_the_list_only_when_it_can_have_changed():
    client = DenonTelnetClient("192.0.2.10")
    fake = FakeTelnet()

    async def poll():
        fake.commands.clear()
        with patch("asyncio.open_connection", AsyncMock(return_value=(fake, fake))):
            result = await client.async_query_now_playing()
        assert result["sound_mode"] == fake.mode
        return "OPSMLALL ?" in fake.commands, len(result["sound_mode_list"] or [])

    assert await poll() == (True, 25)
    assert await poll() == (False, 25)
    fake.mode = "DIRECT"  # the poll that sees a change reports it at once, without the list
    assert await poll() == (False, 0)
    assert await poll() == (True, 25)
    assert await poll() == (False, 25)
    with patch("asyncio.open_connection", AsyncMock(return_value=(fake, fake))):
        await client.async_send_command("MSMOVIE")
    before = asyncio.get_running_loop().time()
    assert await poll() == (False, 0)
    assert asyncio.get_running_loop().time() - before >= 0.04  # pause after a mode change
    assert await poll() == (True, 25)


async def test_select_without_a_list_is_a_timeout():
    fake = FakeTelnet(silent=True)
    with pytest.raises(TimeoutError, match="list of sound modes"):
        await _select(fake, "MUS", "Matrix", switch_genre=False)
    assert fake.closed


async def _select(fake, *args, **kwargs):
    with patch("asyncio.open_connection", AsyncMock(return_value=(fake, fake))):
        return await DenonTelnetClient("192.0.2.10", timeout=0.2).async_select_sound_mode(
            *args, **kwargs
        )


async def test_select_uses_the_position_in_the_current_list():
    fake = FakeTelnet("MUS")
    assert await _select(fake, "MUS", "Jazz Club", switch_genre=False)
    assert fake.commands == ["OPSML ?", "OPSML 07"]
    assert fake.closed

    fake = FakeTelnet("MUS")
    assert await _select(fake, "MOV", "Mono Movie", switch_genre=True)
    assert fake.commands == ["MSMOVIE", "OPSML ?", "OPSML 06"]


async def test_select_of_a_mode_that_is_not_offered():
    fake = FakeTelnet("MUS")
    assert not await _select(fake, "MUS", "Dolby Audio - Dolby Digital", switch_genre=False)
    assert fake.commands == ["OPSML ?"]
    assert fake.closed


@pytest.fixture
async def show(hass, coordinator, now_playing, config_entry):
    """Enable the full select and return a function that polls a given receiver state."""
    registry = er.async_get(hass)

    def eid(key):
        return registry.async_get_entity_id(
            "select", "denon_advanced_audio", f"{config_entry.entry_id}_{key}"
        )

    registry.async_update_entity(eid("sound_mode_full"), disabled_by=None)
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    coord = config_entry.runtime_data

    async def poll(raw, reply):
        now_playing.side_effect = lambda: {
            **NOW_PLAYING,
            "sound_mode": raw,
            "sound_mode_list": parse_sound_modes(reply, full=True),
        }
        await coord.async_refresh()
        return hass.states.get(eid("sound_mode_full")), hass.states.get(eid("sound_mode_quick"))

    poll.coordinator = coord
    poll.eid = eid
    return poll


async def test_active_category_and_options_come_from_the_receiver(show):
    full, quick = await show("STEREO", _full(("GAM", "Stereo")))
    assert (full.state, quick.state) == ("Stereo", "Game")
    assert full.attributes["options"] == [
        "Stereo",
        "Dolby Surround",
        "DTS Neural:X",
        "DTS Virtual:X",
        "Multi Ch Stereo",
        "Video Game",
        "Virtual",
    ]
    full, quick = await show("DIRECT", _full(("PUR", "Direct")))
    assert (full.state, quick.state) == ("Direct", "Pure")
    assert full.attributes["options"] == ["Direct", "Pure Direct", "Auto"]


async def test_modes_of_another_signal(show):
    reply = (
        "OPSMLALL MOV010Stereo\rOPSMLALL MOV021Dolby Audio - Dolby Digital\r"
        "OPSMLALL PUR030Direct\rOPSMLALL END\r"
    )
    full, quick = await show("DOLBY AUDIO-DD", reply)
    assert (full.state, quick.state) == ("Dolby Digital", "Movie")
    assert full.attributes["options"] == ["Stereo", "Dolby Digital"]


DOLBY = (
    "OPSMLALL MOV010Stereo\rOPSMLALL MOV021Dolby Audio - Dolby Digital\r"
    "OPSMLALL MOV030Mono Movie\rOPSMLALL PUR040Direct\rOPSMLALL END\r"
)


async def test_new_mode_without_a_list_keeps_the_options(show):
    await show("DOLBY AUDIO-DD", DOLBY)
    full, quick = await show("STEREO", "")
    assert (full.state, quick.state) == ("Stereo", "Movie")
    assert full.attributes["options"] == ["Stereo", "Dolby Digital", "Mono Movie"]
    full, quick = await show("DIRECT", "")  # not the mode that was active in the old list
    assert (full.state, quick.state) == ("Direct", "Pure")
    full, _ = await show("STEREO", _full(("GAM", "Stereo")))  # a new list replaces the old one
    assert "Video Game" in full.attributes["options"]


async def test_picked_mode_keeps_the_options_until_the_next_list(hass, show):
    await show("DOLBY AUDIO-DD", DOLBY)
    telnet = show.coordinator.api._telnet
    answer = {**NOW_PLAYING, "sound_mode": "STEREO", "sound_mode_list": None}
    with (
        patch.object(telnet, "async_select_sound_mode", AsyncMock(return_value=True)),
        patch.object(telnet, "async_query_now_playing", AsyncMock(return_value=answer)),
    ):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": show.eid("sound_mode_full"), "option": "Stereo"},
            blocking=True,
        )
        await hass.async_block_till_done()
    full = hass.states.get(show.eid("sound_mode_full"))
    assert full.state == "Stereo"
    assert full.attributes["options"] == ["Stereo", "Dolby Digital", "Mono Movie"]


@pytest.mark.parametrize("key", ["audio_format_raw", "input_signal_type"])
async def test_new_signal_drops_the_old_list(show, now_playing, key):
    await show("DOLBY AUDIO-DD", DOLBY)
    now_playing.side_effect = lambda: {
        **NOW_PLAYING,
        "sound_mode": "STEREO",
        "sound_mode_list": None,
        key: "something else",
    }
    await show.coordinator.async_refresh()
    assert show.coordinator.data["sound_mode_list"] is None


async def test_pick_stays_in_the_active_category(hass, show):
    await show("STEREO", _full(("GAM", "Stereo")))
    api = show.coordinator.api
    with patch.object(api._telnet, "async_select_sound_mode", AsyncMock(return_value=True)) as pick:
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": show.eid("sound_mode_full"), "option": "Dolby Surround"},
            blocking=True,
        )
        pick.assert_awaited_once_with("GAM", "Dolby Audio - Dolby Surround", switch_genre=False)


async def test_mode_gone_since_the_last_poll_is_an_error(hass, show):
    await show("STEREO", _full())
    api = show.coordinator.api
    with (
        patch.object(api._telnet, "async_select_sound_mode", AsyncMock(return_value=False)),
        pytest.raises(HomeAssistantError, match="does not offer"),
    ):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": show.eid("sound_mode_full"), "option": "Matrix"},
            blocking=True,
        )


async def test_pure_modes_and_auto_use_their_own_commands(hass, show):
    await show("DIRECT", _full(("PUR", "Direct")))
    api = show.coordinator.api
    with patch.object(api._telnet, "async_send_command", AsyncMock()) as send:
        for option in ("Pure Direct", "Auto"):
            await hass.services.async_call(
                "select",
                "select_option",
                {"entity_id": show.eid("sound_mode_full"), "option": option},
                blocking=True,
            )
    assert [call.args[0] for call in send.await_args_list] == ["MSPURE DIRECT", "MSAUTO"]


# Fallback without the receiver's list: only the reported mode and what was picked before.


async def _pick(hass, show, key, option):
    with patch.object(show.coordinator.api._telnet, "async_send_command", AsyncMock()) as send:
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": show.eid(key), "option": option},
            blocking=True,
        )
    return [call.args[0] for call in send.await_args_list]


async def test_shared_mode_keeps_the_last_known_category(show):
    assert (await show("MONO MOVIE", ""))[1].state == "Movie"
    full, quick = await show("STEREO", "")
    assert (full.state, quick.state) == ("Stereo", "Movie")
    assert "Mono Movie" in full.attributes["options"]
    assert (await show("JAZZ CLUB", ""))[1].state == "Music"
    assert (await show("STEREO", ""))[1].state == "Music"


async def test_unknown_mode_offers_everything(show):
    full, quick = await show("SOMETHING NEW", "")
    assert (full.state, quick.state) == ("unknown", "unknown")
    assert len(full.attributes["options"]) == 13


async def test_quick_category_commands(hass, show):
    await show("STEREO", "")
    assert await _pick(hass, show, "sound_mode_quick", "Movie") == ["MSMOVIE"]
    assert hass.states.get(show.eid("sound_mode_quick")).state == "Movie"
    assert await _pick(hass, show, "sound_mode_quick", "Game") == ["MSGAME"]


async def test_quick_pure_sends_the_last_pure_mode(hass, show):
    await show("STEREO", "")
    assert await _pick(hass, show, "sound_mode_quick", "Pure") == ["MSPURE DIRECT"]
    await show("DIRECT", _full(("PUR", "Direct")))
    await show("STEREO", _full())
    assert await _pick(hass, show, "sound_mode_quick", "Pure") == ["MSDIRECT"]


async def test_full_select_without_a_list_uses_mode_commands(hass, show):
    await show("MONO MOVIE", "")
    assert await _pick(hass, show, "sound_mode_full", "Dolby Surround") == ["MSSTANDARD"]
