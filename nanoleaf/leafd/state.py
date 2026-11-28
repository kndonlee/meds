"""The per-controller state machine. Pure: no I/O, exercised by test_state.py.

  OFF          light is off. Nothing is written; leafd never turns a light on by itself.
  FOLLOW       brightness and colour temperature both follow the sun.
  FOLLOW_TEMP  brightness was changed by hand: it is kept, colour temperature keeps following.
  MANUAL       a different white, a colour or a scene was chosen: hands off.

Turning the light off and on again always returns to FOLLOW (so does the panel's "Follow sun").
"""

OFF, FOLLOW, FOLLOW_TEMP, MANUAL = "OFF", "FOLLOW", "FOLLOW_TEMP", "MANUAL"
BRI_TOL, CT_TOL = 2, 60   # how far a reading may sit from what we wrote before it counts as a hand change


def step(mode, last, saw_off, s, bri, ct):
    """Takes the previous mode, what we last wrote (brightness, ct) or None, whether an off
    happened since last time, the controller's /state and the sun's target.
    Returns (new mode, body to PUT or None, new last)."""
    if not s["on"]["value"]:
        return OFF, None, None
    if saw_off or mode == OFF:
        mode, last = FOLLOW, None                      # (re)started: take full control
    elif mode is None:                                  # leafd just started, light already on
        mode = FOLLOW if s["colorMode"] == "ct" else MANUAL
    if mode == MANUAL:
        return MANUAL, None, None
    if last is not None:
        if s["colorMode"] != "ct" or abs(s["ct"]["value"] - last[1]) > CT_TOL:
            return MANUAL, None, None                   # scene, colour or another white chosen
        if mode == FOLLOW and abs(s["brightness"]["value"] - last[0]) > BRI_TOL:
            mode = FOLLOW_TEMP                          # dimmed by hand: keep their brightness
    if mode == FOLLOW:
        want = (bri, ct)
        body = {"brightness": {"value": bri}, "ct": {"value": ct}}
    else:
        want = (s["brightness"]["value"], ct)
        body = {"ct": {"value": ct}}
    if last is not None and want[1] == last[1] and (mode == FOLLOW_TEMP or want[0] == last[0]):
        return mode, None, want                         # already there
    return mode, body, want
