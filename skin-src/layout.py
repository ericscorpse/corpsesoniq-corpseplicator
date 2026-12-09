# Where everything sits on the Corpseplicator panel.
#
# The plate is a blank blue rectangle inside a dark enclosure, measured off the artwork rather
# than estimated: the blue runs x 198..1083, y 40..592, so 886 x 553 centred on (640, 316).
# Every caption on it is baked at build time, because the plate arrives with none.
#
# Five knobs, two rockers and a stomp, which is the hardware's own control set: Width, Speed,
# Manual, Regen and Mix; Doubler and Invert; bypass.

W, H = 1280, 628
PLATE = (198, 40, 886, 553)
PLATE_CX = 640

# ---- the knobs -------------------------------------------------------------------------
# Native 128, five across at a 170 pitch: 236..1044, which leaves ~38 px of plate either side.
# The MPC never rescales a film strip, so these bounds have to equal the frame exactly.
KNOB = 128
KNOB_FRAMES = 101
KNOB_SWEEP = 280.0          # degrees, swept clockwise from the art's rest position
KNOB_Y = 170
KNOB_PITCH = 170

KNOBS = (("Width", "WIDTH"), ("Speed", "SPEED"), ("Manual", "MANUAL"),
         ("Regen", "REGEN"), ("Mix", "MIX"))

# ---- the rockers -----------------------------------------------------------------------
# Native 84x64, lined up under the second and fourth knobs rather than floating between them.
KEY_W, KEY_H = 84, 64
KEY_Y = 278
KEYS = (("Mode", "DOUBLER", 470), ("Invert", "INVERT", 810))

# ---- the lamps -------------------------------------------------------------------------
# Three jewels in a row. The middle one is driven by the plugin and pulses with the sweep;
# it goes dark when the pedal is bypassed, so it is the on light as well - the switch itself
# looks near enough identical either way, which is true of the hardware too.
LAMP = 34
LAMP_Y = 400
LAMP_FRAMES = 33            # matches the Lamp parameter's 0..32
LAMPS = (("Mode", 470, 2), ("Lamp", 640, LAMP_FRAMES), ("Invert", 810, 2))

# ---- the stomp -------------------------------------------------------------------------
# The art is 65 px and gets scaled up at build time. It is smooth brushed metal with no fine
# detail to lose, so it survives it; and it arrives as JPEG with an opaque surround, so it is
# cut to a circle or it sits on the plate as a black square.
STOMP = 110
STOMP_Y = 450

TITLE_Y = 46
LABEL_DY = 6

# Caption centres. The factory plate carries Eric's own baked captions, so these sit where
# his do: each nameplate has to cover the lettering underneath it, not sit beside it.
CAP_KNOB_CY = 255
CAP_KEY_CY = 368
CAP_KEY_MIN_W = 196


def components():
    """Every widget on the tab, as (kind, parameter, x, y, w, h)."""
    c = []
    x0 = PLATE_CX - 2 * KNOB_PITCH
    for i, (p, _cap) in enumerate(KNOBS):
        c.append(("knob", p, x0 + i * KNOB_PITCH - KNOB // 2, KNOB_Y - KNOB // 2, KNOB, KNOB))
    for p, _cap, cx in KEYS:
        c.append(("key", p, cx - KEY_W // 2, KEY_Y, KEY_W, KEY_H))
    for p, cx, frames in LAMPS:
        c.append(("lamp2" if frames == 2 else "lamp", p,
                  cx - LAMP // 2, LAMP_Y - LAMP // 2, LAMP, LAMP))
    c.append(("stomp", "Pedal", PLATE_CX - STOMP // 2, STOMP_Y, STOMP, STOMP))
    return c


def knob_x(i):
    return PLATE_CX - 2 * KNOB_PITCH + i * KNOB_PITCH


def _rect(xs, ys, w, h, pad=12):
    x0, x1 = min(xs), max(xs) + w
    y0, y1 = min(ys), max(ys) + h
    return (x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad)


TABS = [{
    "name": "FLANGE",
    "fn": 0,
    "banks": [
        # The four sweep controls, which is what you reach for while playing.
        (_rect([knob_x(i) - KNOB // 2 for i in range(4)], [KNOB_Y - KNOB // 2], KNOB, KNOB),
         ["Width", "Speed", "Manual", "Regen"]),
        # Mix, and the output trim that has no knob of its own - the hardware has five and so
        # does this, so Output lives on a Q-Link and shows its value in the MPC's own popup.
        (_rect([knob_x(4) - KNOB // 2], [KNOB_Y - KNOB // 2], KNOB, KNOB),
         ["Mix", "Output", None, None]),
        # The switches.
        (_rect([cx - KEY_W // 2 for _p, _c, cx in KEYS] + [PLATE_CX - STOMP // 2],
               [KEY_Y, STOMP_Y], KEY_W, STOMP),
         ["Mode", "Invert", "Pedal", None]),
    ],
}]

FOCUSABLE = tuple([p for p, _c in KNOBS] + [p for p, _c, _x in KEYS] + ["Pedal"])
