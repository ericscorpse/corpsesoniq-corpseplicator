#!/usr/bin/env python3
"""Builds Corpseplicator's MPC skin: skins/TUI.json, skins/Q-Links.json and every PNG.

The plate, the knob, the two rocker states and the stomp are Eric's, generated with Gemini.
The film strips are made from them here: the knob by rotating the single source image, the
rocker by stacking its two states, the stomp by cutting its JPEG to a circle and scaling it
up. The lamps are drawn from scratch, and so is every caption - the plate arrives blank.

The JSON machinery is the same as the Corpsecoil and EPS16 Plus skins', which is the part
worth recycling: custom component definitions, the data block that is fatal to omit, the knob
overlay copied verbatim from a skin known to load on hardware, and a bounds check that catches
a frame-size mismatch before it reaches the device.
"""

import json
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import layout

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, "art")
OUT = os.path.join(os.path.dirname(HERE), "skins")

W, H = layout.W, layout.H
P = json.load(open(os.path.join(os.path.dirname(HERE), "build", "params.json")))
if isinstance(P, dict):
    P = P.get("params", P)
BYNAME = {p["name"]: p for p in P}

SS = 4
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# Silkscreen white on the blue plate, and the red of the jewels.
SILK = (233, 238, 244)
INK = (8, 16, 28)
JEWEL = (236, 46, 38)
JEWEL_DIM = (46, 14, 13)


def idx(name):
    if name not in BYNAME:
        raise SystemExit("layout names a parameter the plugin does not have: %r" % name)
    return BYNAME[name]["index"]


def steps(name):
    p = BYNAME.get(name)
    ch = p.get("choices") if p else None
    return list(ch) if ch else None


# ------------------------------------------------------------------ JSON machinery
def obj(*pairs):
    return dict(pairs)


def bounds(rect, focus="No", show="Show", when="Always"):
    return obj(("version", 1), ("acceptsHWFocus", focus), ("showWhenDataModelInvalid", show),
               ("whenVisible", when), ("boundsType", "Absolute"),
               ("bounds", "%d %d %d %d" % tuple(int(v) for v in rect)))


def entry(name, typ, data, rect, focus="No", when="Always"):
    return obj(("version", 2),
               ("componentData", obj(("version", 1), ("name", name), ("type", typ), ("data", data))),
               ("handle remapping", obj(("version", 1), ("map", []))),
               ("bounds", bounds(rect, focus, "Show", when)))


def action(on, handler, extra=""):
    return obj(("version", 1), ("onAction", on), ("handler", handler),
               ("handleName", "Data"), ("additionalData", extra))


def focus_entry(w, h):
    # Outline only. A translucent fill reads as a control being held down.
    return entry("focus", "Focus",
                 obj(("version", 1), ("backgroundColour", "00000000"), ("outlineColour", "ffd04030"),
                     ("backgroundInset", 2.0), ("outlineThickness", 2.0)),
                 (0, 0, w, h), when="WhenFocussed")


def component(actions, children, colour="0"):
    return obj(("version", 2), ("actions", actions),
               ("backgroundData", obj(("version", 1),
                                      ("focussed", obj(("version", 1), ("colour", colour), ("image", ""))),
                                      ("unfocussed", obj(("version", 1), ("colour", colour), ("image", ""))))),
               ("ignoreMousePresses", False), ("disableCoarseDataWheel", False),
               ("componentsData", children))


DEFS = {}


def use(name, make):
    if name not in DEFS:
        DEFS[name] = make()
    return name


def slot(param, comp, rect, focus="Yes"):
    """An instance of a custom component, bound to one parameter.

    The data block is the part that is easy to leave out and fatal to leave out: without it
    the whole TUI.json fails to parse and the plugin opens to a blank screen."""
    return obj(("version", 2),
               ("componentData", obj(("version", 1), ("name", param), ("type", comp),
                                     ("data", obj(("version", 1), ("handleName", "Data"))))),
               ("handle remapping", obj(("version", 1),
                                        ("map", [obj(("key", "Data"),
                                                     ("value", "Parameter %d" % idx(param)))]))),
               ("bounds", bounds(rect, focus)))


