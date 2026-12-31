"""Config flow: address forms, errors, duplicates, reconfigure."""

from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from custom_components.denon_advanced_audio.config_flow import candidate_urls
from custom_components.denon_advanced_audio.const import DOMAIN

from .conftest import BASE_URL


@pytest.fixture(autouse=True)
def _no_setup():
    with patch("custom_components.denon_advanced_audio.async_setup_entry", return_value=True):
        yield


async def _submit(hass, address):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    return await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"base_url": address, "verify_ssl": False}
    )


@pytest.mark.parametrize(
    ("address", "urls"),
    [
        (" https://avr.example/denon/ ", ["https://avr.example/denon"]),
        ("http://192.0.2.10:8080", ["http://192.0.2.10:8080"]),
        (
            "192.0.2.10",
            ["https://192.0.2.10:10443", "http://192.0.2.10:8080", "https://192.0.2.10"],
        ),
        ("192.0.2.10:8080", ["http://192.0.2.10:8080", "https://192.0.2.10:8080"]),
        ("192.0.2.10:10443", ["https://192.0.2.10:10443", "http://192.0.2.10:10443"]),
        ("", []),
        ("ftp://192.0.2.10", []),
        ("192.0.2.10:port", []),
        ("my receiver", []),
    ],
)
def test_candidate_urls(address, urls):
    assert candidate_urls(address) == urls


async def test_bare_ip_finds_the_http_port(hass, receiver):
    receiver.only_port = 8080
    result = await _submit(hass, "192.0.2.10")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["base_url"] == "http://192.0.2.10:8080"
    assert result["result"].unique_id == "http://192.0.2.10:8080"


async def test_errors_are_shown(hass, receiver):
    assert (await _submit(hass, "not valid"))["errors"] == {"base": "invalid_url"}
    receiver.xml[("speakers", "11")] = "<x/>"
    assert (await _submit(hass, BASE_URL))["errors"] == {"base": "invalid_response"}
    receiver.online = False
    assert (await _submit(hass, "192.0.2.10"))["errors"] == {"base": "cannot_connect"}


async def test_duplicate_is_aborted(hass, receiver, config_entry):
    result = await _submit(hass, BASE_URL)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_accepts_a_bare_ip(hass, receiver, config_entry):
    flow = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"base_url": "192.0.2.11", "verify_ssl": False}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data["base_url"] == "https://192.0.2.11:10443"
