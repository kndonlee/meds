"""Solar elevation and the light level it maps to. Pure functions; no I/O.

The sun's position is computed from UTC, so daylight saving time needs no handling.
"""
import math


def sun_elevation(when_utc, lat, lon):
    """Solar elevation in degrees (low-precision almanac formulas, ~0.01 deg)."""
    n = when_utc.timestamp() / 86400.0 + 2440587.5 - 2451545.0  # days since J2000
    mean_long = (280.460 + 0.9856474 * n) % 360
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = math.radians(mean_long + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    gmst_hours = (18.697374558 + 24.06570982441908 * n) % 24
    hour_angle = math.radians(gmst_hours * 15 + lon) - ra
    la = math.radians(lat)
    return math.degrees(math.asin(
        math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(hour_angle)))


def target(when_utc, cfg):
    """(elevation, brightness %, colour temp K) for a moment. Night at or below elevation_night,
    full day at or above elevation_full_day, a smoothstep in between."""
    elev = sun_elevation(when_utc, cfg["latitude"], cfg["longitude"])
    lo, hi = cfg["elevation_night"], cfg["elevation_full_day"]
    f = min(1.0, max(0.0, (elev - lo) / (hi - lo)))
    f = f * f * (3 - 2 * f)
    bri = cfg["brightness_night"] + (cfg["brightness_day"] - cfg["brightness_night"]) * f
    ct = cfg["kelvin_night"] + (cfg["kelvin_day"] - cfg["kelvin_night"]) * f
    return elev, round(bri), round(ct / 10) * 10