def strip_entry(param, image, frames, rect):
    """A film strip stepped by a parameter, with no input of its own - a readout, not a
    control. Used for everything inside the OLED."""
    return entry("s", "Image",
                 obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"),
                     ("image", image), ("numFrames", frames),
                     ("handleName", "Parameter %d" % idx(param))),
                 rect)


# ------------------------------------------------------------------ the control kinds
def knob_comp(size):
    return use("knob_%d" % size, lambda: component(
        [action("Mouse Down", "Q-Link"),
         action("Double Click", "Show Overlay", "knob overlay")],
        [focus_entry(size, size),
         entry("k", "Knob", obj(("version", 2), ("knobType", "FilmStrip"),
                                ("filmStrip", "knob.png"), ("numFrames", layout.KNOB_FRAMES),
                                ("invert", False), ("handleName", "Data")),
               (0, 0, size, size))]))


def stomp_comp(w, h):
    """The footswitch. A button group of one flips the parameter between its ends, which is
    what a latching stomp does."""
    return use("stomp_%dx%d" % (w, h), lambda: component(
        [action("Mouse Down", "Q-Link")],
        [focus_entry(w, h),
         entry("cap", "Image",
               obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"),
                   ("image", "stomp.png"), ("numFrames", 2), ("handleName", "Data")),
               (0, 0, w, h)),
         entry("hit", "Button",
               obj(("version", 2), ("onImage", "clear_%dx%d.png" % (w, h)),
                   ("offImage", "clear_%dx%d.png" % (w, h)),
                   ("buttonId", 1), ("numButtonsInGroup", 1), ("handleName", "Data"),
                   ("gestureBehaviour", "Instant")),
               (0, 0, w, h))]))


def key_comp(w, h):
    """A rocker switch. A button group of one flips the parameter between its ends, which is
    what a two-position switch does; a group of two would set rather than toggle."""
    return use("key_%dx%d" % (w, h), lambda: component(
        [action("Mouse Down", "Q-Link")],
        [focus_entry(w, h),
         entry("rocker", "Image",
               obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"),
                   ("image", "key.png"), ("numFrames", 2), ("handleName", "Data")),
               (0, 0, w, h)),
         entry("hit", "Button",
               obj(("version", 2), ("onImage", "clear_%dx%d.png" % (w, h)),
                   ("offImage", "clear_%dx%d.png" % (w, h)),
                   ("buttonId", 1), ("numButtonsInGroup", 1), ("handleName", "Data"),
                   ("gestureBehaviour", "Instant")),
               (0, 0, w, h))]))


# The knob overlay, copied verbatim from a skin known to load on hardware. It is a raw string
# and not a dict for one reason: the data block carries the key "version" twice, adjacent and
# first, and json.dumps cannot write a duplicate key. The firmware reads these positionally -
# scattering the two versions and omitting "actions" is what made Corpsecoil 1.2.0 open to a
# blank screen, because a definition the parser rejects takes the whole TUI.json down with it.
KNOB_OVERLAY = (
    '{"version": 2, "actions": [], "backgroundData": {"version": 1, "focussed": {"version": 1,'
    ' "colour": "0", "image": ""}, "unfocussed": {"version": 1, "colour": "0", "image": ""}},'
    ' "ignoreMousePresses": true, "disableCoarseDataWheel": false, "componentsData":'
    ' [{"version": 2, "componentData": {"version": 1, "name": "overlay", "type":'
    ' "KnobOverlay", "data": {"version": 2, "version": 1, "actions": [{"version": 1,'
    ' "onAction": "Focus Lost", "handler": "Focus Lost", "handleName": "Focus Lost",'
    ' "additionalData": ""}], "overlayType": "Knob With Header", "scaleType": "Linear",'
    ' "polarityType": "Unipolar", "showMinusSign": true, "handleName": "Data"}}, "handle'
    ' remapping": {"version": 1, "map": []}, "bounds": {"version": 1, "acceptsHWFocus": "Yes",'
    ' "showWhenDataModelInvalid": "Show", "whenVisible": "Always", "boundsType": "Absolute",'
    ' "bounds": "0 0 1280 800"}}]}'
)

