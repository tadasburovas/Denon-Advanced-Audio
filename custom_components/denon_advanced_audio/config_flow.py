from __future__ import annotations

import logging

import voluptuous as vol
import yarl
from homeassistant import config_entries

from .api import DenonAdvancedAudioApi
from .const import (
    CONF_BASE_URL,
    CONF_VERIFY_SSL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

HTTPS_PORT = 10443
HTTP_PORT = 8080


def candidate_urls(address: str) -> list[str]:
    """Return the Base URLs to try for what the user typed; empty if it is not a valid address."""
    address = address.strip().rstrip("/")
    has_scheme = "://" in address
    try:
        url = yarl.URL(address if has_scheme else f"https://{address}")
        port = url.explicit_port
    except ValueError:
        return []
    if url.scheme not in ("http", "https") or not url.host or any(c.isspace() for c in address):
        return []
    if has_scheme:
        return [address]
    if port is None:
        # The receiver's own ports first, then a reverse proxy on the default HTTPS port.
        urls = [url.with_port(HTTPS_PORT), url.with_scheme("http").with_port(HTTP_PORT), url]
    else:
        urls = [url, url.with_scheme("http").with_port(port)]
        if port in (80, HTTP_PORT):
            urls.reverse()
    return [str(u).rstrip("/") for u in urls]


class DenonAdvancedAudioConfigFlow(
    config_entries.ConfigFlow,
    domain=DOMAIN,
):
    """Handle a config flow for Denon Advanced Audio."""

    VERSION = 1

    async def _async_validate(self, base_url: str, verify_ssl: bool) -> str | None:
        """Probe the AVR. Return an error key, or None if the receiver is valid."""
        from homeassistant.helpers.aiohttp_client import async_get_clientsession

        session = async_get_clientsession(self.hass, verify_ssl=verify_ssl)
        api = DenonAdvancedAudioApi(
            base_url=base_url,
            verify_ssl=verify_ssl,
            session=session,
        )

        try:
            preset = await api.async_get_speaker_preset()
        except Exception as err:
            _LOGGER.warning("Failed to connect to Denon AVR at %s: %r", base_url, err)
            return "cannot_connect"

        if preset not in ("1", "2"):
            return "invalid_response"
        return None

    async def _async_resolve(self, address: str, verify_ssl: bool) -> tuple[str, str | None]:
        """Return the working Base URL, or the address as typed and an error key."""
        urls = candidate_urls(address)
        if not urls:
            return address, "invalid_url"
        errors = []
        for url in urls:
            error = await self._async_validate(url, verify_ssl)
            if error is None:
                return url, None
            errors.append(error)
        # "Connected, but ..." says more than a failed connection to one of the other ports.
        return address, "invalid_response" if "invalid_response" in errors else errors[0]

    @staticmethod
    def _schema(base_url: str, verify_ssl: bool) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_BASE_URL, default=base_url): str,
                vol.Required(CONF_VERIFY_SSL, default=verify_ssl): bool,
            }
        )

    async def async_step_user(
        self,
        user_input: dict | None = None,
    ):
        """Handle the initial setup step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            verify_ssl = user_input[CONF_VERIFY_SSL]
            base_url, error = await self._async_resolve(user_input[CONF_BASE_URL], verify_ssl)
            if error:
                errors["base"] = error
            else:
                await self.async_set_unique_id(base_url)
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title="Denon Advanced Audio",
                    data={
                        CONF_BASE_URL: base_url,
                        CONF_VERIFY_SSL: verify_ssl,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self._schema("https://192.168.1.100:10443", DEFAULT_VERIFY_SSL),
            errors=errors,
        )

    async def async_step_reconfigure(
        self,
        user_input: dict | None = None,
    ):
        """Change the receiver address (e.g. after an IP change), keeping entities."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            verify_ssl = user_input[CONF_VERIFY_SSL]
            base_url, error = await self._async_resolve(user_input[CONF_BASE_URL], verify_ssl)
            if error:
                errors["base"] = error
            elif any(
                other.entry_id != entry.entry_id and other.unique_id == base_url
                for other in self._async_current_entries()
            ):
                return self.async_abort(reason="already_configured")
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=base_url,
                    data_updates={
                        CONF_BASE_URL: base_url,
                        CONF_VERIFY_SSL: verify_ssl,
                    },
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self._schema(
                entry.data[CONF_BASE_URL],
                entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
            ),
            errors=errors,
        )
