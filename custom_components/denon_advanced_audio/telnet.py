"""Telnet client for Denon AVR now-playing info (port 23)."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from typing import NamedTuple
from urllib.parse import urlparse

_LOGGER = logging.getLogger(__name__)

NO_SIGNAL = "No signal"

AUDIO_CATEGORY = {
    "01": "Analog",
    "02": "PCM",
    "03": "Dolby",
    "04": "DTS",
    "05": "MPEG",
    "06": "AAC",
    "07": "Multi-ch PCM",
    "08": "Auro-3D",
    "09": "HEOS/Streaming",
    "0A": "Multichannel PCM",
    "0B": "MP3",
    "0C": "WMA",
    "0D": "FLAC",
    "0E": "ALAC",
    "0F": "DSD",
    "15": "MP3",
    "18": "FLAC",
}

VIDEO_RES_NORMALIZED = {
    "---": NO_SIGNAL,
    "480p60": "480p60",
    "576p50": "576p50",
    "720p50": "720p50",
    "720p60": "720p60",
    "1080p24": "1080p24",
    "1080p50": "1080p50",
    "1080p60": "1080p60",
    "4K24": "2160p24",
    "4K25": "2160p25",
    "4K30": "2160p30",
    "4K50": "2160p50",
    "4K60": "2160p60",
    "8K30": "4320p30",
    "8K50": "4320p50",
    "8K60": "4320p60",
}

SD_MAP = {
    "AUTO": "Auto",
    "HDMI": "HDMI",
    "DIGITAL": "Digital (Coax/Opt)",
    "ANALOG": "Analog",
    "EXT.IN": "7.1 External",
    "NO": "No signal",
    "ARC": "ARC",
    "EARC": "eARC",
    "7.1IN": "7.1 Discrete",
}


class SoundModeEntry(NamedTuple):
    """One entry of the receiver's own sound mode list, which depends on the source and signal."""

    genre: str  # MOV, MUS, GAM or PUR; empty in the list of the current genre only
    name: str
    active: bool


MODE_LIST_TIMEOUT = 8.0  # about 0.1 s per entry, more while the receiver is reporting a change
MODE_LIST_INTERVAL = 300.0  # the category can change without the mode or the signal changing
GENRE_SWITCH_TIME = 0.6
MODE_CHANGE_PAUSE = 1.0  # the receiver drops connections made right after a mode change

GENRE_COMMAND = {"MOV": "MSMOVIE", "MUS": "MSMUSIC", "GAM": "MSGAME"}
_FULL_LIST_ENTRY = re.compile(r"OPSMLALL (MOV|MUS|GAM|PUR)(\d\d)([01])(.+)")
_GENRE_LIST_ENTRY = re.compile(r"OPSML ()(\d\d)([01])(.+)")


def parse_sound_modes(text: str, *, full: bool) -> list[SoundModeEntry] | None:
    """Return the last complete mode list in a telnet reply, or None.

    full: the `OPSMLALL` list of all genres, otherwise the `OPSML` list of the current one. The
    receiver also pushes both lists by itself, so a reply can hold a fragment of one. Entries are
    numbered from 01 without gaps, which tells a complete list from a fragment.
    """
    pattern = _FULL_LIST_ENTRY if full else _GENRE_LIST_ENTRY
    end = "OPSMLALL END" if full else "OPSML END"
    result = None
    entries: dict[int, SoundModeEntry] = {}
    for line in text.split("\r"):
        line = line.strip()
        if line == end:
            if entries and sorted(entries) == list(range(1, len(entries) + 1)):
                result = [entries[number] for number in sorted(entries)]
            entries = {}
        elif match := pattern.fullmatch(line):
            genre, number, active, name = match.groups()
            entries[int(number)] = SoundModeEntry(genre, name.strip(), active == "1")
    return result


def extract_host(base_url: str) -> str:
    parsed = urlparse(base_url if "://" in base_url else f"http://{base_url}")
    return parsed.hostname or base_url