CLEARS = {}


def tab_entries(tab):
    out = [entry("bg", "Image",
                 obj(("version", 2), ("imageType", "Regular"), ("colour", "0"),
                     ("image", "bg.png")),
                 (0, 0, W, H))]
    for kind, p, x, y, w, h in layout.components():
        if kind == "knob":
            out.append(slot(p, knob_comp(w), (x, y, w, h)))
        elif kind == "key":
            CLEARS[(w, h)] = True
            out.append(slot(p, key_comp(w, h), (x, y, w, h)))
        elif kind == "lamp":
            out.append(strip_entry(p, "lamp.png", layout.LAMP_FRAMES, (x, y, w, h)))
        elif kind == "lamp2":
            out.append(strip_entry(p, "lamp2.png", 2, (x, y, w, h)))
        elif kind == "stomp":
            CLEARS[(w, h)] = True
            out.append(slot(p, stomp_comp(w, h), (x, y, w, h)))
        else:
            raise SystemExit("unknown control kind %r" % kind)
    return out


def write_tui():
    tabs = []
    for tab in layout.TABS:
        root = component([], tab_entries(tab), colour="ff0d0a09")
        tabs.append(obj(("version", 1), ("tabName", tab["name"]), ("fnKeyIndex", tab["fn"]),
                        ("fnKeySubIndex", 0), ("componentDefinition", root),
                        ("qlinkBoundsData", ["%d %d %d %d" % r for r, _ in tab["banks"]])))
    defs = [obj(("key", k), ("value", v)) for k, v in DEFS.items()]
    defs += [obj(("key", "knob overlay"), ("value", "@@KNOB@@"))]
    repl = []
    for p in P:
        st = steps(p["name"])
        if st:
            repl.append(obj(("key", "Parameter %d" % p["index"]), ("value", st)))
    page = obj(("pageData", obj(("version", 1),
                                ("componentDefinitions", obj(("version", 2), ("importFiles", []),
                                                             ("localComponentDefinitions", defs))),
                                ("replacementStrings", repl),
                                ("info", obj(("version", 1), ("type", "CompleteDescription"))),
                                ("tabs", tabs))))
    s = json.dumps(page, indent=1)
    assert s.count('"@@KNOB@@"') == 1
    s = s.replace('"@@KNOB@@"', KNOB_OVERLAY)
    open(os.path.join(OUT, "TUI.json"), "w").write(s + "\n")


