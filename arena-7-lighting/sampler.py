#!/usr/bin/env python3
"""Screen sampler for Arena ambient lighting.

Captures the screen with grim (PPM/P6) and reports the WEIGHTED MEDIAN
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

Glow floor (unconditional): a raw median whose brightest channel is above
0 but below GLOW_MIN_MAX is scaled - one factor for all three channels, so
the hue is kept - so its brightest channel reaches GLOW_MIN_MAX before the
EMA; a dim scene still lights the half. Pure black (median 0) stays black.

Usage:
  sampler.py --once       capture once, print "left R,G,B" / "right R,G,B"
  sampler.py --selftest   no screen: synthetic buffers, expect PASS

API (used by ambient.py):
  sample_pair(rgb_bytes, width, height, state) -> ((R,G,B), (R,G,B))
  state: dict with optional "alpha" (EMA factor, default 0.3) and internal
  "prev_left"/"prev_right" keys carrying the previous float colors.
"""

import subprocess
import sys

GRIM_TIMEOUT_S = 2.0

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

# Glow floor: a raw median with 0 < max channel < GLOW_MIN_MAX is scaled up
# (one factor, hue kept) so a medium-dark scene still lights the half
# instead of going dark; pure black stays black.
GLOW_MIN_MAX = 90

# Row stride for the numpy histogram path. WHY: 50/50 halves carry 2.5x the
# pixels of the old 20% strips; stride-1 measured median 68 ms on 2560x1440
# (loadavg ~11, 2026-12-23) against a 20 ms budget, so only every
# ROW_STRIDE-th row is sampled. Columns stay untouched - the per-column
# profile weight is the signal. Values < 1 would be meaningless.
ROW_STRIDE = 4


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
    """Glow floor (unconditional): scale a raw median so its brightest
    channel reaches GLOW_MIN_MAX. All three channels share one factor, so
    the hue is kept and a dim scene still lights the half before the EMA.
    A median of 0 has nothing to lift - pure black stays black."""
    m = max(out)
    if 0.0 < m < GLOW_MIN_MAX:
        s = GLOW_MIN_MAX / m
        return [c * s for c in out]
    return out


def _median_half_np(arr, x0, x1, side):
    """Weighted per-channel median of the columns [x0, x1) of a half, via
    256-bin histograms. Each column carries _profile_weight(t) for its
    t (see _col_t). The weighted median is the first bin whose cumulative
    weight reaches half of the total weight.

    np.median costs ~13 ms per 20% strip (two strips + capture would blow
    the 20 ms budget); weighted bincount + cumsum + searchsorted stays
    inside it (old code measured median 17.8 ms per pair, loadavg ~9,
    2026-12-22). Unlike the plain median, which averaged the two middle
    values on even pixel counts, the weighted path returns the single bin
    crossing half the total weight."""
    n = x1 - x0
    if n <= 0:
        return [0.0, 0.0, 0.0]
    w = np.array([_profile_weight(t) for t in _col_t(n, side)], dtype=np.float64)
    # Every ROW_STRIDE-th row only (see the ROW_STRIDE comment): columns
    # stay complete so each column keeps its profile weight.
    strip = arr[::ROW_STRIDE, x0:x1]
    rows = strip.shape[0]
    # Ravel the broadcast weights ONCE per half: bincount's scatter is
    # cheap, but re-materializing the (rows, n) float copy inside the
    # channel loop cost ~2.7 ms per channel (measured 2026-12-22).
    pix_w = np.broadcast_to(w[None, :], (rows, n)).ravel()
    out = []
    for c in range(3):
        cum = np.cumsum(
            np.bincount(strip[:, :, c].ravel(), weights=pix_w, minlength=256)
        )
        out.append(float(np.searchsorted(cum, cum[-1] / 2.0)))
    return out


