# Denon Advanced Audio — Home Assistant custom integration

Domain `denon_advanced_audio` · `local_polling` · no auth · HACS repo `tadasburovas/Denon-Advanced-Audio`.
Adds receiver settings the core Denon integration lacks (Audyssey, speaker presets, volume limits, subwoofer, sound mode, zones, ECO, now-playing quality). Tested on an AVR-X3700H.

## Layout
- `custom_components/denon_advanced_audio/api.py` – receiver web UI `/ajax/` XML get/set (HTTP), wraps errors in `HomeAssistantError`
- `telnet.py` – telnet client (port 23) for fast queries/commands; zone power goes telnet first, HTTP as fallback
- `coordinator.py` – single poll of everything via `api.async_get_all()`; `entity.py` base entity
- `select.py` / `switch.py` / `number.py` / `sensor.py` – entities (sound-mode logic lives in select.py)
- `config_flow.py` – base URL + verify SSL; reconfigure step
- `examples/` – Lovelace cards; `deploy.ps1` is an obsolete one-off patch script (hard-coded old path) – don't run or extend it
- `tests/` – pytest with a fake receiver (`conftest.py`). Runtime objects in `hass.data[DOMAIN][entry_id]` (legacy; template uses `entry.runtime_data`).

## Receiver quirks (keep these behaviours)
- No-op writes and writes to greyed-out settings return HTTP 500: skip same-value writes; wait for greyed-out Audyssey settings.
- `/ajax/` `Power=1` can return 200 yet be ignored in standby – use per-zone telnet commands (ZMON/Z2ON…), never PWON.
- Receiver errors surface as `HomeAssistantError` so the UI shows them.

## Rules
- Entity unique_ids must never change (users have automations on them).
- All I/O async; never block the event loop. Don't swallow exceptions silently in new code.
- New code follows the kit conventions (translation_key, EntityDescription, runtime_data); refactor existing code only when asked.
- New behaviour → add tests under `tests/` (see `/ha-test`).
- Releases via `/ha-release`; history lives in GitHub Releases (README only links there). Never move a pushed tag.
- README and release notes follow `/ha-docs`; code and README in English only; talk to the user in Lithuanian.

## Verify
`python scripts/check.py` (manifest, translations, ruff). Add `--tests` for pytest. CI runs both plus hassfest + HACS validation.
