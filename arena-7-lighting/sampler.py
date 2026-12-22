#!/usr/bin/env python3
"""Screen sampler for Arena ambient lighting.

Captures the screen with grim (PPM/P6) and reports the EDGE-WEIGHTED MEDIAN
COLOR of the OUTER LEFT and RIGHT 20% strips of the display (the middle 60%
is ignored), smoothed across calls with an exponential moving average.
Within each strip every column's weight falls linearly from 1.0 at the
screen edge to 0.0 at the strip's inner boundary, so each side follows the
color nearest its screen edge. A thin bright window border on a dark desktop
still cannot hijack the result: the weighted median follows the majority of
weighted pixels in each strip.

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


def _median_strip_np(rgb_bytes, width, height, x0, x1):
    """Edge-weighted per-channel median of columns [x0, x1) via 256-bin histograms.

    Each column's weight falls linearly from 1.0 at the screen edge to 0.0
    at the strip's inner boundary; the side follows the strip geometry (a
    strip starting at x=0 is the left edge, any other strip is the right
    edge). The weighted median is the first bin whose cumulative weight
    reaches half of the total weight.

    np.median costs ~13 ms per 20% strip (two strips + capture would blow
    the 20 ms budget); weighted bincount + cumsum + searchsorted stays
    inside it (weighted sample_pair on 2560x1440: median 17.8 ms, min
    10.0 ms, loadavg ~9, measured 2026-12-22). Unlike the plain median,
    which averaged the two middle values on even pixel counts, the
    weighted path returns the single bin crossing half the total weight.
    """
    strip = np.frombuffer(rgb_bytes, dtype=np.uint8).reshape(height, width, 3)[:, x0:x1]
    n_cols = x1 - x0
    if n_cols <= 0:
        return [0.0, 0.0, 0.0]
    if n_cols == 1:  # single-column strip: no ramp possible, weight 1.0
        col_w = np.ones(1, dtype=np.float64)
    elif x0 == 0:  # left strip: 1.0 at x=0, 0.0 at the inner boundary
        col_w = (n_cols - 1 - np.arange(n_cols, dtype=np.float64)) / (n_cols - 1)
    else:  # right strip: 0.0 at the inner boundary, 1.0 at x=width-1
        col_w = np.arange(n_cols, dtype=np.float64) / (n_cols - 1)
    # Ravel the broadcast weights ONCE per strip: bincount's scatter is
    # cheap, but re-materializing the (height, n_cols) float copy inside
    # the channel loop cost ~2.7 ms per channel (fresh 5.9 MB allocation
    # per call; measured 2026-12-22, loadavg ~10).
    pix_w = np.broadcast_to(col_w[None, :], (height, n_cols)).ravel()
    out = []
    for c in range(3):
        cum = np.cumsum(
            np.bincount(strip[:, :, c].ravel(), weights=pix_w, minlength=256)
        )
        out.append(float(np.searchsorted(cum, cum[-1] / 2.0)))
    return out


def _median_strip_std(rgb_bytes, width, height, x0, x1):
    """Edge-weighted median of every-4th-pixel samples in columns [x0, x1).

    No numpy. Same sampling grid as the old stdlib path, but each sample
    carries its column's edge weight: linear from 1.0 at the screen edge to
    0.0 at the strip's inner boundary, side inferred from geometry like
    _median_strip_np. The weighted median is the first value whose running
    weight total reaches half of all sample weight. Slow; runs only if
    numpy is unavailable.
    """
    step = 4
    n_cols = x1 - x0
    if n_cols <= 0:
        return [0.0, 0.0, 0.0]

    def col_weight(i):  # i = column index within the strip
        if n_cols == 1:  # single-column strip: no ramp possible, weight 1.0
            return 1.0
        return (n_cols - 1 - i) / (n_cols - 1) if x0 == 0 else i / (n_cols - 1)

    rs, gs, bs = [], [], []
    for y in range(0, height, step):
        row = y * width * 3
        for x in range(x0, x1, step):
            base = row + x * 3
            w = col_weight(x - x0)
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


def _region_color(rgb_bytes, width, height, x0, x1):
    """Edge-weighted median color of columns [x0, x1)."""
    if np is not None:
        return _median_strip_np(rgb_bytes, width, height, x0, x1)
    return _median_strip_std(rgb_bytes, width, height, x0, x1)


def sample_pair(rgb_bytes, width, height, state):
    """Return smoothed (left, right) edge-weighted median colors as
    integer (R,G,B) tuples.

    left = edge-weighted median of columns [0, width//5); right = of
    columns [4*(width//5), width). Within each strip the column weight
    falls linearly from 1.0 at the screen edge to 0.0 at the strip's inner
    boundary, so each side leans toward the color nearest its screen edge.
    The middle 60% is ignored.

    rgb_bytes: packed RGB, row-major, width*height*3 bytes.
    state: dict, mutated in place. Keys: "alpha" (float, default 0.3),
    "prev_left"/"prev_right" (float triples from the previous call).
    First call on a fresh state returns the raw weighted medians.
    """
    expected = width * height * 3
    if len(rgb_bytes) != expected:
        raise ValueError(
            f"buffer is {len(rgb_bytes)} bytes, expected {expected} "
            f"for {width}x{height} RGB"
        )
    edge = width // 5
    left_raw = _region_color(rgb_bytes, width, height, 0, edge)
    right_raw = _region_color(rgb_bytes, width, height, 4 * edge, width)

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
        def close(a, b, tol=2):
            return all(abs(x - y) <= tol for x, y in zip(a, b))

        # Case 1 (regression): red|green|blue outer 20% stripes; middle
        # must be ignored.
        width, height = 2560, 1440
        edge = width // 5
        # Row-major image: red outer-left 20%, green middle, blue outer-right.
        # The middle green proves the split ignores it.
        row = (b"\xff\x00\x00" * edge
               + b"\x00\xff\x00" * (width - 2 * edge)
               + b"\x00\x00\xff" * edge)
        buf = bytearray(row * height)
        state = {"alpha": 0.3}
        # Run the full pipeline (median + EMA) several times; on a constant
        # buffer the EMA converges to the same values, so every call must
        # already report the exact colors.
        for i in range(5):
            left, right = sample_pair(bytes(buf), width, height, state)
            if left != (255, 0, 0) or right != (0, 0, 255):
                print(f"FAIL case 1 at call {i + 1}: left={left} right={right}", file=sys.stderr)
                print("expected left=(255, 0, 0) right=(0, 0, 255)", file=sys.stderr)
                return 1
        print("PASS case 1: red|green|blue outer 20%, middle ignored")

        # Case 2 (regression): dark screen + a thin bright "mic border"
        # (a bright minority) must NOT hijack the median: both strips
        # stay dark.
        w2, h2 = 900, 300
        buf2 = bytearray(b"\x00\x00\x00" * (w2 * h2))
        # 2-px bright red border down the left edge of the left strip
        # (600 bright px of 54000 in that strip: a clear minority).
        for y in range(h2):
            off = (y * w2) * 3
            buf2[off:off + 2 * 3] = b"\xff\x00\x00" * 2
        left, right = sample_pair(bytes(buf2), w2, h2, {"alpha": 0.3})
        if left != (0, 0, 0) or right != (0, 0, 0):
            print(f"FAIL case 2: left={left} right={right}", file=sys.stderr)
            print("expected both strips dark: bright border is a minority", file=sys.stderr)
            return 1
        print("PASS case 2: dark strip + bright border stays dark (no hijack)")

        # Case 3: uniformly near-black region -> stays dark (median of a
        # uniform buffer = that color).
        buf3 = bytes((10, 6, 3)) * (w2 * h2)
        left, right = sample_pair(buf3, w2, h2, {"alpha": 0.3})
        if not close(left, (10, 6, 3)) or max(left) >= 20 or right != (10, 6, 3):
            print(f"FAIL case 3: left={left} right={right}", file=sys.stderr)
            return 1
        print("PASS case 3: near-black region stays dark")

        # Case 4: uniform gray -> median keeps the exact color.
        buf4 = bytes((100, 100, 100)) * (w2 * h2)
        left, right = sample_pair(buf4, w2, h2, {"alpha": 0.3})
        if left != (100, 100, 100) or right != (100, 100, 100):
            print(f"FAIL case 4: left={left} right={right}", file=sys.stderr)
            return 1
        print("PASS case 4: uniform gray region keeps its color")

        # Case 5 (median representativeness): left strip is mostly
        # (30, 40, 50) with a bright red 30% minority -> the median
        # returns the majority color, not the bright minority.
        w5, h5 = 900, 300
        edge5 = w5 // 5
        buf5 = bytearray(bytes((30, 40, 50)) * (w5 * h5))
        for y in range(h5):
            if y % 10 < 3:  # 30% of rows bright red inside the left strip
                off = (y * w5) * 3
                buf5[off:off + edge5 * 3] = b"\xff\x00\x00" * edge5
        left, right = sample_pair(bytes(buf5), w5, h5, {"alpha": 0.3})
        if not close(left, (30, 40, 50)) or not close(right, (30, 40, 50)):
            print(f"FAIL case 5: left={left} right={right}", file=sys.stderr)
            print("expected (30, 40, 50) on both strips (majority wins)", file=sys.stderr)
            return 1
        print("PASS case 5: bright minority does not beat the majority color")

        # Case 6 (user complaint, image-1 right-strip shape): the narrow
        # band at the screen edge must beat the wider band further inside.
        # Right strip: green on the inner 238 columns, blue on the outer
        # 162 columns; with the edge ramp the blue carries ~65% of the
        # weighted mass, so the right must lean blue, not green. Fresh
        # state, one call: both sides exact.
        w6, h6 = 2000, 100
        edge6 = w6 // 5  # 400
        row6 = (b"\x64\x64\x64" * edge6               # left strip: gray 100
                + b"\xff\x00\xff" * (w6 - 2 * edge6)  # middle sentinel, ignored
                + b"\x00\xff\x00" * 238               # green, inner side
                + b"\x00\x00\xff" * (edge6 - 238))    # blue, screen-edge side
        buf6 = bytearray(row6 * h6)
        left, right = sample_pair(bytes(buf6), w6, h6, {"alpha": 0.3})
        if left != (100, 100, 100) or right != (0, 0, 255):
            print(f"FAIL case 6: left={left} right={right}", file=sys.stderr)
            print("expected left=(100, 100, 100) right=(0, 0, 255): "
                  "edge band beats wider inner band", file=sys.stderr)
            return 1
        print("PASS case 6: edge band (blue 162 cols) beats inner band (green 238 cols)")

        # Case 7 (anti-hijack, mirror of case 2 on the reversed ramp): dark
        # screen plus a 2-px bright red border down the RIGHT edge of the
        # right strip, where the ramp weight is highest. 2 of 180 columns
        # (~1% of pixels, ~2% of the weighted mass) stay far below half,
        # so both strips keep the dark color.
        w7, h7 = 900, 300
        buf7 = bytearray(bytes((10, 6, 3)) * (w7 * h7))
        for y in range(h7):
            off = ((y * w7) + (w7 - 2)) * 3
            buf7[off:off + 2 * 3] = b"\xff\x00\x00" * 2
        left, right = sample_pair(bytes(buf7), w7, h7, {"alpha": 0.3})
        if left != (10, 6, 3) or right != (10, 6, 3):
            print(f"FAIL case 7: left={left} right={right}", file=sys.stderr)
            print("expected both strips (10, 6, 3): bright border is a minority",
                  file=sys.stderr)
            return 1
        print("PASS case 7: bright border at the screen edge stays ignored")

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
