# leafd: Nanoleaf lights that follow the sun

Two Nanoleaf Elements controllers (`Elements-A1CF.local`, `Elements-CB22.local`, local API on port
16021). leafd sets their brightness and colour temperature from the sun's real elevation at the
location in `config.json`. It never turns a light on by itself, and it backs off when someone
changes the light by hand. The Nanoleaf phone app and the Sense+ wall switch keep working as before:
leafd sees their changes on each controller's event stream and adjusts its mode.

```
python -m leafd run           what the LaunchAgent runs: follow the sun + API on 127.0.0.1:8789
python -m leafd now           values for this moment
python -m leafd table [date]  a day's schedule
python -m leafd demo [s]      sweep a whole day on the real lights in ~18 s, then restore them
./leafctl install-service | uninstall-service | restart | status | logs
python3 test_state.py         every state-machine transition against a fake controller
```

Stdlib only (runs on Homebrew `python3`, no venv).

## Files

| File | In git | What |
|---|---|---|
| `config.json` | no | location, timezone, night/day values, port. Copy `config.example.json`. |
| `tokens.env` | no | `TOKEN_A1CF=…`, `TOKEN_CB22=…`. Create with `scripts/pair.sh` (hold a controller's power button 5–7 s). Tokens belong to the controller, so they work from any Mac on the LAN. |
| `data/events-YYYY-MM-DD.jsonl` | no | mode changes, commands, reachability; same line format as airctl's events, so the panel merges them. |
| `data/state.json` | no | each controller's mode, so a restart keeps a hand-dimmed light in FOLLOW_TEMP. |

## Brightness and colour

Sun at or below `elevation_night` (−6°, end of civil twilight) → night values (20 %, 1500 K, the
panels' warmest). At or above `elevation_full_day` (30°) → day values (100 %, 4000 K, the panels'
coolest). A smoothstep in between. The sun is computed from UTC, so DST needs no handling.

## State machine (per controller, `leafd/state.py`)

| State | Brightness | Colour temp | Entered when |
|---|---|---|---|
| OFF | untouched | untouched | the light is off |
| FOLLOW | follows the sun | follows the sun | light turned on (from any state), or `/follow` |
| FOLLOW_TEMP | kept as the user set it | follows the sun | brightness changed by hand (> 2 %) |
| MANUAL | untouched | untouched | a colour, scene or another white (> 60 K off) chosen |

Off then on always returns to FOLLOW. Updates once a minute, and 2 s after any change the
controller reports.

## API (127.0.0.1:8789; the panel proxies it as /api/leaf)

| Route | Does |
|---|---|
| `GET /status` | sun target, each controller's on/brightness/ct/mode |
| `GET /history?hours=24` | events |
| `GET or POST /device/<id>/on`, `/off` | power |
| `GET or POST /device/<id>/follow` | back to full FOLLOW (turns the light on if it is off) |
| `GET or POST /device/<id>/brightness?value=40` | set brightness (leafd then keeps it: FOLLOW_TEMP) |

## Diagnostics (`scripts/`)

- `monitor.sh <ID>`: log the controller's event stream plus a 10 s poll to `logs/<ID>.log`.
- `offwatch.sh <ID> [cycles] [max-wait]`: turn it off and time how long until something turns it back on.
  This found the Sense+ switch turning A1CF back on about 75 s after every off (2026-11-25). The fix
  was ungrouping and regrouping the Elements in the Nanoleaf app, then setting up the switch again.
  If it comes back, pull the switch's battery and rerun `offwatch.sh A1CF 1 300` to confirm.
- `pair.sh [seconds]`: catch a controller's 30 s pairing window and write its token.
