"""The receiver has one telnet slot: connections must never overlap."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.denon_advanced_audio.telnet import DenonTelnetClient


async def test_poll_and_command_do_not_overlap():
    open_now = peak = 0

    async def connect(host, port):
        nonlocal open_now, peak
        open_now += 1
        peak = max(peak, open_now)
        await asyncio.sleep(0.01)
        reader = MagicMock(read=AsyncMock(side_effect=[b"MSSTEREO\r", b""]))
        writer = MagicMock(drain=AsyncMock())

        async def wait_closed():
            nonlocal open_now
            open_now -= 1

        writer.wait_closed = wait_closed
        return reader, writer

    client = DenonTelnetClient("192.0.2.10")
    with patch("asyncio.open_connection", connect):
        result, *_ = await asyncio.gather(
            client.async_query_now_playing(),
            client.async_send_command("ZMON"),
            client.async_send_command("MSMOVIE"),
        )
    assert result["sound_mode"] == "STEREO"
    assert peak == 1