def _median_half_std(rgb_bytes, width, height, x0, x1, side):
    """Pure-python twin of _median_half_np: every-4th-row/column samples,
    each carrying its column's profile weight (_profile_weight(_col_t)).
    Same profile and orientation rule as the numpy path. Slow; runs only
    if numpy is unavailable."""
    n = x1 - x0
    if n <= 0:
        return [0.0, 0.0, 0.0]
    weights = [_profile_weight(t) for t in _col_t(n, side)]
    step = 4
    rs, gs, bs = [], [], []
    for y in range(0, height, step):
        row = y * width * 3
        for x in range(x0, x1, step):
            base = row + x * 3
            w = weights[x - x0]
            rs.append((rgb_bytes[base], w))
            gs.append((rgb_bytes[base + 1], w))
            bs.append((rgb_bytes[base + 2], w))

    def weighted_median(pairs):
        pairs.sort(key=lambda p: p[0])
        half = sum(w for _, w in pairs) / 2.0
        acc = 0.0
        for v, w in pairs:
            acc += w
            if acc >= half:
                return float(v)
        return float(pairs[-1][0])  # float-sum safety net

    return [weighted_median(rs), weighted_median(gs), weighted_median(bs)]


def _region_color(rgb_bytes, width, height, x0, x1, side):
    """Weighted median color of columns [x0, x1) plus the unconditional
    glow floor. `side` ("left"/"right") says which end of the half faces
    the screen edge - it orients the t mapping (see _col_t)."""
    if np is not None:
        arr = np.frombuffer(rgb_bytes, dtype=np.uint8).reshape(height, width, 3)
        raw = _median_half_np(arr, x0, x1, side)
    else:
        raw = _median_half_std(rgb_bytes, width, height, x0, x1, side)
    return _glow_lift(raw)


def sample_pair(rgb_bytes, width, height, state):
    """Return smoothed (left, right) weighted median colors as integer
    (R,G,B) tuples.

    left = weighted median of columns [0, width//2); right = of columns
    [width//2, width) (odd width: left keeps width//2, right the
    remainder). Within each half the column weight runs piecewise-linear
    from the screen center (t=0, weight WEIGHT_MID) to full weight at
    PEAK_POS and back down to WEIGHT_EDGE at the screen edge (t=1), so
    each side leans toward the peak-zone color, not the edge. A raw
    median below the glow floor is scaled up first (see _glow_lift).

    rgb_bytes: packed RGB, row-major, width*height*3 bytes.
    state: dict, mutated in place. Keys: "alpha" (float, default 0.3),
    "prev_left"/"prev_right" (float triples from the previous call).
    First call on a fresh state returns the raw (glow-lifted) medians.
    """
    expected = width * height * 3
    if len(rgb_bytes) != expected:
        raise ValueError(
            f"buffer is {len(rgb_bytes)} bytes, expected {expected} "
            f"for {width}x{height} RGB"
        )
    half = width // 2
    left_raw = _region_color(rgb_bytes, width, height, 0, half, "left")
    right_raw = _region_color(rgb_bytes, width, height, half, width, "right")

    alpha = float(state.get("alpha", 0.3))

    def smooth(key, raw):
        prev = state.get(key)
        if prev is None:
            cur = [float(c) for c in raw]
        else:
            cur = [alpha * float(c) + (1.0 - alpha) * p for c, p in zip(raw, prev)]
        state[key] = cur
        return tuple(max(0, min(255, int(round(c)))) for c in cur)

    return smooth("prev_left", left_raw), smooth("prev_right", right_raw)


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

        # Case 4 (glow floor): a dim uniform color lifts to max channel 90
        # (one factor, hue kept); pure black stays black; a color at or
        # above 90 max channel is untouched (including exactly 90).
        w4, h4 = 300, 20
        cases4 = [
            (b"\x0a\x14\x1e", (30, 60, 90)),    # (10, 20, 30) x3 -> (30, 60, 90)
            (b"\x00\x00\x00", (0, 0, 0)),       # pure black stays black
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
        print("PASS case 4: glow floor lifts dim colors to 90, black stays black, >= 90 untouched")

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
            width, height, rgb = parse_ppm(capture_ppm())
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"capture failed: {exc}", file=sys.stderr)
            return 1
        left, right = sample_pair(rgb, width, height, {"alpha": 0.3})
        print(f"left {left[0]},{left[1]},{left[2]}")
        print(f"right {right[0]},{right[1]},{right[2]}")
        return 0

    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
