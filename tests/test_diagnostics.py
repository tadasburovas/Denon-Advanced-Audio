"""Diagnostics: useful values stay, addresses and names do not."""

import json

from custom_components.denon_advanced_audio.diagnostics import async_get_config_entry_diagnostics


async def test_diagnostics_are_redacted(hass, coordinator, receiver, config_entry):
    receiver.xml[("network", "2")] = (
        "<IPAddress>192.0.2.10</IPAddress><MacAddress><Ethernet>0005cd112233</Ethernet>"
        "<WiFi>0005cd445566</WiFi></MacAddress>"
    )
    receiver.xml[("network", "6")] = (
        "<DefaultName>Denon AVR-X3700H</DefaultName><CurrentName>Secret Den</CurrentName>"
    )
    receiver.xml[("globals", "6")] = "<MainZone>Secret Room</MainZone>"
    coordinator._slow_due = 0
    await coordinator.async_refresh()
    coordinator.device_info_data = await coordinator.api.async_get_device_info()

    result = await async_get_config_entry_diagnostics(hass, config_entry)
    text = json.dumps(result).lower()
    for private in ("192.0.2.10", "0005cd", "00:05:cd", "secret"):
        assert private not in text
    assert result["device"]["model"] == "AVR-X3700H"
    assert result["data"]["restorer"] == "1"
    assert result["connection"] == {"scheme": "http", "port": 80, "verify_ssl": False}