def write_qlinks():
    """Sixteen knobs as four groups of four; the MPC highlights the group whose control you
    last touched. A slot left at -1 is a knob that does nothing."""
    maps = []
    for tab in layout.TABS:
        q = {n: -1 for n in range(1, 17)}
        for col, (_, names) in enumerate(tab["banks"]):
            for r, name in enumerate(names):
                if name:
                    q[13 + col - 4 * r] = idx(name)
        maps.append(obj(("Tab", tab["fn"] + 1), ("SubTab", 1), ("Bank Direction", "Column"),
                        ("Q-Links", obj(*[("Q-Link %d" % n, q[n]) for n in range(1, 17)]))))
    prog = [n for _, names in layout.TABS[0]["banks"] for n in names if n]
    pq = {n: -1 for n in range(1, 17)}
    for i, name in enumerate(prog[:16]):
        pq[13 + (i // 4) - 4 * (i % 4)] = idx(name)
    doc = obj(("version", 4), ("info", obj(("version", 1), ("type", "CompleteDescription"))),
              ("Screen Mode Q-Links", obj(("version", 4), ("map", maps))),
              ("Program Mode Q-Links", obj(*[("Q-Link %d" % n, pq[n]) for n in range(1, 17)])))
    json.dump(doc, open(os.path.join(OUT, "Q-Links.json"), "w"), indent=1)


# ------------------------------------------------------------------ the images
def knob_strip(path):
    """The knob is one 128 px image with its pointer already at the rest position, so the strip
    is that image rotated clockwise across the sweep. Rotating the whole knob rather than just
    the pointer is correct here: a real knob's whole body turns, and only the lighting stays
    put. The surround is transparent, so nothing is clipped at the corners."""
    src = Image.open(os.path.join(ART, "knob.png")).convert("RGBA")
    size = src.width
    big = src.resize((size * 2, size * 2), Image.LANCZOS)
    n = layout.KNOB_FRAMES
    strip = Image.new("RGBA", (size, size * n), (0, 0, 0, 0))
    for f in range(n):
        deg = layout.KNOB_SWEEP * (f / (n - 1.0))
        fr = big.rotate(-deg, resample=Image.BICUBIC, center=(size, size))
        strip.paste(fr.resize((size, size), Image.LANCZOS), (0, f * size))
    strip.save(path)


def key_strip(path):
    """Frame 0 is off, frame 1 is on, which is the order the parameter uses."""
    off = Image.open(os.path.join(ART, "button_off.png")).convert("RGBA")
    on = Image.open(os.path.join(ART, "button_on.png")).convert("RGBA")
    if off.size != on.size:
        raise SystemExit("button states differ in size: %s vs %s" % (off.size, on.size))
    w, h = off.size
    strip = Image.new("RGBA", (w, h * 2), (0, 0, 0, 0))
    strip.paste(off, (0, 0)); strip.paste(on, (0, h))
    strip.save(path)


def lamp_strip(path, size, frames, floor=0.0, gamma=1.0):
    """A red jewel, dark to lit across the strip. Two frames for an indicator that is simply
    on or off; the full set for the sweep lamp, which rides the LFO.

    The sweep lamp gets a floor. Its LFO is a 0..1 triangle, so a linear strip puts it at
    half brightness on average while the two indicators beside it sit static at full - and
    next to them it reads as a fault rather than as movement. Frame 0 stays fully dark,
    because that frame is bypass and the lamp doubles as the on light; everything above it
    starts solidly lit and brightens from there. A real LED pulsing this fast does not go
    out between peaks either."""
    ss = 4
    strip = Image.new("RGBA", (size, size * frames), (0, 0, 0, 0))
    for f in range(frames):
        if frames < 2 or f == 0:
            t = 0.0
        else:
            u = (f - 1) / (frames - 2.0) if frames > 2 else 1.0
            t = floor + (1.0 - floor) * (u ** gamma)
        im = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        r = size * ss / 2.0
        # A dark bezel, so the jewel sits in the plate rather than on it.
        d.ellipse([0, 0, size * ss - 1, size * ss - 1], fill=(18, 20, 26, 255))
        d.ellipse([ss * 2, ss * 2, size * ss - ss * 2, size * ss - ss * 2],
                  fill=(10, 12, 16, 255))
        body = tuple(int(JEWEL_DIM[k] + (JEWEL[k] - JEWEL_DIM[k]) * t) for k in range(3))
        d.ellipse([ss * 3, ss * 3, size * ss - ss * 3, size * ss - ss * 3], fill=body + (255,))
        if t > 0.02:
            # The glow only exists when it is lit, which is what sells an LED.
            gl = Image.new("RGBA", im.size, (0, 0, 0, 0))
            gd = ImageDraw.Draw(gl)
            gd.ellipse([ss * 2, ss * 2, size * ss - ss * 2, size * ss - ss * 2],
                       fill=JEWEL + (int(150 * t),))
            im = Image.alpha_composite(im, gl.filter(ImageFilter.GaussianBlur(ss * 2.5)))
            d = ImageDraw.Draw(im)
        # A highlight off the top left of the dome.
        d.ellipse([r * 0.55, r * 0.45, r * 1.05, r * 0.95],
                  fill=(255, 220, 215, int(40 + 150 * t)))
        strip.paste(im.resize((size, size), Image.LANCZOS), (0, f * size))
    strip.save(path)


def stomp_strip(path, size):
    """The footswitch, from its two JPEGs.

    They arrive opaque and square, so each is cut to a circle - dropped straight onto the
    plate the corners would read as a black box around the switch. Scaled up from 65 px,
    which it survives because it is smooth metal with no fine detail to lose."""
    frames = []
    for name in ("stomp_off.jpg", "stomp_on.jpg"):
        src = Image.open(os.path.join(ART, name)).convert("RGBA")
        big = src.resize((size, size), Image.LANCZOS)
        mask = Image.new("L", (size * 4, size * 4), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, size * 4 - 1, size * 4 - 1], fill=255)
        big.putalpha(mask.resize((size, size), Image.LANCZOS))
        frames.append(big)
    strip = Image.new("RGBA", (size, size * 2), (0, 0, 0, 0))
    for i, fr in enumerate(frames):
        strip.paste(fr, (0, i * size))
    strip.save(path)


def clear_png(path, w, h):
    Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(path)


def background():
    """Eric's plate, used exactly as it arrives. The captions and the title are his own and
    are already on it, so nothing is drawn here."""
    plate = Image.open(os.path.join(ART, "plate_factory.png")).convert("RGBA")
    if plate.size != (W, H):
        raise SystemExit("plate is %dx%d, the screen is %dx%d"
                         % (plate.width, plate.height, W, H))
    return plate


def check_bounds():
    """Every film strip entry's bounds must equal its frame size. The firmware does not
    rescale, so a mismatch puts the picture somewhere other than where it was meant to go."""
    frames = {"knob": ("knob.png", layout.KNOB_FRAMES), "key": ("key.png", 2),
              "lamp": ("lamp.png", layout.LAMP_FRAMES), "lamp2": ("lamp2.png", 2),
              "stomp": ("stomp.png", 2)}
    bad = []
    px, py, pw, ph = layout.PLATE
    for kind, p, x, y, w, h in layout.components():
        name, n = frames[kind]
        im = Image.open(os.path.join(OUT, name))
        if (im.width, im.height // n) != (w, h):
            bad.append("%s frame %dx%d but %s bounds %dx%d"
                       % (name, im.width, im.height // n, p, w, h))
        if x < 0 or y < 0 or x + w > W or y + h > H:
            bad.append("%s %s runs off the screen" % (kind, p))
        # Everything belongs on the plate. A control half on the enclosure rim is exactly the
        # sort of thing a preview makes look deliberate.
        if x < px or y < py or x + w > px + pw or y + h > py + ph:
            bad.append("%s %s is off the plate" % (kind, p))
    bg = Image.open(os.path.join(OUT, "bg.png"))
    if bg.size != (W, H):
        bad.append("background is %dx%d, the screen is %dx%d" % (bg.width, bg.height, W, H))
    if bad:
        raise SystemExit("bounds check failed:\n  " + "\n  ".join(dict.fromkeys(bad)))


def main():
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        if f.endswith(".png"):
            os.remove(os.path.join(OUT, f))

    background().save(os.path.join(OUT, "bg.png"))
    knob_strip(os.path.join(OUT, "knob.png"))
    key_strip(os.path.join(OUT, "key.png"))
    lamp_strip(os.path.join(OUT, "lamp.png"), layout.LAMP, layout.LAMP_FRAMES,
               floor=0.58, gamma=0.65)
    lamp_strip(os.path.join(OUT, "lamp2.png"), layout.LAMP, 2)
    stomp_strip(os.path.join(OUT, "stomp.png"), layout.STOMP)

    write_tui()
    for (w, h) in sorted(CLEARS):
        clear_png(os.path.join(OUT, "clear_%dx%d.png" % (w, h)), w, h)
    write_qlinks()
    check_bounds()

    n = len([f for f in os.listdir(OUT) if f.endswith(".png")])
    size = sum(os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT))
    print("skin written: %d images, %.1f MB, %d components"
          % (n, size / 1e6, len(layout.components()) + 1))


if __name__ == "__main__":
    main()
