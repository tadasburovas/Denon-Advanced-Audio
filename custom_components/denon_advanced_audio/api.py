from __future__ import annotations

import asyncio
import html
import logging
import re
from collections.abc import Awaitable, Callable
from urllib.parse import quote

import aiohttp
from homeassistant.exceptions import HomeAssistantError

from .telnet import DenonTelnetClient, extract_host

_LOGGER = logging.getLogger(__name__)


class DenonAdvancedAudioApi:
    def __init__(
        self, base_url: str, verify_ssl: bool, session: aiohttp.ClientSession | None = None
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.verify_ssl = verify_ssl
        self.session = session

        self._telnet = DenonTelnetClient(extract_host(base_url))
        # Set by every successful HTTP answer; async_get_all() clears it to detect a lost receiver.
        self.http_answered = False

    def _ssl_context(self) -> bool:
        return True if self.verify_ssl else False

    async def _http_get_text(self, url: str) -> str:
        timeout = aiohttp.ClientTimeout(total=10)
        if self.session is not None:
            async with self.session.get(url, ssl=self._ssl_context(), timeout=timeout) as r:
                r.raise_for_status()
                text = await r.text()
        else:
            async with aiohttp.ClientSession(timeout=timeout) as s:
                async with s.get(url, ssl=self._ssl_context()) as r:
                    r.raise_for_status()
                    text = await r.text()
        self.http_answered = True
        return text

    async def _ajax_get(self, path: str, xml_type: int) -> str:
        url = f"{self.base_url}/ajax/{path}/get_config?type={xml_type}"
        return await self._http_get_text(url)

    async def _require_zone_powered(self, action: str) -> None:
        zp = await self.async_get_zone_power()
        if all(v is None for v in zp.values()):
            raise HomeAssistantError(
                f"Cannot {action}: could not read the power state from the receiver. "
                "Check that it is reachable and try again."
            )
        any_on = any(v == "1" for v in zp.values() if v is not None)
        if not any_on:
            raise HomeAssistantError(
                f"Cannot {action} because the receiver has no zone powered on. "
                "Turn on the receiver (or a zone) and try again."
            )

    async def _ajax_set(
        self, path: str, xml_type: int, xml_payload: str, *, check_power: bool = True
    ) -> None:
        if check_power:
            await self._require_zone_powered("change this setting")

        data = quote(xml_payload, safe="")
        url = f"{self.base_url}/ajax/{path}/set_config?type={xml_type}&data={data}"
        try:
            await self._http_get_text(url)
        except aiohttp.ClientResponseError as err:
            # Raised as HomeAssistantError so `continue_on_error` in automations works
            # (HA only lets HomeAssistantError through, a raw aiohttp error stops the script).
            raise HomeAssistantError(
                f"The receiver rejected the setting {xml_payload} (HTTP {err.status})"
            ) from err
        except (TimeoutError, aiohttp.ClientError) as err:
            raise HomeAssistantError(f"Could not reach the receiver: {err}") from err
        await asyncio.sleep(0.3)

    async def _set_if_changed(
        self,
        path: str,
        xml_type: int,
        payload: str,
        value: str,
        read: Callable[[], Awaitable[str | None]],
    ) -> bool:
        """Write a setting unless the receiver already has that value (it answers HTTP 500 then).

        Returns True if a write was sent.
        """

        async def read_current() -> str | None:
            try:
                return await read()
            except (TimeoutError, aiohttp.ClientError) as err:
                _LOGGER.debug("Could not read the current value for %s: %s", payload, err)
                return None

        await self._require_zone_powered("change this setting")
        if await read_current() == value:
            _LOGGER.debug("%s is already set, nothing to send", payload)
            return False
        try:
            await self._ajax_set(path, xml_type, payload, check_power=False)
        except HomeAssistantError:
            # The receiver sometimes applies the value and still answers 500: check before failing.
            if await read_current() != value:
                raise
            _LOGGER.debug("%s was applied despite an error answer", payload)
        return True

    # Audyssey settings (get/set_config?type=9). The receiver answers HTTP 500 when a value is
    # set to what it already is, and while a setting is greyed out (gray != "0": e.g. Dynamic
    # Volume / Dynamic EQ in DIRECT or PURE DIRECT, or for a moment while the sound mode is
    # changing). So: read the live value first, skip if it already matches, wait a few seconds
    # if the setting is greyed out (a mode change usually finishes in 1-3 s), and leave it
    # alone if it stays greyed out (DIRECT: the receiver bypasses Audyssey, nothing to set).
    AUDYSSEY_WAIT_S = 6.0
    AUDYSSEY_POLL_S = 0.5

    def _extract_gray(self, text: str, tag: str):
        m = re.search(rf'<{tag}[^>]*\bgray="(\d+)"[^>]*>', text)
        return m.group(1) if m else None

    async def _audyssey_set(self, tag: str, value: str) -> bool:
        """Return False if the setting stayed greyed out and was left alone."""
        await self._require_zone_powered("change this setting")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.AUDYSSEY_WAIT_S
        while True:
            text = await self._ajax_get_safe("audio", 9)
            current = self._extract(text, tag)
            gray = self._extract_gray(text, tag)
            if current == value:
                _LOGGER.debug("Audyssey %s already %s, nothing to send", tag, value)
                return True
            if gray in (None, "0"):
                break
            if loop.time() >= deadline:
                _LOGGER.info(
                    "Audyssey %s is not adjustable in the current sound mode (gray=%s, e.g. DIRECT); "
                    "left at %s instead of %s",
                    tag,
                    gray,
                    current,
                    value,
                )
                return False
            await asyncio.sleep(self.AUDYSSEY_POLL_S)
        try:
            await self._ajax_set("audio", 9, f"<{tag}>{value}</{tag}>", check_power=False)
        except HomeAssistantError:
            # The receiver sometimes applies the value and still answers 500: check before failing.
            if self._extract(await self._ajax_get_safe("audio", 9), tag) == value:
                _LOGGER.debug("Audyssey %s set to %s despite an error answer", tag, value)
                return True
            raise
        return True

    async def _ajax_get_safe(self, path: str, xml_type: int) -> str:
        try:
            return await self._ajax_get(path, xml_type)
        except (TimeoutError, aiohttp.ClientError) as err:
            raise HomeAssistantError(f"Could not read the receiver settings: {err}") from err

    def _extract(self, text: str, tag: str):
        m = re.search(rf"<{tag}[^>]*>([^<]*)</{tag}>", text)
        return m.group(1) if m else None

    def _extract_display(self, text: str, tag: str):
        m = re.search(rf'<{tag}[^>]*display="(\d)"[^>]*>', text)
        return m.group(1) if m else None

    async def async_get_speaker_preset(self):
        text = await self._ajax_get("speakers", 11)
        return self._extract(text, "SpeakerPreset")

    async def async_set_speaker_preset(self, preset: str):
        if await self._set_if_changed(
            "speakers",
            11,
            f"<SpeakerPreset>{preset}</SpeakerPreset>",
            preset,
            self.async_get_speaker_preset,
        ):
            # Changing speaker preset takes time on the receiver side
            await asyncio.sleep(3.0)

    async def async_get_restorer(self):
        text = await self._ajax_get("audio", 5)
        return self._extract(text, "Restorer")

    async def async_set_restorer(self, value: str):
        await self._set_if_changed(
            "audio", 5, f"<Restorer>{value}</Restorer>", value, self.async_get_restorer
        )

    async def async_get_volume_config(self) -> dict:
        text = await self._ajax_get("audio", 7)
        return {
            "scale": self._extract(text, "Scale"),
            "limit": self._extract(text, "Limit"),
            "power_on_level": self._extract(text, "PowerOnLevel"),
            "mute_level": self._extract(text, "MuteLevel"),
        }

    async def async_set_volume_scale(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_volume_config())["scale"]

        await self._set_if_changed("audio", 7, f"<Scale>{value}</Scale>", value, read)

    async def async_set_volume_limit(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_volume_config())["limit"]

        await self._set_if_changed("audio", 7, f"<Limit>{value}</Limit>", value, read)

    async def async_set_volume_power_on_level(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_volume_config())["power_on_level"]

        await self._set_if_changed("audio", 7, f"<PowerOnLevel>{value}</PowerOnLevel>", value, read)

    async def async_set_volume_mute_level(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_volume_config())["mute_level"]

        await self._set_if_changed("audio", 7, f"<MuteLevel>{value}</MuteLevel>", value, read)

    async def async_get_network_control(self):
        text = await self._ajax_get("network", 5)
        return self._extract(text, "Control")

    async def async_set_network_control(self, value: str):
        await self._set_if_changed(
            "network", 5, f"<Control>{value}</Control>", value, self.async_get_network_control
        )

    async def async_get_airplay(self):
        text = await self._ajax_get("network", 9)
        m = re.search(r"<AirPlay[^>]*>.*?<Value[^>]*>([^<]+)</Value>.*?</AirPlay>", text, re.DOTALL)
        if m:
            return m.group(1)
        return self._extract(text, "AirPlay")

    async def async_set_airplay(self, value: str):
        await self._set_if_changed(
            "network", 9, f"<AirPlay>{value}</AirPlay>", value, self.async_get_airplay
        )

    async def async_get_subwoofer_config(self) -> dict:
        text = await self._ajax_get("audio", 3)
        return {
            "sub1": self._extract(text, "SubwooferLevel1"),
            "sub2": self._extract(text, "SubwooferLevel2"),
        }

    async def async_set_subwoofer_level_1(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_subwoofer_config())["sub1"]

        await self._set_if_changed(
            "audio", 3, f"<SubwooferLevel1>{value}</SubwooferLevel1>", value, read
        )

    async def async_set_subwoofer_level_2(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_subwoofer_config())["sub2"]

        await self._set_if_changed(
            "audio", 3, f"<SubwooferLevel2>{value}</SubwooferLevel2>", value, read
        )

    async def async_get_audyssey_config(self) -> dict:
        text = await self._ajax_get("audio", 9)
        containment_display = self._extract_display(text, "Containmentamount")
        return {
            "multeq": self._extract(text, "MultEQ"),
            "lrbypass": self._extract(text, "LRBypass"),
            "dynamic_eq": self._extract(text, "DynamicEQ"),
            "reference_level_offset": self._extract(text, "ReferenceLevelOffset"),
            "dynamic_volume": self._extract(text, "DynamicVolume"),
            "lfc": self._extract(text, "AudysseyLFC"),
            "containment_amount": self._extract(text, "Containmentamount"),
            "containment_amount_enabled": (
                containment_display is not None and containment_display != "2"
            ),
        }

    async def async_set_multeq(self, value: str) -> bool:
        return await self._audyssey_set("MultEQ", value)

    async def async_set_dynamic_eq(self, on: bool) -> bool:
        return await self._audyssey_set("DynamicEQ", "1" if on else "2")

    async def async_set_dynamic_volume(self, value: str) -> bool:
        return await self._audyssey_set("DynamicVolume", value)

    async def async_set_reference_level_offset(self, value: str) -> bool:
        return await self._audyssey_set("ReferenceLevelOffset", value)

    async def async_set_lfc(self, on: bool) -> bool:
        return await self._audyssey_set("AudysseyLFC", "1" if on else "2")

    async def async_set_containment_amount(self, value: str) -> bool:
        return await self._audyssey_set("Containmentamount", value)

    async def async_get_audio_delay_config(self) -> dict:
        text = await self._ajax_get("audio", 6)
        return {
            "auto_lip_sync": self._extract(text, "AutoLipSync"),
            "adjust": self._extract(text, "Adjust"),
        }

    async def async_set_auto_lip_sync(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_audio_delay_config())["auto_lip_sync"]

        await self._set_if_changed("audio", 6, f"<AutoLipSync>{value}</AutoLipSync>", value, read)

    async def async_set_audio_delay_adjust(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_audio_delay_config())["adjust"]

        await self._set_if_changed("audio", 6, f"<Adjust>{value}</Adjust>", value, read)

    async def async_get_zone_power(self) -> dict:
        result = {"main": None, "zone2": None, "zone3": None, "zone4": None}
        try:
            url = f"{self.base_url}/ajax/globals/get_config?type=4"
            text = await self._http_get_text(url)
            m = re.search(r"<MainZone[^>]*>\s*<Power[^>]*>([^<]+)</Power>", text)
            if m:
                result["main"] = m.group(1)
            m = re.search(r"<Zone2[^>]*>\s*<Power[^>]*>([^<]+)</Power>", text)
            if m:
                result["zone2"] = m.group(1)
            m = re.search(r"<Zone3[^>]*>\s*<Power[^>]*>([^<]+)</Power>", text)
            if m:
                result["zone3"] = m.group(1)
            m = re.search(r"<Zone4[^>]*>\s*<Power[^>]*>([^<]+)</Power>", text)
            if m:
                result["zone4"] = m.group(1)
        except Exception:
            pass
        return result

    async def async_get_zone_names(self) -> dict:
        result = {"main": None, "zone2": None, "zone3": None, "zone4": None}
        try:
            url = f"{self.base_url}/ajax/globals/get_config?type=6"
            text = await self._http_get_text(url)
            m = re.search(r"<MainZone[^>]*>([^<]*)</MainZone>", text)
            if m and m.group(1).strip():
                result["main"] = html.unescape(m.group(1)).strip()
            m = re.search(r"<Zone2[^>]*>([^<]*)</Zone2>", text)
            if m and m.group(1).strip():
                result["zone2"] = html.unescape(m.group(1)).strip()
            m = re.search(r"<Zone3[^>]*>([^<]*)</Zone3>", text)
            if m and m.group(1).strip():
                result["zone3"] = html.unescape(m.group(1)).strip()
            m = re.search(r"<Zone4[^>]*>([^<]*)</Zone4>", text)
            if m and m.group(1).strip():
                result["zone4"] = html.unescape(m.group(1)).strip()
        except Exception:
            pass
        return result

    async def async_set_zone_power(self, zone_key: str, on: bool):
        v = "1" if on else "3"
        payload = f"<{zone_key}><Power>{v}</Power></{zone_key}>"
        data = quote(payload, safe="")
        url = f"{self.base_url}/ajax/globals/set_config?type=4&data={data}"
        try:
            await self._http_get_text(url)
        except (TimeoutError, aiohttp.ClientError) as err:
            raise HomeAssistantError(f"Could not switch the zone power: {err}") from err
        await asyncio.sleep(0.3)

    _ZONE_KEY_TO_RESULT = {"MainZone": "main", "Zone2": "zone2", "Zone3": "zone3", "Zone4": "zone4"}
    _TELNET_ZONE_POWER = {
        "MainZone": ("ZMON", "ZMOFF"),
        "Zone2": ("Z2ON", "Z2OFF"),
        "Zone3": ("Z3ON", "Z3OFF"),
    }

    async def async_wait_zone_power(self, zone_key: str, on: bool, timeout: float = 3.0) -> bool:
        """Poll the zone power over HTTP until it reaches the wanted state (True) or the timeout passes (False)."""
        result_key = self._ZONE_KEY_TO_RESULT.get(zone_key)
        loop = asyncio.get_event_loop()
        deadline = loop.time() + timeout
        while True:
            v = (await self.async_get_zone_power()).get(result_key)
            if v is not None and (v == "1") == on:
                return True
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(0.5)

    async def async_telnet_zone_power(self, zone_key: str, on: bool) -> bool:
        """Fallback for zone power: the /ajax/ `Power=1` request is sometimes accepted (HTTP 200) but ignored by the receiver
        (seen on an AVR-X3700H in standby), while the telnet zone commands (ZMON/ZMOFF, Z2ON/Z2OFF, ...) always work.
        Deliberately uses the per-zone commands, not PWON, so turning on the main zone doesn't also turn on Zone 2."""
        cmds = self._TELNET_ZONE_POWER.get(zone_key)
        if not cmds:
            return False
        try:
            await self._telnet.async_send_command(cmds[0] if on else cmds[1])
            return True
        except Exception as err:
            _LOGGER.warning("Telnet zone power fallback for %s failed: %s", zone_key, err)
            return False

    async def async_get_eco_config(self) -> dict:
        result = {
            "mode": None,
            "power_on_default": None,
            "on_screen_display": None,
            "auto_standby_main": None,
            "auto_standby_zone2": None,
        }
        try:
            text = await self._ajax_get("general", 3)
            result["mode"] = self._extract(text, "Mode")
            result["power_on_default"] = self._extract(text, "PowerOnDefault")
            result["on_screen_display"] = self._extract(text, "OnScreenDisplay")
            m = re.search(r"<AutoStandby[^>]*>(.*?)</AutoStandby>", text, re.DOTALL)
            if m:
                inner = m.group(1)
                mm = re.search(r"<MainZone[^>]*>([^<]+)</MainZone>", inner)
                if mm:
                    result["auto_standby_main"] = mm.group(1)
                mz = re.search(r"<Zone2[^>]*>([^<]+)</Zone2>", inner)
                if mz:
                    result["auto_standby_zone2"] = mz.group(1)
        except Exception:
            pass
        return result

    async def async_set_eco_mode(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_eco_config())["mode"]

        await self._set_if_changed("general", 3, f"<Mode>{value}</Mode>", value, read)

    async def async_set_power_on_default(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_eco_config())["power_on_default"]

        await self._set_if_changed(
            "general", 3, f"<PowerOnDefault>{value}</PowerOnDefault>", value, read
        )

    async def async_set_on_screen_display(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_eco_config())["on_screen_display"]

        await self._set_if_changed(
            "general", 3, f"<OnScreenDisplay>{value}</OnScreenDisplay>", value, read
        )

    async def async_set_auto_standby_main(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_eco_config())["auto_standby_main"]

        await self._set_if_changed(
            "general", 3, f"<AutoStandby><MainZone>{value}</MainZone></AutoStandby>", value, read
        )

    async def async_set_auto_standby_zone2(self, value: str):

        async def read() -> str | None:
            return (await self.async_get_eco_config())["auto_standby_zone2"]

        await self._set_if_changed(
            "general", 3, f"<AutoStandby><Zone2>{value}</Zone2></AutoStandby>", value, read
        )

    async def async_get_front_display(self):
        text = await self._ajax_get("general", 10)
        return self._extract(text, "Dimmer")

    async def async_set_front_display(self, value: str):
        await self._set_if_changed(
            "general", 10, f"<Dimmer>{value}</Dimmer>", value, self.async_get_front_display
        )

    async def async_get_network_info(self) -> dict:
        result = {
            "ip_address": None,
            "mac_ethernet": None,
            "mac_wifi": None,
            "connection": None,
            "dhcp": None,
        }
        try:
            text = await self._ajax_get("network", 2)
            result["ip_address"] = self._extract(text, "IPAddress")
            result["connection"] = self._extract(text, "Connection")
            result["dhcp"] = self._extract(text, "DHCP")
            m = re.search(r"<MacAddress[^>]*>(.*?)</MacAddress>", text, re.DOTALL)
            if m:
                inner = m.group(1)
                me = re.search(r"<Ethernet[^>]*>([^<]+)</Ethernet>", inner)
                if me:
                    result["mac_ethernet"] = me.group(1)
                mw = re.search(r"<WiFi[^>]*>([^<]+)</WiFi>", inner)
                if mw:
                    result["mac_wifi"] = mw.group(1)
        except Exception:
            pass
        return result

    async def async_get_network_diagnostics(self) -> dict:
        result = {"physical": None, "router": None, "internet": None}
        try:
            text = await self._ajax_get("network", 7)
            result["physical"] = self._extract(text, "Connection")
            result["router"] = self._extract(text, "RouterAccess")
            result["internet"] = self._extract(text, "InternetAccess")
        except Exception:
            pass
        return result

    async def async_get_device_info(self) -> dict:
        result = {"model": None, "name": None, "mac": None, "sw_version": None}
        try:
            text = await self._ajax_get("network", 6)
            default_name = self._extract(text, "DefaultName")
            current_name = self._extract(text, "CurrentName")
            default_name = html.unescape(default_name) if default_name else None
            current_name = html.unescape(current_name) if current_name else None
            if default_name:
                model = default_name.strip()
                if model.lower().startswith("denon "):
                    model = model[6:].strip()
                result["model"] = model or default_name.strip()
            if current_name and current_name.strip():
                result["name"] = current_name.strip()
            elif default_name:
                result["name"] = default_name.strip()
        except Exception:
            pass
        try:
            net = await self.async_get_network_info()
            mac = net.get("mac_ethernet")
            if mac:
                mac = mac.strip().lower()
                if len(mac) == 12:
                    mac = ":".join(mac[i : i + 2] for i in range(0, 12, 2))
                result["mac"] = mac
        except Exception:
            pass
        return result

    async def async_get_now_playing(self) -> dict:
        return await self._telnet.async_query_now_playing()

    async def async_set_sound_mode(self, mode: str) -> None:
        await self._require_zone_powered("change sound mode")
        try:
            await self._telnet.async_send_command(f"MS{mode}")
        except (TimeoutError, OSError) as err:
            raise HomeAssistantError(f"Failed to set sound mode: {err}") from err
        await asyncio.sleep(0.3)

    async def async_select_sound_mode(self, genre: str, name: str, *, switch_genre: bool) -> None:
        """Pick a mode from the receiver's own list (genre MOV, MUS or GAM)."""
        await self._require_zone_powered("change sound mode")
        try:
            offered = await self._telnet.async_select_sound_mode(
                genre, name, switch_genre=switch_genre
            )
        except (TimeoutError, OSError) as err:
            raise HomeAssistantError(f"Failed to set sound mode: {err}") from err
        if not offered:
            raise HomeAssistantError(
                f"The receiver does not offer the sound mode {name} for the current source"
            )

    async def async_get_all(self, *, include_slow: bool = True) -> dict:
        """Read everything; without include_slow the rarely changing values stay None."""
        data = {
            "speaker_preset": None,
            "restorer": None,
            "network_control": None,
            "airplay": None,
            "volume_scale": None,
            "volume_limit": None,
            "volume_power_on_level": None,
            "volume_mute_level": None,
            "subwoofer_level_1": None,
            "subwoofer_level_2": None,
            "multeq": None,
            "lrbypass": None,
            "dynamic_eq": None,
            "dynamic_volume": None,
            "reference_level_offset": None,
            "lfc": None,
            "containment_amount": None,
            "containment_amount_enabled": None,
            "auto_lip_sync": None,
            "audio_delay_adjust": None,
            "zone_power_main": None,
            "zone_power_zone2": None,
            "zone_power_zone3": None,
            "zone_power_zone4": None,
            "zone_names": {"main": None, "zone2": None, "zone3": None, "zone4": None},
            "eco_mode": None,
            "eco_power_on_default": None,
            "eco_on_screen_display": None,
            "eco_auto_standby_main": None,
            "eco_auto_standby_zone2": None,
            "front_display_dimmer": None,
            "network_ip": None,
            "network_mac_ethernet": None,
            "network_mac_wifi": None,
            "network_connection": None,
            "network_dhcp": None,
            "diag_physical": None,
            "diag_router": None,
            "diag_internet": None,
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

        self.http_answered = False
        sem = asyncio.Semaphore(4)

        async def run_safe(coro):
            async with sem:
                try:
                    return await coro
                except Exception:
                    return None

        tasks = {
            "speaker_preset": run_safe(self.async_get_speaker_preset()),
            "restorer": run_safe(self.async_get_restorer()),
            "network_control": run_safe(self.async_get_network_control()),
            "airplay": run_safe(self.async_get_airplay()),
            "volume_config": run_safe(self.async_get_volume_config()),
            "subwoofer_config": run_safe(self.async_get_subwoofer_config()),
            "audyssey_config": run_safe(self.async_get_audyssey_config()),
            "audio_delay": run_safe(self.async_get_audio_delay_config()),
            "zone_power": run_safe(self.async_get_zone_power()),
            "eco": run_safe(self.async_get_eco_config()),
            "dimmer": run_safe(self.async_get_front_display()),
            "now_playing": run_safe(self.async_get_now_playing()),
        }
        if include_slow:
            tasks |= {
                "zone_names": run_safe(self.async_get_zone_names()),
                "network_info": run_safe(self.async_get_network_info()),
                "diagnostics": run_safe(self.async_get_network_diagnostics()),
            }

        keys = list(tasks.keys())
        results = await asyncio.gather(*[tasks[k] for k in keys])
        res_dict = dict(zip(keys, results))

        # Single failed requests are tolerated, but no answer at all means the receiver is gone.
        now_playing = res_dict["now_playing"] or {}
        if not self.http_answered and all(v is None for v in now_playing.values()):
            raise HomeAssistantError("The receiver does not answer over HTTP or telnet")

        if res_dict["speaker_preset"] is not None:
            data["speaker_preset"] = res_dict["speaker_preset"]
        if res_dict["restorer"] is not None:
            data["restorer"] = res_dict["restorer"]
        if res_dict["network_control"] is not None:
            data["network_control"] = res_dict["network_control"]
        if res_dict["airplay"] is not None:
            data["airplay"] = res_dict["airplay"]

        vc = res_dict["volume_config"]
        if vc:
            data["volume_scale"] = vc.get("scale")
            data["volume_limit"] = vc.get("limit")
            data["volume_power_on_level"] = vc.get("power_on_level")
            data["volume_mute_level"] = vc.get("mute_level")

        sc = res_dict["subwoofer_config"]
        if sc:
            data["subwoofer_level_1"] = sc.get("sub1")
            data["subwoofer_level_2"] = sc.get("sub2")

        au = res_dict["audyssey_config"]
        if au:
            data["multeq"] = au.get("multeq")
            data["lrbypass"] = au.get("lrbypass")
            data["dynamic_eq"] = au.get("dynamic_eq")
            data["reference_level_offset"] = au.get("reference_level_offset")
            data["dynamic_volume"] = au.get("dynamic_volume")
            data["lfc"] = au.get("lfc")
            data["containment_amount"] = au.get("containment_amount")
            data["containment_amount_enabled"] = au.get("containment_amount_enabled", False)

        ad = res_dict["audio_delay"]
        if ad:
            data["auto_lip_sync"] = ad.get("auto_lip_sync")
            data["audio_delay_adjust"] = ad.get("adjust")

        zp = res_dict["zone_power"]
        if zp:
            data["zone_power_main"] = zp.get("main")
            data["zone_power_zone2"] = zp.get("zone2")
            data["zone_power_zone3"] = zp.get("zone3")
            data["zone_power_zone4"] = zp.get("zone4")

        zn = res_dict.get("zone_names")
        if zn:
            data["zone_names"] = zn

        eco = res_dict["eco"]
        if eco:
            data["eco_mode"] = eco.get("mode")
            data["eco_power_on_default"] = eco.get("power_on_default")
            data["eco_on_screen_display"] = eco.get("on_screen_display")
            data["eco_auto_standby_main"] = eco.get("auto_standby_main")
            data["eco_auto_standby_zone2"] = eco.get("auto_standby_zone2")

        if res_dict["dimmer"] is not None:
            data["front_display_dimmer"] = res_dict["dimmer"]

        ni = res_dict.get("network_info")
        if ni:
            data["network_ip"] = ni.get("ip_address")
            data["network_mac_ethernet"] = ni.get("mac_ethernet")
            data["network_mac_wifi"] = ni.get("mac_wifi")
            data["network_connection"] = ni.get("connection")
            data["network_dhcp"] = ni.get("dhcp")

        nd = res_dict.get("diagnostics")
        if nd:
            data["diag_physical"] = nd.get("physical")
            data["diag_router"] = nd.get("router")
            data["diag_internet"] = nd.get("internet")
        np = res_dict.get("now_playing")
        if np:
            data["audio_format_raw"] = np.get("audio_format_raw")
            data["audio_signal_code"] = np.get("audio_signal_code")
            data["audio_category"] = np.get("audio_category")
            data["audio_sample_rate"] = np.get("audio_sample_rate")
            data["video_input_res"] = np.get("video_input_res")
            data["video_output_res"] = np.get("video_output_res")
            data["sound_mode"] = np.get("sound_mode")
            data["input_signal_type"] = np.get("input_signal_type")
            data["sound_mode_list"] = np.get("sound_mode_list")

        return data
