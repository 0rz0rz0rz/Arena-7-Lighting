#!/usr/bin/env python3
"""Screen sampler for Arena ambient lighting.

Captures the screen (wlcapture.py; grim where that is not possible) and reports the WEIGHTED MEDIAN
COLOR of the LEFT and RIGHT screen halves (left = columns [0, width//2),
right = columns [width//2, width); on odd widths the left half keeps
width//2 columns and the right half the remainder), smoothed across calls
with an exponential moving average.

No bar/border recognition: every column of a half participates. Within a
half, each column's weight runs from the screen center (t=0) to the screen
edge (t=1), piecewise linear through (0, WEIGHT_MID), (PEAK_POS,
WEIGHT_PEAK) and (1.0, WEIGHT_EDGE): 10% at the center, rising to full
weight 10% in from the edge, then dropping again to 10% AT the edge - the
edge is not the maximum. A thin bright sliver at the screen edge carries
the lowest weights and cannot hijack a dark screen: the weighted median
follows the majority of weighted pixels in each half.

Glow lift (unconditional): a dim raw median is scaled - one factor for all
three channels, so the hue is kept - before the EMA, so a dim scene still
lights the half. From GLOW_KNEE up its brightest channel reaches
GLOW_MIN_MAX; below that the lift fades out evenly down to black, so dark
video does not flicker between "black" and "dim scene".

Vividness (optional, 0..1, default 0 = off): the accent color - the average
of the colorful pixels - is blended into the median by how much of it there
is, then the color is made stronger without changing its hue or brightness.
Everything moves gradually with the picture, so it adds no jumps.

Usage:
  sampler.py --once       capture once, print "left R,G,B" / "right R,G,B"
  sampler.py --selftest   no screen: synthetic buffers, expect PASS

API (used by ambient.py):
  Screen().sample(state, timeout) -> ((R,G,B), (R,G,B)): capture + sample
  sample_pair(rgb_bytes, width, height, state) -> ((R,G,B), (R,G,B))
  state: dict with optional "alpha" (EMA factor, default 0.3), optional
  "vivid" (vividness) and internal
  "prev_left"/"prev_right" keys carrying the previous float colors.
"""

import collections
import functools
import os
import subprocess
import sys
import time

import wlcapture

GRIM_TIMEOUT_S = 2.0
# After direct capture failed (another monitor, compositor restart, ...) use
# grim for this long before trying it again.
DIRECT_RETRY_S = 10.0

try:
    import numpy as np
except ImportError:  # stdlib fallback if numpy ever goes missing
    np = None

# Weight profile per half-screen half: t = fraction of the half running
# from the screen center (t=0) towards the screen edge (t=1), piecewise
# linear through (0, WEIGHT_MID), (PEAK_POS, WEIGHT_PEAK), (1.0,
# WEIGHT_EDGE). WHY these numbers: the user asked for a peak near the edge
# - full weight 10% in from the edge, dropping again over the last 10% -
# so the edge itself is not the maximum (confirmed 2026-12-23).
WEIGHT_MID = 0.1
WEIGHT_PEAK = 1.0
PEAK_POS = 0.9
WEIGHT_EDGE = 0.1

# Glow lift: a raw median with GLOW_KNEE <= max channel < GLOW_MIN_MAX is scaled
# up to GLOW_MIN_MAX (one factor, hue kept) so a medium-dark scene still lights
# the half. Below the knee the factor stays constant, so the light falls evenly
# to black: lifting everything above 0 to 90 made near-black video flicker.
GLOW_MIN_MAX = 90
GLOW_KNEE = 30

# About this many evenly spaced rows are read, whatever the resolution. WHY: a
# median does not get better with more rows, only slower (2560x1440: every 4th
# row 12 ms, every 8th 6 ms, same colors, 2026-12-27). The numpy path keeps all
# columns - the per-column profile weight is the signal.
SAMPLE_ROWS = 180
# The plain-Python path (the AppImage has no numpy) reads fewer pixels and
# rounds the column weights to this many steps, so C code does the counting.
STD_ROWS = 90
STD_COLS = 160
STD_WEIGHT_STEPS = 20

# Vividness. An average over few pixels is exact enough (numpy / plain Python).
ACCENT_ROWS, ACCENT_COLS = 90, 320
STD_ACCENT_ROWS, STD_ACCENT_COLS = 45, 80
# Share of colorful pixels (weighted by colorfulness squared) at which the
# accent counts half; a few percent of the screen in a strong color exceed it.
ACCENT_HALF_SHARE = 0.01
# At full vividness, differences between the channels grow up to 1 + this.
VIVID_GAIN = 1.5


