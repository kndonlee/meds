"""Room-light detection from the Mac's ambient light sensor (no special permissions needed).

Reads the built-in display's `AmbientBrightness` (lux as 16.16 fixed point, e.g. 217245 -> 3.3) from the
IORegistry, falling back to the integer `CurrentLux` from the ALS driver. On Kimberly's iMac (M3) at
(M3): daytime ~2.1, lamp on ~3, lights off 0.1-1.7 (the sensor reads far below true room lux).

`dark` turns True once lux stays <= dark_below for dark_after_seconds, and back to False once lux stays
>= light_above for light_after_seconds (hysteresis + dwell so shadows/passers-by don't flicker it).

The sensor stops updating while the Mac's own screen is asleep (the last value just repeats), so with
`screen_asleep_is_dark` a sleeping screen counts as dark and the stale lux is ignored until it wakes.
"""

import asyncio
import ctypes
import ctypes.util
import logging
import re
import time

log = logging.getLogger(__name__)


async def read_lux():
    async def ioreg(*args):
        proc = await asyncio.create_subprocess_exec("/usr/sbin/ioreg", *args, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.DEVNULL)
        out, _ = await proc.communicate()
        return out.decode(errors="replace")

    out = await ioreg("-r", "-c", "AppleCLCD2", "-k", "AmbientBrightness", "-w0", "-d1")
    vals = [int(v) for v in re.findall(r'"AmbientBrightness" = (\d+)', out)]
    if vals:
        return vals[0] / 65536
    out = await ioreg("-r", "-c", "AppleSPUHIDDriver", "-k", "CurrentLux", "-w0")
    m = re.search(r'"CurrentLux" = (\d+)', out)
    return float(m.group(1)) if m else None


_cg = None


def screen_asleep():
    """True when the Mac's main display is asleep; False if awake or it can't be told."""
    global _cg
    try:
        if _cg is None:
            _cg = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))
            _cg.CGMainDisplayID.restype = ctypes.c_uint32
            _cg.CGDisplayIsAsleep.argtypes = [ctypes.c_uint32]
        return bool(_cg.CGDisplayIsAsleep(_cg.CGMainDisplayID()))
    except Exception as e:
        log.debug("screen sleep check failed: %s", e)
        return False


class AmbientLight:
    def __init__(self, dark_below=1.2, light_above=1.8, dark_after_seconds=120, light_after_seconds=15,
                 poll_seconds=5, screen_asleep_is_dark=True, on_change=None, on_reading=None):
        if dark_below >= light_above:
            raise ValueError("dark_below must be lower than light_above")
        self.dark_below, self.light_above = dark_below, light_above
        self.dark_after, self.light_after = dark_after_seconds, light_after_seconds
        self.poll = poll_seconds
        self.asleep_is_dark = screen_asleep_is_dark
        self.asleep = False
        self.on_change = on_change
        self.on_reading = on_reading
        self.lux = None
        self.dark = False
        self._candidate_since = None

    def update(self, lux, now, asleep=False):
        """Feed one reading; returns the new `dark` value if it changed, else None."""
        self.lux = lux
        self.asleep = asleep = bool(asleep and self.asleep_is_dark)
        if asleep:
            crossing = not self.dark      # lux is stale while the screen sleeps: head for dark, stay dark
        elif lux is None:
            return None
        else:
            crossing = (not self.dark and lux <= self.dark_below) or (self.dark and lux >= self.light_above)
        if not crossing:
            self._candidate_since = None
            return None
        if self._candidate_since is None:
            self._candidate_since = now
        needed = self.light_after if self.dark else self.dark_after
        if now - self._candidate_since >= needed:
            self.dark = not self.dark
            self._candidate_since = None
            return self.dark
        return None

    def why(self):
        if self.asleep:
            return "screen asleep"
        return "no reading" if self.lux is None else "%.1f lux" % self.lux

    async def run(self):
        log.info("ambient light: dark <= %.1f lux for %ss, light >= %.1f lux for %ss%s",
                 self.dark_below, self.dark_after, self.light_above, self.light_after,
                 "; screen asleep counts as dark" if self.asleep_is_dark else "")
        while True:
            try:
                lux = await read_lux()
                changed = self.update(lux, time.monotonic(), self.asleep_is_dark and screen_asleep())
                if changed is not None:
                    log.info("room is now %s (%s)", "DARK" if changed else "light", self.why())
                    if self.on_change:
                        await self.on_change(changed, lux)
                if self.on_reading and lux is not None and not self.asleep:
                    await self.on_reading(lux)
            except Exception as e:
                log.debug("ambient read failed: %s", e)
            await asyncio.sleep(self.poll)
