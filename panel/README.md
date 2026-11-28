# panel: one page for the room

`http://kimberlys-imac-m3.local:8780/` on Kimberly's iMac (home Wi-Fi, see Access). A single page (`index.html`) served by `paneld.py`,
which forwards `/api/<service>/…` to the daemons that own the devices:

| Prefix | Daemon | Port | Owns |
|---|---|---|---|
| `/api/air/` | airctl (`../airctl`) | 8788 | Aranet4 readings, vent fan and AC rules, Tivoo, heater IR relay, climate log |
| `/api/kasa/` | kasad (`../kasa`) | 8787 | Kasa outlets, Motion shades |
| `/api/leaf/` | leafd (`../nanoleaf`) | 8789 | Nanoleaf sun follower |
| `/api/health` | paneld | | which of the three answer |

paneld holds no device state. If a daemon is down, only its section greys out. The Stream Deck
keys call the daemons directly, so they work with or without the panel.

## Access: home Wi-Fi with a key

The daemons listen on 127.0.0.1 only; paneld is the one door in from the network, at
`http://kimberlys-imac-m3.local:8780/`. Nothing is port-forwarded, so it only works at home.

- On the iMac itself no key is needed.
- Any other device opens the link from `./panelctl link` once. paneld stores the key as a cookie
  (HttpOnly, SameSite=Strict, ~10 years) and redirects to `/`, so the key leaves the address bar.
  Bookmark it, or Safari → Share → Add to Home Screen. Without the cookie every page and API call is 401.
- The key is in `panel.key` (gitignored, chmod 600, created on first start). To revoke every device:
  delete it, `./panelctl restart`, and open the new link on the devices you still want.
- Reads are GET; anything that changes a device must be a POST from the page (a GET gets 405), so
  another site can't fire the heater through a link or an image tag.
- Phones that don't resolve `.local` names (often Android) use the iMac's IP instead
  (`./panelctl link` prints both). That needs a DHCP reservation for the iMac on the router.

`index.html` is read from disk on every request, so a `git pull` (meds_runner does one every
5 minutes) changes the page without a restart. paneld itself only needs a restart if `paneld.py`
changes.

```
./panelctl run | install-service | uninstall-service | restart | status | logs | link
```

Stdlib only (Homebrew `python3`, no venv).

## What the page shows

- **Climate**: CO₂ with the vent thresholds, temperature, RH, pressure and the Aranet reading's age.
  A 6 h / 24 h / 3 d chart shades vent and AC runs and the dark periods when the Tivoo is off.
- **Vent fan, AC**: on/off and AUTO/MANUAL, the same rules as the Stream Deck key, and in words
  why each one is on or off right now. The AC card says "off for season" while `enabled = false`.
- **Heater**: Power, −1°, +1°, Timer through airctl's relay. Up/down send two presses after 5 s of
  quiet, like the Stream Deck keys, because the first press only wakes the heater's display.
- **Nanoleaf**: each controller's mode (follow sun / follow colour / hands off / off), on/off, a
  brightness slider (which moves it to follow colour) and Follow sun.
- **Shades, outlets**: kasad's controls. The vent fan's outlet is locked here; use the Vent card.
- **Activity**: airctl and leafd events merged (switches with reasons, mode changes, heater
  presses, comfort feedback), filterable.