def _profile_weight(t):
    """Piecewise-linear weight at position t within a half: t = 0 at the
    screen center, t = 1 at the screen edge. Returns WEIGHT_MID at t=0,
    WEIGHT_PEAK at t=PEAK_POS and WEIGHT_EDGE at t=1."""
    if t <= PEAK_POS:
        return WEIGHT_MID + (WEIGHT_PEAK - WEIGHT_MID) * (t / PEAK_POS)
    return WEIGHT_PEAK + (WEIGHT_EDGE - WEIGHT_PEAK) * ((t - PEAK_POS) / (1.0 - PEAK_POS))


def _col_t(n, side):
    """Per-column t (fraction from the screen center to the edge) for the
    n columns of a half, in screen order (left to right).

    Left half: the screen edge is its FIRST column, so t runs 1 -> 0 across
    the half; right half: t runs 0 -> 1. `side` must be passed in, not
    inferred from x0. n == 1 is degenerate (the column sits at both the
    center boundary and the edge): t = 0 there, which also keeps the
    division by (n - 1) safe."""
    if n <= 0:
        return []
    if n == 1:
        return [0.0]
    if side == "left":
        return [(n - 1 - i) / (n - 1) for i in range(n)]
    return [i / (n - 1) for i in range(n)]


def _glow_lift(out):
    """Lift a dim raw median (see GLOW_MIN_MAX). All three channels share one
    factor, so the hue is kept. Continuous: 0 -> 0, knee and above -> 90."""
    m = max(out)
    if 0.0 < m < GLOW_MIN_MAX:
        s = GLOW_MIN_MAX / max(m, GLOW_KNEE)
        return [c * s for c in out]
    return out


