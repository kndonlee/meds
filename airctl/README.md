# airctl: CO₂ / temperature thermostat + Tivoo display

Runs on Kimberly's iMac as a LaunchAgent. It reads an Aranet4, switches the Toshiba portable AC
(summer) and a vent fan on a Kasa outlet (winter) on configurable thresholds, shows CO₂/temp/humidity on a Divoom Tivoo, and
logs every decision so the meds **Climate** page (`c`, or space to cycle) can explain what happened.

```
Aranet4 ─BLE─► airctl ─┬─► cooling:     Toshiba AC (msmart-ng, local LAN)        enabled = true|false per season
                       ├─► ventilation: Kasa outlet "vent-fan" via kasad :8787 (kasad also serves the Stream Deck)
                       ├─► Tivoo (tivoo.py subprocess, Bluetooth Classic)
                       ├─► data/ readings-*.jsonl, events-*.jsonl, status.json
                       └─► HTTP :8788  /status  /history?hours=24  /feedback?value=…  /control?feature=cooling&set=toggle
meds.rb Climate page ◄── HTTP 127.0.0.1:8788 on the same Mac (CLIMATE_URL=http://host.local:8788 to view another)
```

## Setup (once per machine)

```sh
cd ~/meds/airctl            # ~/repos/meds/airctl on the laptop
./setup.sh                  # venv (Python >= 3.11, Homebrew's), deps, config.toml from the example
.venv/bin/python tivoo.py scan            # Tivoo shows up as "Tivoo-audio"
.venv/bin/python tivoo.py pair <mac>
.venv/bin/python ac_setup.py              # or copy ac.json from another machine (chmod 600)
./airctlctl run                           # foreground test (Ctrl-C to stop)
./airctlctl install-service               # LaunchAgent: starts at login, restarts if it exits
```

The first Bluetooth use under launchd may show a macOS permission prompt on the iMac's screen; click Allow.
The Tivoo accepts one controller at a time, so only one machine should run the service.

## Operating

```sh
./airctlctl status      # launchd state + live snapshot
./airctlctl logs        # ~/Library/Logs/airctl.log
./airctlctl restart     # after editing config.toml or pulling code
./airctlctl uninstall-service
```

## Features are composable

Each `[[control]]` block is one feature: conditions (CO2/temp bands), timing, manual/mode rules,
and an actuator (`midea_ac`, `kasad`, `none`). Turn one off with `enabled = false`; it is then not
contacted, drops out of `/status`, and its Stream Deck keys show "disabled" / "off season".
The Stream Deck on/off + mode key controls `cooling` unless its settings say
`{"feature": "ventilation"}`.

## AC rules (cooling)

**AUTO** (default): on at CO2 >= 1500, off at <= 1000, at least 10 min off between runs.
- Manual **ON** (Stream Deck tap, `/control?set=on`, or the unit's remote, noticed within 2 min) starts a
  *manual run*: it ignores CO2 and stays on until the Aranet reads <= `manual_run_until_temp_f` (68.0F),
  for at least 10 min, then turns off and CO2 rules resume.
- Manual **OFF**, including the unit stopping itself (full tank, fault), holds it off for 10 min.
- No sensor reading for `stale_seconds` (15 min): switches to MANUAL ("no sensor") and turns the AC off.
  The next reading returns it to AUTO.

**MANUAL** (Stream Deck long press, `/control?mode=manual`): airctl never switches the AC, and taps
just turn it on or off. The mode survives restarts (`data/control-state.json`). A long press goes back
to AUTO, which applies the CO2 rules right away. The Stream Deck key shows `auto`, `MANUAL` or `NO SENSOR`.

The heater Stream Deck keys go through `/heater/press/<button>`, a relay to the esp32-ir board that
finds `heater-ir.local` over IPv4. It has no heater automation.

## Tuning (config.toml)

Each `[[control]]` is an independent feature: it turns **on** when *any* condition reaches `on_above`,
and **off** only when *all* conditions are at/below `off_below`, never sooner than `min_on_seconds`
after turning on (or `min_off_seconds` after turning off). Commands are only sent on transitions, so
remote/app changes stick until the next crossing. If the sensor goes quiet for `stale_seconds`, the
feature turns off.

Defaults: **cooling** runs only for CO₂: on at ≥ 1500, off as soon as ≤ 1100 (no minimum run; the AC is
loud), then rests ≥ 10 min. A temperature condition is included but commented out.
At startup it reads the device's real on/off state, so a restart mid-run keeps managing it.
Setpoint 60°F (clamped to the unit's 61°F) keeps the compressor, and so the exhaust, running.
Tivoo: rotating 5 s pages (CO₂ → TEMP → RH; pressure/battery optional, battery auto-added when low),
value in double-height digits, a dim progress dot walking the top row. CO₂ colors: green < 1100 ≤
orange < 1500 ≤ red. Status dots top-right: blue = AC on, green = vent fan on.

**Night mode:** with `[ambient]` enabled the Tivoo goes dark (black frame, brightness 0) when the Mac's
ambient light sensor stays ≤ `dark_below` lux for `dark_after_seconds`, and comes back at ≥ `light_above`.
The thermostat keeps running either way. While the room is light, `auto_brightness` sets the Tivoo's
brightness from lux on a log curve (default 4 lux → 10%, 30 → 25%, 150 → 50%, 1000+ → 100%).

Kim's comfort notes (Climate page keys 1–4, 0) land in the event log with the readings at that moment.

## Secrets

`ac.json` (AC LAN token/key), `config.toml`, `data/` and `.venv/` are gitignored. Copy `ac.json` between
machines by hand. If the AC is ever re-paired or its Wi-Fi reset, rerun `ac_setup.py` (needs the
**MSmartHome** login; the Toshiba AC NA app's cloud can no longer issue keys).

## Notes

- AC pairing mode: remote **LED ×7**; hotspot `net_ac_XXXX`, password `12345678`.
- Fan-only mode doesn't exhaust on this single-hose portable; only Cool vents room air.
- Tivoo protocol: see `tivoo.py` (bytes match hass-divoom's Tivoo goldens).
