# Corpseplicator

A bucket-brigade flanger and doubler for Akai MPC standalone. By Corpsesoniq.

Two pedals in one box, and the only thing that changes between them is how long the delay
line is.

```
in -> [ anti-alias ] -> BBD line (512 or 4096 stages) -> [ charge loss ] -> [ reconstruct ] -> mix
                 ^                                                   |
                 '------------------ regen (saturated) --------------'
```

## The idea

A bucket-brigade chip is a row of capacitors passing a charge down the line, one hop per
clock tick. Its delay is not a number you set — it falls out of the stage count and the
clock speed:

```
delay = stages / (2 x clock)
```

Sweeping a BBD means sweeping its clock, and everything else moves with it. That is the
whole character of the thing, and it is why this is modelled as a chip rather than as a
delay with a modulated read head:

- **The filters move.** The anti-alias filter in front and the reconstruction filter behind
  both sit just under the clock, so the sound gets darker as the delay gets longer. A digital
  delay keeps its bandwidth across the sweep; this does not.
- **The line loses its own top end.** Each hop leaks a little charge, and over N stages that
  compounds into a lowpass that depends on the stage count. 512 stages is nearly clean;
  4096 is noticeably softer. Nothing sets that — it falls out of the same formula.
- **The line hisses.** The noise floor scales with the square root of the stage count,
  because it accumulates per hop.

FLANGER runs 512 stages, 0.18 to 8.7 ms, which is the range where the comb notches land in
the audible band and you hear jet. DOUBLER runs 4096 stages, 18 to 58 ms, which is past the
comb and into a second voice that is slightly late and slightly out of tune. Same engine,
same knobs, one rocker.

## Controls

| Control | What it does |
|---|---|
| Width | Depth of the sweep. At zero the delay sits still at MANUAL |
| Speed | 0.04 to 10 Hz, logarithmic — most of the knob is in the slow half |
| Manual | Where the sweep sits when WIDTH is down, and its centre when it is up |
| Regen | Feedback. Saturated inside the loop, so it thickens before it screams |
| Mix | Dry to wet. Flanging wants the middle; doubling wants less |
| Output | Level. On a Q-Link, with its value in the MPC's own popup |
| Doubler | 512 stages to 4096 — flanger to doubler |
| Invert | Flips the wet polarity. Hollow instead of jet; the through-zero sound |
| Footswitch | Bypass |

Regen is scaled down in DOUBLER mode. The same feedback that sits still on an 8 ms line
runs away on a 58 ms one, and letting it would have made half the knob unusable.

## The lamp

The jewel between the rockers is driven by the plugin and pulses with the LFO, so the sweep
rate is visible without reading the knob. It goes dark on bypass, which makes it the on light
too — the switch cap looks near enough the same either way, as it does on the hardware.

## What was measured

Offline, against the host simulator, because the physics above is only worth anything if the
output matches it:

- **Comb spacing.** The first notch should land at 1/(2 x delay). At the default manual
  setting that predicts 532 Hz; autocorrelating the spectral ripple measures **538 Hz**.
- **Brightness between modes.** Time-aligned to each mode's own delay so the dry and wet
  bursts actually overlap, the doubler comes out **4.0 dB** darker at 12 kHz than the
  flanger. That gap is entirely the stage count — nothing in the code sets it.

That second figure found a real bug. At 512 stages the charge-loss corner computes to
44.8 kHz, above Nyquist, and clamping it to Nyquist turns "no filter" into a pole that still
costs 2.3 dB at 12 kHz. The flanger was being darkened by almost as much as the stage count
was supposed to darken the doubler. It is bypassed now rather than clamped, and the gap went
from 2.6 dB to 4.0.

## How it is built

**The line.** Catmull-Rom cubic interpolation on the read, which matters because the sweep
is continuous and linear interpolation puts its own lowpass on the signal that moves with the
delay — exactly the artefact being modelled, arriving for the wrong reason.

**Denormals.** Every ringing state is flushed. On ARM a denormal multiply costs far more than
a normal one, and a feedback loop decaying to silence is where they breed.

**The sweep.** Set once per block and smoothed, rather than per sample. The clock-dependent
filters are recomputed with it, which is the expensive part and does not need audio rate.

## Which download to take

The release page carries three zips, and which one you want depends on how you install.

| Zip | For |
|---|---|
| `corpseplicator-X.Y.Z-mpc.zip` | **Hand-copying on MPC OS 3.10.1 or later.** Unpacks straight to `Corpsesoniq - VST - Corpseplicator/`. Copy that folder into `VST2 Plugins` at the root of a drive, with Preferences > Enhancements > External Plugin Support on. Holds both the 32- and 64-bit builds, so it works on either generation. |
| `Corpseplicator-X.Y.Z-mpc-armv7.zip` | **Gen1 devices** (Force, MPC Live / Live II, One, X, Key 61) via `install.sh` over SSH, or an installer such as the Plugin Manager. |
| `Corpseplicator-X.Y.Z-mpc-aarch64.zip` | **Gen2 devices**, same way. |

The two per-CPU zips are installer packages, not drop-in folders: the folder the MPC reads is
one level down, at `portable/Corpsesoniq - VST - Corpseplicator/`. Copying the top-level
folder into `VST2 Plugins` will not work - it has no `plugin.json` at its root, so the MPC
scans it and finds nothing. Hand-copying is easier from the first zip.

## Building it yourself

The plugin needs Akai's MPC Plugin Builder SDK. Drop `src/` into a plugin folder, build with
the SDK's `tools/build.py`, then `skin-src/make_skin.py` regenerates `skins/` from `art/`.

## Licence

MIT, see LICENSE. The artwork is Eric's own — `skin-src/art/ASSET-NOTES.txt` says where each
file came from. No third-party code is in this project at all.