@functools.lru_cache(maxsize=8)
def _accent_grid(n, height, side, rows, cols):
    """(row step, column step, column weights) of the pixels _accent reads."""
    step = max(1, n // cols)
    return max(1, height // rows), step, [_profile_weight(t) for t in _col_t(n, side)][::step]


def _accent(pixels, arr, width, height, x0, x1, side, bpp, rgb):
    """(color, share) of the colorful pixels of a half: their average, each
    counted by colorfulness squared and column weight, and the share of the
    whole half they make up that way (0 = all grey)."""
    n = x1 - x0
    if n <= 0:
        return [0.0, 0.0, 0.0], 0.0
    if arr is not None:
        row_step, col_step, columns = _accent_grid(n, height, side, ACCENT_ROWS, ACCENT_COLS)
        part = arr[::row_step, x0:x1:col_step][:, :, list(rgb)].astype(np.float32)
        chroma = (part.max(axis=2) - part.min(axis=2)) / 255.0
        weights = chroma * chroma * np.array(columns, dtype=np.float32)
        total = float(weights.sum())
        sums = [float(v) for v in np.tensordot(weights, part, axes=2)]
        everything = sum(columns) * part.shape[0]
    else:
        row_step, col_step, columns = _accent_grid(n, height, side, STD_ACCENT_ROWS, STD_ACCENT_COLS)
        stride = width * bpp
        end = height * stride
        total, sums, count = 0.0, [0.0, 0.0, 0.0], 0
        for i, weight in enumerate(columns):
            start = (x0 + i * col_step) * bpp
            reds, greens, blues = (pixels[start + c:end:stride * row_step] for c in rgb)
            count = len(reds)
            for r, g, b in zip(reds, greens, blues):
                chroma = max(r, g, b) - min(r, g, b)
                if chroma:
                    w = weight * chroma * chroma / 65025.0
                    total += w
                    sums[0] += w * r
                    sums[1] += w * g
                    sums[2] += w * b
        everything = sum(columns) * count
    if total <= 0.0:
        return [0.0, 0.0, 0.0], 0.0
    return [v / total for v in sums], total / everything


def _make_vivid(base, accent, share, vivid):
    """Blend the accent into the base color and strengthen the result. The
    brightest channel is kept and the others move away from it by one factor,
    so neither hue nor brightness change in the second step."""
    blend = vivid * share / (share + ACCENT_HALF_SHARE)
    mixed = [b + (a - b) * blend for a, b in zip(accent, base)]
    top, low = max(mixed), min(mixed)
    if top <= low:
        return mixed
    gain = min(1.0 + VIVID_GAIN * vivid, top / (top - low))
    return [top - (top - c) * gain for c in mixed]


@functools.lru_cache(maxsize=4)
def _pixel_weights(n, side, rows):
    """Every sampled pixel's weight, flat: the same for each frame."""
    w = np.array([_profile_weight(t) for t in _col_t(n, side)], dtype=np.float64)
    return np.broadcast_to(w[None, :], (rows, n)).ravel()


def _median_half_np(arr, x0, x1, side, rgb):
    """Weighted per-channel median of the columns [x0, x1) of a half, via
    256-bin histograms: the first value whose cumulative weight reaches half
    of the total weight. Each column carries _profile_weight(t)."""
    n = x1 - x0
    if n <= 0:
        return [0.0, 0.0, 0.0]
    strip = arr[::max(1, arr.shape[0] // SAMPLE_ROWS), x0:x1]
    weights = _pixel_weights(n, side, strip.shape[0])
    out = []
    for c in rgb:
        cum = np.cumsum(np.bincount(strip[:, :, c].ravel(), weights=weights, minlength=256))
        out.append(float(np.searchsorted(cum, cum[-1] / 2.0)))
    return out


@functools.lru_cache(maxsize=4)
def _column_groups(n, side):
    """{weight step: [column, ...]} of the columns the plain-Python path reads."""
    groups = collections.defaultdict(list)
    ts = _col_t(n, side)
    for x in range(0, n, max(1, n // STD_COLS)):
        groups[max(1, round(_profile_weight(ts[x]) * STD_WEIGHT_STEPS))].append(x)
    return dict(groups)


def _median_half_std(pixels, width, height, x0, x1, side, bpp, rgb):
    """Pure-python twin of _median_half_np (same profile and orientation).
    Columns are cut out with slices and counted by Counter, both in C: a loop
    over the pixels took 400 ms per frame."""
    n = x1 - x0
    if n <= 0:
        return [0.0, 0.0, 0.0]
    stride = width * bpp
    step = stride * max(1, height // STD_ROWS)
    end = height * stride
    out = []
    for c in rgb:
        histogram = collections.Counter()
        for weight, columns in _column_groups(n, side).items():
            data = b"".join([pixels[(x0 + x) * bpp + c:end:step] for x in columns])
            for value, count in collections.Counter(data).items():
                histogram[value] += count * weight
        half = sum(histogram.values()) / 2.0
        acc = 0
        for value in sorted(histogram):
            acc += histogram[value]
            if acc >= half:
                break
        out.append(float(value))
    return out


def measure_pair(pixels, width, height, bpp=3, rgb=(0, 1, 2), vivid=0.0):
    """Raw (left, right) colors of one frame: weighted medians, vividness (0 =
    off, 1 = full) and glow lift.

    left = columns [0, width//2); right = columns [width//2, width) (odd
    width: right keeps the remainder). `pixels`: packed rows of bpp-byte
    pixels, `rgb` the offsets of R, G and B in one."""
    half = width // 2
    sides = (0, half, "left"), (half, width, "right")
    arr = None
    if np is not None:
        arr = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width, bpp)
    out = []
    for side in sides:
        color = (_median_half_np(arr, *side, rgb) if arr is not None
                 else _median_half_std(pixels, width, height, *side, bpp, rgb))
        if vivid > 0.0:
            color = _make_vivid(color, *_accent(pixels, arr, width, height, *side, bpp, rgb), vivid)
        out.append(_glow_lift(color))
    return out


def smooth_pair(raw, state):
    """One EMA step toward the raw colors; integer (R,G,B) tuples.

    state: dict, mutated in place. Keys: "alpha" (float, default 0.3),
    "prev_left"/"prev_right" (float triples from the previous call). The
    first call on a fresh state returns the raw colors."""
    alpha = float(state.get("alpha", 0.3))
    out = []
    for key, color in zip(("prev_left", "prev_right"), raw):
        prev = state.get(key) or color
        cur = [alpha * float(c) + (1.0 - alpha) * p for c, p in zip(color, prev)]
        state[key] = cur
        out.append(tuple(max(0, min(255, int(round(c)))) for c in cur))
    return tuple(out)


def sample_pair(rgb_bytes, width, height, state):
    """Smoothed (left, right) colors of one packed RGB frame."""
    expected = width * height * 3
    if len(rgb_bytes) != expected:
        raise ValueError(
            f"buffer is {len(rgb_bytes)} bytes, expected {expected} "
            f"for {width}x{height} RGB"
        )
    return smooth_pair(measure_pair(rgb_bytes, width, height, vivid=state.get("vivid", 0.0)), state)


class Screen:
    """Where the frames come from: direct Wayland capture, or grim while that
    is not possible. ARENA_CAPTURE=grim forces grim. Use from one thread."""

    def __init__(self):
        self._direct = None
        self._retry_at = 0.0
        self._raw = None      # colors of the last frame
        self._vivid = 0.0
        self._reported = None

    def _report(self, text):
        if text != self._reported:
            self._reported = text
            print("screen capture: %s" % text, file=sys.stderr)

    def _measure(self, timeout, vivid):
        if vivid != self._vivid:
            # A still screen sends no new frame: a new session gets one.
            self._vivid = vivid
            self.close()
        if os.environ.get("ARENA_CAPTURE") != "grim" and time.monotonic() >= self._retry_at:
            try:
                if self._direct is None:
                    self._direct = wlcapture.WaylandCapture()
                    self._raw = None
                frame = self._direct.grab(timeout)
                self._report("direct (Wayland)")
                if frame is not None:
                    pixels, width, height, rgb = frame
                    self._raw = measure_pair(pixels, width, height, 4, rgb, vivid)
                if self._raw is not None:
                    return self._raw  # unchanged screen: same colors
            except Exception as exc:
                # Usually a CaptureError. Anything else is a bug or a missing
                # feature there, and grim still works: keep the lights on.
                self.close()
                self._retry_at = time.monotonic() + DIRECT_RETRY_S
                self._report("grim (%s)" % (exc if isinstance(exc, wlcapture.CaptureError)
                                            else "%s: %s" % (type(exc).__name__, exc)))
        width, height, pixels = parse_ppm(capture_ppm())
        return measure_pair(pixels, width, height, vivid=vivid)

    def sample(self, state, timeout):
        """Smoothed (left, right) colors now. Waits up to `timeout` s for the
        screen to change; a still screen keeps moving the EMA to its colors."""
        return smooth_pair(self._measure(timeout, state.get("vivid", 0.0)), state)

    def close(self):
        if self._direct is not None:
            self._direct.close()
            self._direct = None


def parse_ppm(data):
    """Parse a P6 PPM from grim. Returns (width, height, rgb_bytes)."""
    # Header: "P6\n<w> <h>\n<maxval>\n" then raw bytes.
    parts = data.split(b"\n", 3)
    if len(parts) < 4 or parts[0].strip() != b"P6":
        raise ValueError("not a P6 PPM stream")
    try:
        w_str, h_str = parts[1].split()
        width, height = int(w_str), int(h_str)
        maxval = int(parts[2].strip())
    except ValueError:
        raise ValueError(f"bad PPM header: {parts[:3]!r}")
    if maxval != 255:
        raise ValueError(f"PPM maxval {maxval} != 255")
    if len(parts[3]) != width * height * 3:
        raise ValueError(
            f"pixel data is {len(parts[3])} bytes, expected {width * height * 3}"
        )
    return width, height, parts[3]


def capture_ppm():
    """Run grim with a timeout, return its P6 bytes. grim streams to stdout
    only with '-'. (Verified on this system: piping without '-' yields 0 bytes.)

    The timeout is a safety net: grim hung inside the systemd service once
    (2026-12-22), stalling the daemon loop on the last frame forever.
    """
    proc = subprocess.Popen(
        ["grim", "-t", "ppm", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        stdout, stderr = proc.communicate(timeout=GRIM_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()  # reap the killed child so it cannot linger
        raise RuntimeError("grim timed out after 2 s") from None
    except BaseException:
        # Any other failure (e.g. KeyboardInterrupt) must not orphan grim.
        proc.kill()
        proc.communicate()
        raise
    if proc.returncode != 0:
        raise RuntimeError(
            f"grim failed (exit {proc.returncode}): {stderr.decode(errors='replace').strip()}"
        )
    return stdout


def main(argv):
    if "--selftest" in argv:
        # Case 1 (half split + EMA convergence): left half red, right half
        # blue -> exact colors. On a constant buffer the EMA converges to
        # the same values (and the first call returns the raw medians), so
        # every one of 5 calls must already report the exact colors.
        width, height = 1000, 300
        row = (b"\xff\x00\x00" * (width // 2)
               + b"\x00\x00\xff" * (width - width // 2))
        buf = bytearray(row * height)
        state = {"alpha": 0.3}
        for i in range(5):
            left, right = sample_pair(bytes(buf), width, height, state)
            if left != (255, 0, 0) or right != (0, 0, 255):
                print(f"FAIL case 1 at call {i + 1}: left={left} right={right}", file=sys.stderr)
                print("expected left=(255, 0, 0) right=(0, 0, 255)", file=sys.stderr)
                return 1
        print("PASS case 1: half split (left red / right blue), exact and stable over 5 EMA calls")

        # Case 1b (odd width): left keeps width//2 = 500 columns, right
        # takes the remainder 501.
        w_odd, h_odd = 1001, 10
        row_odd = b"\xff\x00\x00" * 500 + b"\x00\x00\xff" * 501
        buf_odd = bytearray(row_odd * h_odd)
        left, right = sample_pair(bytes(buf_odd), w_odd, h_odd, {"alpha": 0.3})
        if left != (255, 0, 0) or right != (0, 0, 255):
            print(f"FAIL case 1b: left={left} right={right}", file=sys.stderr)
            print("expected left=(255, 0, 0) right=(0, 0, 255)", file=sys.stderr)
            return 1
        print("PASS case 1b: odd width split (left 500 / right 501)")

        # Case 2 (profile direction): a BRIGHT band in the peak zone must
        # beat a DIMMER but WIDER inner band. Right half (1000 cols,
        # t = i/999): green (0, 80, 0) on the inner 550 cols, blue
        # (0, 0, 255) on the 400 peak-zone cols (i=550..949, peak at
        # t=0.9 -> i=899), dark red (80, 0, 0) on the outer 50 cols.
        # Blue carries ~60% of the total weight (peak-zone weights up to
        # 1.0 vs ~0.1-0.6 inner), so right = (0, 0, 255) even though the
        # green band is wider in columns. Left half uniform gray
        # (100, 100, 100): max channel >= 90, glow floor leaves it alone.
        w2, h2 = 2000, 50
        half2 = w2 // 2
        row2 = (b"\x64\x64\x64" * half2                        # left: gray 100
                + b"\x00\x50\x00" * 550                        # green, inner
                + b"\x00\x00\xff" * 400                        # blue, peak zone
                + b"\x50\x00\x00" * 50)                        # red, screen edge
        buf2 = bytearray(row2 * h2)
        left, right = sample_pair(bytes(buf2), w2, h2, {"alpha": 0.3})
        if left != (100, 100, 100) or right != (0, 0, 255):
            print(f"FAIL case 2: left={left} right={right}", file=sys.stderr)
            print("expected left=(100, 100, 100) right=(0, 0, 255): peak-zone "
                  "band beats wider dimmer inner band", file=sys.stderr)
            return 1
        print("PASS case 2: bright peak-zone band beats wider dimmer inner band")

        # Case 3 (anti-hijack): a thin (2 px) bright sliver at each screen
        # edge must NOT hijack a dark screen: the edge columns carry the
        # LOWEST weights (WEIGHT_EDGE at t=1), so the dark majority keeps
        # both halves black. Pure black: the glow floor leaves it black.
        w3, h3 = 900, 300
        buf3 = bytearray(b"\x00\x00\x00" * (w3 * h3))
        for y in range(h3):
            off = y * w3 * 3
            buf3[off:off + 2 * 3] = b"\xff\x00\x00" * 2           # left edge
            roff = off + (w3 - 2) * 3
            buf3[roff:roff + 2 * 3] = b"\xff\x00\x00" * 2         # right edge
        left, right = sample_pair(bytes(buf3), w3, h3, {"alpha": 0.3})
        if left != (0, 0, 0) or right != (0, 0, 0):
            print(f"FAIL case 3: left={left} right={right}", file=sys.stderr)
            print("expected both halves (0, 0, 0): edge slivers are a minority "
                  "with the lowest weights", file=sys.stderr)
            return 1
        print("PASS case 3: thin bright edge slivers do not hijack a dark screen")

        # Case 4 (glow lift): a dim uniform color lifts to max channel 90
        # (one factor, hue kept); below the knee (30) the lift fades out down
        # to pure black; a color at or above 90 is untouched.
        w4, h4 = 300, 20
        cases4 = [
            (b"\x0a\x14\x1e", (30, 60, 90)),    # (10, 20, 30) x3 -> (30, 60, 90)
            (b"\x00\x00\x00", (0, 0, 0)),       # pure black stays black
            (b"\x01\x00\x00", (3, 0, 0)),       # next to black: no jump to 90
            (b"\x00\x0f\x00", (0, 45, 0)),      # half way up the knee
            (b"\x64\x32\x14", (100, 50, 20)),   # max 100 >= 90: untouched
            (b"\x5a\x5a\x5a", (90, 90, 90)),    # max exactly 90: untouched
        ]
        for px, want in cases4:
            buf4 = bytearray(px * (w4 * h4))
            left, right = sample_pair(bytes(buf4), w4, h4, {"alpha": 0.3})
            if left != want or right != want:
                print(f"FAIL case 4: pixel={px!r} got left={left} right={right}", file=sys.stderr)
                print(f"expected both halves {want}", file=sys.stderr)
                return 1
        print("PASS case 4: dim colors lift to 90, near-black fades to black, >= 90 untouched")

        # Case 5 (profile unit check): WEIGHT_MID at the center (t=0),
        # WEIGHT_PEAK at PEAK_POS (t=0.9), WEIGHT_EDGE at the edge (t=1).
        w0, wp, we = (_profile_weight(0.0), _profile_weight(PEAK_POS),
                      _profile_weight(1.0))
        if not (abs(w0 - WEIGHT_MID) < 1e-9
                and abs(wp - WEIGHT_PEAK) < 1e-9
                and abs(we - WEIGHT_EDGE) < 1e-9):
            print(f"FAIL case 5: weights ({w0}, {wp}, {we}) != "
                  f"({WEIGHT_MID}, {WEIGHT_PEAK}, {WEIGHT_EDGE})", file=sys.stderr)
            return 1
        print("PASS case 5: weight profile 0.1 at t=0, 1.0 at t=0.9, 0.1 at t=1.0")

        # Case 6 (majority wins): a bright red minority (30% of rows,
        # full width) must NOT beat the majority color (100, 110, 120).
        # The profile weights are per column (identical on every row), so
        # row minorities stay minorities in the weighted median. Max
        # channel 120 >= 90: the glow floor leaves it alone.
        w6, h6 = 1000, 300
        majority = b"\x64\x6e\x78"
        buf6 = bytearray(majority * (w6 * h6))
        for y in range(h6):
            if y % 10 < 3:  # 30% of rows bright red
                off = y * w6 * 3
                buf6[off:off + w6 * 3] = b"\xff\x00\x00" * w6
        left, right = sample_pair(bytes(buf6), w6, h6, {"alpha": 0.3})
        if left != (100, 110, 120) or right != (100, 110, 120):
            print(f"FAIL case 6: left={left} right={right}", file=sys.stderr)
            print("expected both halves (100, 110, 120): majority wins", file=sys.stderr)
            return 1
        print("PASS case 6: bright minority (30% of rows) does not beat the majority color")

        # Case 7 (degenerate sizes): 1-column halves and an empty half must
        # not divide by zero. 3x1: left = 1 red column, right = 2 blue.
        # 2x1: both halves are 1 column. 1x1: left half is empty (stays
        # black), right = the single column.
        buf7 = bytearray(b"\xff\x00\x00" + b"\x00\x00\xff" + b"\x00\x00\xff")
        left, right = sample_pair(bytes(buf7), 3, 1, {"alpha": 0.3})
        if left != (255, 0, 0) or right != (0, 0, 255):
            print(f"FAIL case 7 (3x1): left={left} right={right}", file=sys.stderr)
            return 1
        buf7b = bytearray(b"\xff\x00\x00\x00\x00\xff")
        left, right = sample_pair(bytes(buf7b), 2, 1, {"alpha": 0.3})
        if left != (255, 0, 0) or right != (0, 0, 255):
            print(f"FAIL case 7 (2x1): left={left} right={right}", file=sys.stderr)
            return 1
        buf7c = bytearray(b"\x80\x80\x80")
        left, right = sample_pair(bytes(buf7c), 1, 1, {"alpha": 0.3})
        if left != (0, 0, 0) or right != (128, 128, 128):
            print(f"FAIL case 7 (1x1): left={left} right={right}", file=sys.stderr)
            return 1
        print("PASS case 7: degenerate sizes (1-column halves, empty half) do not crash")

        print("PASS")
        return 0

    if "--once" in argv:
        try:
            left, right = Screen().sample({}, 1.0)
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"capture failed: {exc}", file=sys.stderr)
            return 1
        print(f"left {left[0]},{left[1]},{left[2]}")
        print(f"right {right[0]},{right[1]},{right[2]}")
        return 0

    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
