#!/usr/bin/env python3
"""Walk the state machine through each transition with a fake controller. Run: python3 test_state.py"""
from leafd.state import step, OFF, FOLLOW, FOLLOW_TEMP, MANUAL


def st(on=True, bri=50, ct=3000, mode="ct"):
    return {"on": {"value": on}, "brightness": {"value": bri}, "ct": {"value": ct}, "colorMode": mode}


def check(name, got, want):
    assert got == want, f"{name}: got {got}, want {want}"
    print("ok ", name)


B = lambda b, c: {"brightness": {"value": b}, "ct": {"value": c}}
C = lambda c: {"ct": {"value": c}}

check("off: nothing written", step(FOLLOW, (50, 3000), False, st(on=False), 60, 3100), (OFF, None, None))
check("off -> on: full control", step(OFF, None, False, st(bri=100, ct=3003), 60, 3100), (FOLLOW, B(60, 3100), (60, 3100)))
check("follow: sun moved", step(FOLLOW, (60, 3100), False, st(bri=60, ct=3100), 58, 3050), (FOLLOW, B(58, 3050), (58, 3050)))
check("follow: nothing to do", step(FOLLOW, (60, 3100), False, st(bri=60, ct=3100), 60, 3100), (FOLLOW, None, (60, 3100)))
check("dimmed by hand: temp only", step(FOLLOW, (60, 3100), False, st(bri=25, ct=3100), 58, 3050), (FOLLOW_TEMP, C(3050), (25, 3050)))
check("temp-only: dim again, still temp only", step(FOLLOW_TEMP, (25, 3050), False, st(bri=80, ct=3050), 55, 3000), (FOLLOW_TEMP, C(3000), (80, 3000)))
check("temp-only: nothing to do", step(FOLLOW_TEMP, (25, 3050), False, st(bri=80, ct=3050), 55, 3050), (FOLLOW_TEMP, None, (80, 3050)))
check("other white chosen -> manual", step(FOLLOW, (60, 3100), False, st(bri=60, ct=4000), 58, 3050), (MANUAL, None, None))
check("other white from temp-only -> manual", step(FOLLOW_TEMP, (25, 3050), False, st(bri=25, ct=2000), 58, 3000), (MANUAL, None, None))
check("colour chosen -> manual", step(FOLLOW, (60, 3100), False, st(mode="hs"), 58, 3050), (MANUAL, None, None))
check("scene chosen -> manual", step(FOLLOW_TEMP, (25, 3050), False, st(mode="effect"), 58, 3050), (MANUAL, None, None))
check("manual stays manual", step(MANUAL, None, False, st(bri=60, ct=3100), 58, 3050), (MANUAL, None, None))
check("manual, quick off/on seen by event -> follow", step(MANUAL, None, True, st(bri=60, ct=3100), 58, 3050), (FOLLOW, B(58, 3050), (58, 3050)))
check("temp-only, quick off/on -> full follow", step(FOLLOW_TEMP, (25, 3050), True, st(bri=25, ct=3050), 58, 3050), (FOLLOW, B(58, 3050), (58, 3050)))
check("program start, white light on -> follow", step(None, None, False, st(bri=100, ct=3003), 58, 3050), (FOLLOW, B(58, 3050), (58, 3050)))
check("program start, scene running -> manual", step(None, None, False, st(mode="effect"), 58, 3050), (MANUAL, None, None))
print("all transitions pass")