def _normalize_rate(raw: str) -> str:
    raw = raw.strip().upper()
    if raw in ("", "NON", "NONE", "---"):
        return NO_SIGNAL
    if raw.endswith("K"):
        return f"{raw[:-1]} kHz"
    if raw.isdigit():
        # e.g. "441" -> 44.1 kHz, "882" -> 88.2 kHz, "1764" -> 176.4 kHz
        return f"{raw[:-1]}.{raw[-1]} kHz"
    return raw


def _normalize_sd(raw: str) -> str | None:
    raw = raw.strip().upper()
    if not raw:
        return None
    return SD_MAP.get(raw, raw.title())


class DenonTelnetClient:
    def __init__(self, host: str, port: int = 23, timeout: float = 2.5) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        # The receiver accepts a single telnet connection: never overlap a poll and a command.
        self._lock = asyncio.Lock()
        self._modes: list[SoundModeEntry] | None = None
        self._modes_signal: tuple | None = None
        self._modes_due = 0.0
        self._modes_changing = False
        self._ready_at = 0.0

    async def async_query_now_playing(self) -> dict:
        async with self._lock:
            return await self._query_now_playing()

    async def async_send_command(self, command: str) -> None:
        async with self._lock:
            await self._send_command(command)
            if command.startswith("MS"):
                self._mode_changed()

    async def async_select_sound_mode(self, genre: str, name: str, *, switch_genre: bool) -> bool:
        """Pick a mode by its place in the receiver's list; False if it is not offered now."""
        async with self._lock:
            reader, writer = await self._connect()
            try:
                if switch_genre:
                    await self._send(writer, GENRE_COMMAND[genre])
                    await self._read(reader, GENRE_SWITCH_TIME)
                # Read the list right before picking: it changes with the source and the signal.
                await self._send(writer, "OPSML ?")
                reply = await self._read(
                    reader, MODE_LIST_TIMEOUT, until=lambda t: parse_sound_modes(t, full=False)
                )
                modes = parse_sound_modes(reply, full=False)
                if modes is None:
                    raise TimeoutError("the receiver did not send its list of sound modes")
                names = [mode.name for mode in modes]
                if name not in names:
                    return False
                await self._send(writer, f"OPSML {names.index(name) + 1:02d}")
                return True
            finally:
                self._mode_changed()
                await self._close(writer)

    def _mode_changed(self) -> None:
        self._modes_changing = True
        self._ready_at = asyncio.get_running_loop().time() + MODE_CHANGE_PAUSE

    async def _connect(self):
        pause = self._ready_at - asyncio.get_running_loop().time()
        if pause > 0:
            await asyncio.sleep(pause)
        return await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port), timeout=self.timeout
        )

    async def _read_mode_list(self, reader, writer, signal: tuple) -> list[SoundModeEntry] | None:
        """Return the full mode list, asking for it only when it can have changed.

        The receiver needs 2-3 s to send it, and the telnet slot is taken for that long. Right
        after a change it is slower still, so that poll only reports the new mode and the list
        is left for the next one.
        """
        if self._modes_changing or self._modes_signal not in (None, signal):
            self._modes_changing = False
            self._modes = None
            self._modes_signal = signal
            self._modes_due = 0.0
            return None
        now = asyncio.get_running_loop().time()
        if now >= self._modes_due:
            await self._send(writer, "OPSMLALL ?")
            reply = await self._read(
                reader, MODE_LIST_TIMEOUT, until=lambda t: parse_sound_modes(t, full=True)
            )
            self._modes = parse_sound_modes(reply, full=True)
            self._modes_signal = signal
            self._modes_due = now + MODE_LIST_INTERVAL if self._modes else 0.0
        return self._modes

    @staticmethod
    async def _send(writer, command: str) -> None:
        writer.write(f"{command}\r".encode("ascii"))
        await writer.drain()

    @staticmethod
    async def _read(
        reader, timeout: float, until: Callable[[str], object] = lambda text: False
    ) -> str:
        """Collect what the receiver sends until `until` is satisfied or the time is up."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        text = ""
        while not until(text) and (left := deadline - loop.time()) > 0:
            try:
                chunk = await asyncio.wait_for(reader.read(1024), timeout=left)
            except TimeoutError:
                break
            if not chunk:
                break
            text += chunk.decode("ascii", errors="ignore")
        return text

    @staticmethod
    async def _close(writer) -> None:
        try:
            writer.close()
            await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
        except (TimeoutError, OSError) as err:
            _LOGGER.debug("Closing the telnet connection failed: %s", err)

    async def _query_now_playing(self) -> dict:
        result = {
            "audio_format_raw": None,
            "audio_signal_code": None,
            "audio_category": None,
            "audio_sample_rate": None,
            "video_input_res": None,
            "video_output_res": None,
            "sound_mode": None,
            "input_signal_type": None,
            "sound_mode_list": None,
        }

        try:
            reader, writer = await self._connect()
        except (TimeoutError, OSError) as err:
            _LOGGER.debug("Telnet connect to %s:%s failed: %s", self.host, self.port, err)
            return result

        buf = bytearray()
        try:
            cmds = "MS?\rSSINFAISSIG ?\rSSINFAISFSV ?\rSSINFSIGRES ?\rSYSDA ?\rSD?\r"
            writer.write(cmds.encode("ascii"))
            await writer.drain()

            loop = asyncio.get_event_loop()
            hard_deadline = loop.time() + self.timeout
            while loop.time() < hard_deadline:
                try:
                    chunk = await asyncio.wait_for(reader.read(1024), timeout=0.4)
                    if not chunk:
                        break
                    buf.extend(chunk)
                except TimeoutError:
                    if buf:
                        break
                    continue
            self._parse_now_playing(buf.decode("ascii", errors="ignore"), result)
            if result["sound_mode"]:
                signal = tuple(
                    result[key] for key in ("sound_mode", "audio_format_raw", "input_signal_type")
                )
                result["sound_mode_list"] = await self._read_mode_list(reader, writer, signal)
        except Exception as err:
            _LOGGER.debug("Telnet read error: %s", err)
        finally:
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
            except Exception:
                pass

        return result

    @staticmethod
    def _parse_now_playing(text: str, result: dict) -> None:
        for line in text.split("\r"):
            line = line.strip()
            if not line:
                continue
            if line.startswith("SSINFAISSIG "):
                code = line[len("SSINFAISSIG ") :].strip()
                result["audio_signal_code"] = code
                result["audio_category"] = AUDIO_CATEGORY.get(code, f"Unknown ({code})")
            elif line.startswith("SSINFAISFSV "):
                result["audio_sample_rate"] = _normalize_rate(line[len("SSINFAISFSV ") :])
            elif line.startswith("SSINFSIGRES "):
                payload = line[len("SSINFSIGRES ") :].strip()
                if payload and payload[0] in ("I", "O"):
                    side = payload[0]
                    res = payload[1:].strip()
                    if res == "---" or not res:
                        norm = NO_SIGNAL
                    else:
                        norm = VIDEO_RES_NORMALIZED.get(res, res)
                    if side == "I":
                        result["video_input_res"] = norm
                    else:
                        result["video_output_res"] = norm
            elif line.startswith("SYSDA "):
                result["audio_format_raw"] = line[len("SYSDA ") :].strip()
            elif (
                line.startswith("MS")
                and len(line) > 2
                and not line.startswith(("MSQUICK", "MSSMART"))
            ):
                result["sound_mode"] = line[2:].strip()
            elif line.startswith("SD") and len(line) > 2:
                payload = line[2:].strip()
                if payload and not payload.startswith(("INF", "?")):
                    result["input_signal_type"] = _normalize_sd(payload)

    async def _send_command(self, command: str) -> None:
        reader, writer = await self._connect()
        try:
            writer.write(f"{command}\r".encode("ascii"))
            await writer.drain()
        finally:
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
            except Exception:
                pass
