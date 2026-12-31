<p align="center"><img src="custom_components/denon_advanced_audio/brand/logo@2x.png" alt="Denon Advanced Audio" height="128"></p>

# Denon Advanced Audio

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/integration)
[![Validate](https://github.com/tadasburovas/Denon-Advanced-Audio/actions/workflows/validate.yml/badge.svg)](https://github.com/tadasburovas/Denon-Advanced-Audio/actions/workflows/validate.yml)
[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=tadasburovas&repository=Denon-Advanced-Audio&category=integration)

Home Assistant custom integration exposing the **advanced Denon AVR settings** that the built-in Denon integration does not: speaker presets, full Audyssey control, volume limits, subwoofer levels, sound modes, zone power, ECO settings, front display, network diagnostics, and live **"Now Playing" audio and video quality** sensors.

> Unofficial. Not affiliated with or endorsed by Denon. It complements the built-in `denonavr` integration (keep using that one for volume, source and media control).

## Features

- **Speaker & Audyssey** – Speaker Preset 1 / 2, MultEQ XT32 (Reference / L/R Bypass / Flat / Off), Dynamic EQ, Dynamic Volume (Off / Light / Medium / Heavy), Reference Level Offset (0 / 5 / 10 / 15 dB), LFC and Containment Amount (1–7).
- **Volume** – Volume Scale, Volume Limit, Power On Level, Mute Level.
- **Audio** – Restorer, Subwoofer Level 1 / 2 (−12.0 … +12.0 dB in 0.5 dB steps), Auto Lip Sync, Audio Delay (0–999 ms).
- **Sound mode** – a quick selector mirroring the receiver's Movie / Music / Game / Pure buttons, and a full selector of the individual modes, taken from the receiver's own list for the current source and signal (e.g. Stereo, Dolby Surround, DTS Neural:X, DTS Virtual:X, Multi Ch Stereo). Verified against a real AVR-X3700H, not guessed from protocol docs.
- **Now Playing quality** – audio format (e.g. `Dolby Atmos`, `DTS:X`, `PCM`), signal category, sample rate, video input/output resolution and scaling – handy to confirm that Atmos, DTS:X or 4K passthrough actually reaches the AVR.
- **Zone power** – Main Zone and Zone 2–4 power switches named after your custom zone names (e.g. "Kitchen Power"); Zones 3 / 4 only where the model has them.
- **ECO / General** – ECO Mode, Power On Default, On Screen Display, Auto Standby (Main Zone and Zone 2), Front Display brightness.
- **Network** – Network Control, AirPlay, plus diagnostic sensors: IP, MAC (Ethernet / Wi-Fi), connection type, DHCP, physical connection, router and internet access.
- **Device** – model and name are read from the AVR; the Ethernet MAC is added to the device registry so Home Assistant links it with other integrations for the same receiver (e.g. `denonavr`).
- **Safe writes** – settings are not sent when they already have the requested value or when all zones are off (the receiver would reject them); receiver errors are raised as Home Assistant errors.

## Supported devices

| Model | Status |
|---|---|
| Denon AVR-X3700H | Tested |

Other Denon AVR-X and AVC receivers that expose the standard `/ajax/` web control endpoints (most 2018+ models) should work but are untested. The Now Playing sensors need the `SSINFAISSIG`, `SSINFAISFSV`, `SSINFSIGRES` and `SYSDA` telnet commands (X-series 2018+). Please open an issue with your model and firmware version, whether it works or not.

## Requirements

- Home Assistant 2026.3 or newer.
- The receiver's web control interface reachable from Home Assistant: port **8080** (HTTP) or **10443** (HTTPS), or via a reverse proxy.
- For the Now Playing sensors and sound modes: **TCP port 23 (telnet)** reachable on the receiver (enabled by default on X-series).
- The receiver powered on (not in standby) to change settings.

## Installation

### HACS (recommended)

[![Open your Home Assistant instance and open this repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=tadasburovas&repository=Denon-Advanced-Audio&category=integration)

1. Click the button above, or open **HACS** (**Settings → Marketplace** in Home Assistant 2026.11+) and search for **Denon Advanced Audio**.
2. Click **Download**.
3. Restart Home Assistant.

### Manual

1. Copy `custom_components/denon_advanced_audio` into your `config/custom_components/` folder.
2. Restart Home Assistant.

## Configuration

[![Open your Home Assistant instance and start setting up Denon Advanced Audio.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=denon_advanced_audio)

1. Click the button above, or go to **Settings → Devices & services → Add integration** and search for **Denon Advanced Audio**.
2. Fill in the fields:

   | Field | Description |
   |---|---|
   | Base URL | The receiver's web control URL, e.g. `https://192.168.1.100:10443` (see below). With only an IP address, ports 10443 and 8080 are tried |
   | Verify SSL certificate | Leave off for the receiver's self-signed certificate; turn on only behind a reverse proxy with a valid certificate |

The device name and model are read from the receiver automatically.

### Finding the Base URL

| Setup | Base URL |
|---|---|
| Direct, HTTPS | `https://192.168.X.X:10443` |
| Direct, HTTP | `http://192.168.X.X:8080` |
| Behind a reverse proxy | `https://avr.example.com` |

Open the URL in a browser – you should see the Denon web control page.

### Reconfigure

Change the receiver address (e.g. after its IP changed) with **Reconfigure** (⋮ menu on the integration entry) – entities and history are kept.

## Entities

| Entity | Type | Description | Default |
|---|---|---|---|
| Speaker Preset | select | Preset 1 / Preset 2 | ✅ |
| MultEQ XT32 | select | Reference / L/R Bypass / Flat / Off | ✅ |
| Dynamic EQ | switch | | ✅ |
| Dynamic Volume | select | Off / Light / Medium / Heavy | ✅ |
| Reference Level Offset | select | 0 / 5 / 10 / 15 dB | ✅ |
| LFC | switch | Audyssey Low Frequency Containment | ✅ |
| Containment Amount | number | 1–7, adjustable only while LFC is on | ✅ |
| Volume Scale | select | 0–98 / −79.5 … 18.0 dB | ✅ |
| Volume Limit | select | Off, −20 … 0 dB | ✅ |
| Power On Level | select | −80 … +18 dB | ✅ |
| Mute Level | select | Full / −40 dB / −20 dB | ✅ |
| Restorer | select | Off / Low / Medium / High | ✅ |
| Subwoofer Level 1 / 2 | number | −12.0 … +12.0 dB, step 0.5 | ✅ |
| Auto Lip Sync | switch | | ✅ |
| Audio Delay | number | 0–999 ms | ✅ |
| Sound Mode (Quick) | select | Movie / Music / Game / Pure | ✅ |
| Sound Mode | select | Modes the receiver offers for the current source, narrowed to the active category | ❌ |
| Main Zone / Zone 2–4 Power | switch | Named after the AVR's zone names; Zones 3 / 4 only on models that have them | ✅ |
| ECO Mode | select | On / Auto / Off | ✅ |
| Power On Default | select | Last / On / Auto / Off | ✅ |
| On Screen Display | select | Always On / Auto / Off | ✅ |
| Auto Standby Main Zone | select | 60 / 30 / 15 min / Off | ✅ |
| Auto Standby Zone 2 | select | 8 / 4 / 2 hours / Off | ✅ |
| Front Display | select | Bright / Dim / Dark / Off | ✅ |
| Network Control | select | Off / Always On | ✅ |
| AirPlay | switch | | ✅ |
| Audio Format | sensor | Diagnostic. e.g. `Dolby Audio - DD`, `Dolby Atmos`, `DTS-HD MA`, `PCM` | ✅ |
| Audio Category | sensor | Diagnostic. `Dolby`, `DTS`, `PCM`, `Multi-ch PCM`, `Auro-3D`, `HEOS/Streaming`, … | ✅ |
| Audio Sample Rate | sensor | Diagnostic. e.g. `48 kHz` | ✅ |
| Video Input / Output Resolution | sensor | Diagnostic. e.g. `4K50`, `1080p60` | ✅ |
| Video Scaling | sensor | Diagnostic. `Passthrough` / `Upscaling` / `Downscaling` / `TV Audio (ARC)` / `No signal` | ✅ |
| Sound Mode | sensor | Diagnostic. The receiver's active mode as reported | ✅ |
| Input Signal Type | sensor | Diagnostic | ✅ |
| Output Channels (Estimated) | sensor | Diagnostic. Estimated from the source format, sound mode and subwoofer; not reported by the receiver | ❌ |
| IP Address, MAC Address (Ethernet / Wi-Fi), Connection Type, DHCP | sensor | Diagnostic | ✅ |
| Physical Connection, Router Access, Internet Access | sensor | Diagnostic. OK / Failed | ✅ |

Diagnostic sensors appear in the collapsed **Diagnostic** section of the device page.

## Data updates

- Entities are refreshed every **30 seconds** in a single poll over HTTP; zone names and the network sensors every **10 minutes**. A changed setting is shown as soon as the receiver accepts it.
- The Now Playing sensors add one short telnet connection (about 1 second) per poll, then the socket is closed. After a sound mode or signal change, and every 5 minutes, one poll takes 2–3 seconds longer to read the list of sound modes.
- If the receiver does not answer at all, its entities become **unavailable** until the next successful poll.
- Some values are empty while the receiver is in standby; they fill in on the next poll after it is powered on.

## Examples

A Denon-style control panel card is included in [`examples/denon_control_panel.yaml`](examples/denon_control_panel.yaml) (zones, speaker preset, Audyssey, volume, audio, ECO, network). Now Playing cards: [`examples/denon_now_playing_markdown_card.yaml`](examples/denon_now_playing_markdown_card.yaml) and [`examples/denon_now_playing_glance_card.yaml`](examples/denon_now_playing_glance_card.yaml).

To add one: **Overview → ⋮ → Edit dashboard → + Add card → Manual**, paste the YAML, save. The examples use `denon_*` entity ids (e.g. `switch.denon_main_zone_power`); adjust them to yours (**Settings → Devices & services → Denon Advanced Audio → Entities**).

Now Playing quality as a Markdown card:

```yaml
type: markdown
title: Now Playing Quality
content: >
  **Audio:** {{ states('sensor.denon_audio_format') }}
  ({{ states('sensor.denon_audio_sample_rate') }})


  **Video:** {{ states('sensor.denon_video_input_resolution') }}
   → {{ states('sensor.denon_video_output_resolution') }}
  ({{ states('sensor.denon_video_scaling') }})
```

Night mode for movies – set the sound mode first, then Dynamic Volume (order matters, see Troubleshooting):

```yaml
actions:
  - action: select.select_option
    target:
      entity_id: select.denon_sound_mode_quick
    data:
      option: Movie
  - action: select.select_option
    target:
      entity_id: select.denon_dynamic_volume
    data:
      option: Heavy
    continue_on_error: true
```

## Known limitations

- **Containment Amount** is adjustable only while **LFC** is on – the receiver itself greys it out otherwise.
- **Dynamic Volume / Dynamic EQ** cannot be changed in DIRECT / PURE DIRECT; the integration leaves them unchanged (info log, no error).
- The update interval is fixed at 30 seconds (no option yet).
- The receiver accepts only **one telnet connection at a time**. If the built-in `denonavr` integration also uses telnet, the Now Playing sensors can miss polls: the last value is kept for two of them, then they report unknown until telnet answers again. Disable telnet in `denonavr` (**Settings → Devices & services → Denon → Configure**) to avoid it.
- The options of **Sound Mode** change with the source and signal, so an automation can pick only a mode the receiver offers at that moment.
- Zone 3 / Zone 4 switches are created only if the receiver reports those zones (e.g. the AVR-X3700H has Main Zone and Zone 2 only).

## Troubleshooting

### Cannot connect

- Open the Base URL in a browser on the Home Assistant host.
- With HTTPS and the receiver's self-signed certificate, turn **Verify SSL certificate** off.
- Make sure the receiver is on – the web UI is unavailable in some standby modes.

### "Did not return a valid Speaker Preset response"

Open `/ajax/speakers/get_config?type=11` on the Base URL in a browser; you should get XML like `<SpeakerPreset>1</SpeakerPreset>`. Very old models may not support this endpoint.

### Reporting a problem

Attach the diagnostics file to the issue: **Settings → Devices & services → Denon Advanced Audio → ⋮ → Download diagnostics**. IP and MAC addresses and the receiver and zone names are removed from it.

### Some entities show unknown

The receiver returns empty data in some standby modes – power it on and wait one poll (30 s). Check the logs for `denon_advanced_audio` warnings.

### Now Playing sensors show unknown

- Check that port 23 is reachable: `nc -vz <avr-ip> 23`.
- Temporarily disable the built-in `denonavr` integration to see whether it holds the telnet connection.
- Power the receiver on – standby disables most telnet responses.

### Dynamic Volume / Dynamic EQ: "Internal Server Error" (HTTP 500)

Fixed in v0.3.16: the receiver answers HTTP 500 to a same-value write and while the setting is greyed out. The integration now skips same-value writes and waits up to 6 s while the sound mode is changing. In automations, set the sound mode first and Dynamic Volume after it.

### Model or device name is wrong

The model comes from **Network → Friendly Name → Default Name** on the receiver, the device name from **Network → Friendly Name → Current Name** (rename it in the receiver's web UI or the Denon app).

### Debug logging

```yaml
logger:
  logs:
    custom_components.denon_advanced_audio: debug
```

Attach the relevant log lines to an [issue](https://github.com/tadasburovas/Denon-Advanced-Audio/issues).

## Removing the integration

1. **Settings → Devices & services → Denon Advanced Audio → ⋮ → Delete**. The receiver keeps its current settings.
2. Remove it in **HACS** (or delete `custom_components/denon_advanced_audio`) and restart Home Assistant.

## Technical details

<details>
<summary>How it works</summary>

The integration uses the Denon web control API over **HTTP(S)** – the same `/ajax/` endpoints as the receiver's built-in web UI – through Home Assistant's shared HTTP session (keep-alive). Telnet (port 23) is used briefly per poll for the Now Playing information, which `/ajax/` does not expose, and for sound modes (`MS<mode>`) and zone power (`ZMON`/`ZMOFF`, `Z2ON`/`Z2OFF`, …).

- HTTP works over reverse proxies with HTTPS.
- Setting changes are skipped when all zones are off, which prevents receiver API lock-ups.
- Zone power uses telnet first: the `/ajax/` `Power=1` request is sometimes accepted (HTTP 200) but ignored in standby. HTTP is the fallback. Per-zone commands are used, never `PWON`, so turning on the Main Zone does not also turn on Zone 2.
- If telnet is unavailable, the Now Playing sensors keep their last value for two polls and then report unknown, while everything else keeps working.
- If only HTTP is unavailable, the settings keep their last value for two polls and then report unknown (zone switches: unavailable).

</details>

<details>
<summary>Endpoints</summary>

| Feature | Endpoint | Payload |
|---|---|---|
| Speaker Preset | `/ajax/speakers/get_config?type=11` / `set_config?type=11` | `<SpeakerPreset>X</SpeakerPreset>` |
| Restorer | `/ajax/audio/get_config?type=5` / `set_config?type=5` | `<Restorer>X</Restorer>` |
| Audio Delay | `/ajax/audio/get_config?type=6` / `set_config?type=6` | `<AutoLipSync>`, `<Adjust>` |
| Volume settings | `/ajax/audio/get_config?type=7` / `set_config?type=7` | `<Scale>`, `<Limit>`, `<PowerOnLevel>`, `<MuteLevel>` |
| Subwoofer Levels | `/ajax/audio/get_config?type=3` / `set_config?type=3` | `<SubwooferLevel1>`, `<SubwooferLevel2>` |
| Audyssey | `/ajax/audio/get_config?type=9` / `set_config?type=9` | `<MultEQ>`, `<DynamicEQ>`, `<ReferenceLevelOffset>`, `<DynamicVolume>`, `<AudysseyLFC>`, `<Containmentamount>` |
| Zone Power | `/ajax/globals/get_config?type=4` / `set_config?type=4` | `<MainZone><Power>X</Power></MainZone>`, `<Zone2><Power>X</Power></Zone2>` |
| Zone Names | `/ajax/globals/get_config?type=6` | `<MainZone>`, `<Zone2>` friendly names |
| ECO / General | `/ajax/general/get_config?type=3` / `set_config?type=3` | `<Mode>`, `<PowerOnDefault>`, `<OnScreenDisplay>`, `<AutoStandby>` |
| Front Display | `/ajax/general/get_config?type=10` / `set_config?type=10` | `<Dimmer>X</Dimmer>` |
| Network Control | `/ajax/network/get_config?type=5` / `set_config?type=5` | `<Control>X</Control>` |
| Network Information | `/ajax/network/get_config?type=2` | IP, MAC (Ethernet / Wi-Fi), connection, DHCP |
| Network Diagnostics | `/ajax/network/get_config?type=7` | Physical connection, router access, internet access |
| Device Info | `/ajax/network/get_config?type=6` | `<DefaultName>`, `<CurrentName>` |
| AirPlay | `/ajax/network/get_config?type=9` / `set_config?type=9` | `<AirPlay><Value>X</Value></AirPlay>` |
| Now Playing (telnet :23) | ASCII commands terminated with `\r` | `SSINFAISSIG ?`, `SSINFAISFSV ?`, `SSINFSIGRES ?`, `SYSDA ?` |

Value encodings:

- **Volume Limit / Power On Level** – dB + 80 (−52 dB = 28, 0 dB = 80, +18 dB = 98)
- **Subwoofer Level 1 / 2** – dB × 10 (−1.5 dB = −15, +3.0 dB = 30)
- **Zone Power** – 1 = On, 3 = Off
- **Boolean settings** – 1 = On, 2 = Off
- **Audio signal category (`SSINFAISSIG`)** – 2-character hex: 01 Analog, 02 PCM, 03 Dolby, 04 DTS, 05 MPEG, 06 AAC, 07 Multi-ch PCM, 08 Auro-3D, 09 HEOS
- **Video resolution (`SSINFSIGRES`)** – tokens like `4K50`, `1080p60`, `---` (no signal)

</details>

<details>
<summary>Sound mode logic</summary>

The receiver publishes its modes for the current source and signal (`OPSMLALL ?`), grouped into Movie, Music, Game and Pure, with the active one marked. Both entities follow that list; a listed mode is picked by its position (`OPSML <nn>`), Pure modes and categories by `MS<mode>`. The "Dolby Audio - " prefix is left out of the option names.

If the list is not available, a built-in table is used, as described below. Its modes and grouping were verified on an AVR-X3700H against its own Sound Mode UI, which groups modes into Movie, Music, Game and Pure. Movie / Music / Game share a common pool of modes plus 1–3 exclusive to each; Pure has its own three (Direct, Pure Direct, Auto).

- **Sound Mode (Quick)** – for Movie / Music / Game the receiver jumps to the mode last used in that category. Pure has no category command (`MSPURE` is a no-op), so the integration remembers which of Direct / Pure Direct / Auto you last used and sends that (Pure Direct if nothing is remembered yet).
- **Auto** is not a fixed state: it resolves to whatever processing fits the content (Auto with PCM reads back as "Dolby Audio - Dolby Surround"). Selecting it explicitly is the only way the integration can learn you use it.
- The category shown is certain only when the active mode belongs to one category (e.g. Mono Movie → Movie, Direct → Pure). For modes reachable from several categories (Stereo, Dolby Surround, DTS Neural:X, Multi Ch Stereo, Virtual) the mode alone does not say which produced them, so without the list the last picked or inferred category is kept. This memory and the remembered Pure submode are lost on restart and can go stale after mode changes made outside Home Assistant; they re-sync when an unambiguous mode is seen.
- **Sound Mode** (disabled by default) offers the modes of the active category when it is known, otherwise the shared Movie / Music / Game modes.

</details>

## Changelog

See [GitHub Releases](https://github.com/tadasburovas/Denon-Advanced-Audio/releases).

## License

[MIT](LICENSE)

Inspired by the [denonavr](https://github.com/ol-iver/denonavr) Python library; reverse-engineered from the Denon AVR-X3700H web control interface.
