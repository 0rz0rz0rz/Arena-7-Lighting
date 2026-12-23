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

Border-aware: video letterbox/pillarbox bars are not content - a black bar
at the screen edge would make the edge-weighted median black and keep the
lights off. A dim run at the screen-edge side of a strip (column luma below
BORDER_LUMA) is skipped when at least BORDER_MIN_BRIGHT_FRAC of the strip's
columns are bright, and the window then starts at the first wide bright run
(BORDER_MIN_RUN or more consecutive bright columns), so thin bright slivers
(UI accents) at the screen edge cannot block the skip. A strip with no wide
bright run, or a mostly-dim strip (dark room, sparse bright minority),
keeps its untouched result.

Video mode (bar geometry + min glow): the brightness guard above is
scene-dependent - on a live video the video columns' luma is diluted by
chrome rows, so the guard flickers with scene brightness and stays off in
medium-dark scenes (the lights go dark). Video mode decides by SHAPE
instead: when the guard cannot decide (a mostly-dim strip), wide
pure-black column runs (bars) are dropped from the window, the edge ramp
re-spans the remaining columns, and the raw median is scaled up to
GLOW_MIN_MAX (hue kept) so a dim scene still lights the strip. Strips the
guard can decide - and strips without bar geometry - keep today's
behavior exactly.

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

# Border skip: a column counts as dim when its luma (mean of max(r,g,b) over
# strided rows) is below BORDER_LUMA. Skipping only happens when at least
# BORDER_MIN_BRIGHT_FRAC of the strip's columns are bright, so a dark room
# or a dim strip with a sparse bright minority keeps today's result
# (selftest cases 2/3/7/10 rely on the guard).
# The window starts at the first BORDER_MIN_RUN-wide bright run, not the
# first bright column: WHY 8 - thin bright slivers at the screen edge are
# UI accents, not content (measured on the user's 2026-12-23 frame: a 2 px
# teal line at cols 8..9 / 2550..2551 halted the skip and left the black
# video bar in the window -> lights off), and the dock's brightest run on
# that frame is 6 columns wide, so 8 separates slivers from real content.
BORDER_LUMA = 64
BORDER_MIN_BRIGHT_FRAC = 0.25
BORDER_MIN_RUN = 8

# Video mode (bar geometry + min glow), consulted only when the brightness
# guard above cannot decide (see _median_strip_np/_std). WHY these numbers
# (measured on the user's 2026-12-23 live video): bars run 10-20 luma and
# 227-237 columns wide, the dock 41-43 luma and 47 columns wide, a UI
# sliver 2 columns wide. BAR_MEAN=24 separates pure-black bars (mean luma
# below 24) from dock and content; BAR_MIN_RUN=48 separates bars (>= 227
# wide) from the dock (47) and slivers (2). CONTENT_MIN_FRAC=0.25: if the
# bar runs leave less than a quarter of the strip, the "content" is
# chrome-diluted darkness (or the scene is black and everything looks
# like a bar) - stay dark. GLOW_MIN_MAX=90: a video-mode median below it
# is scaled up (hue kept) so a medium-dark scene still lights the strip
# instead of going dark.
BAR_MEAN = 24
BAR_MIN_RUN = 48
CONTENT_MIN_FRAC = 0.25
GLOW_MIN_MAX = 90


def _skip_dim_margin_np(col_luma, x0, x1, side):
    """Drop the screen-edge-side dim run from columns [x0, x1); return the
    adjusted (x0, x1). Side ("left"/"right") says which end faces the screen
    edge - it cannot be inferred from x0 once a skip has moved x0 off 0.

    The window then starts at the first wide bright run (BORDER_MIN_RUN or
    more consecutive bright columns) counted from the screen-edge side; a
    thin bright sliver (UI accent) cannot stop the skip. When no wide run
    exists, (x0, x1) comes back untouched.

    col_luma comes in precomputed: the caller reduces ONE strided pass
    (stride 8 - it must stay cheap next to the median path, which already
    uses ~17.8 ms of the 20 ms budget, measured 2026-12-22) that also
    feeds video mode's shape check, so a strip never pays for two passes.
    """
    bright = col_luma >= BORDER_LUMA
    if float(bright.mean()) < BORDER_MIN_BRIGHT_FRAC:
        return x0, x1  # guard: mostly-dim strip, keep today's behavior
    # Run geometry without a per-column loop: pad the mask with 0 on both
    # sides so every run has both edges; the diff is +1 at a run start and
    # -1 at a run end, and starts/ends pair up in order.
    b = bright.astype(np.int8)
    trans = np.diff(np.concatenate((np.zeros(1, np.int8), b, np.zeros(1, np.int8))))
    starts = np.flatnonzero(trans == 1)
    ends = np.flatnonzero(trans == -1)
    wide = np.flatnonzero((ends - starts) >= BORDER_MIN_RUN)
    if wide.size == 0:
        return x0, x1  # only thin bright runs: keep the strip untouched
    if side == "left":  # leftmost wide run: its first column opens the window
        return x0 + int(starts[wide[0]]), x1
    last = int(wide[-1])  # rightmost wide run: window ends past its last column
    return x0, x0 + int(ends[last])


def _skip_dim_margin_std(col_luma, x0, x1, side):
    """Pure-python twin of _skip_dim_margin_np; col_luma comes in
    precomputed (the caller's stride-16 pass also feeds video mode's shape
    check, because this path only runs without numpy and is already slow).
    Same rule: the window starts at the first wide bright run (BORDER_MIN_RUN
    or more consecutive bright columns) counted from the screen-edge side;
    thin bright slivers (UI accents) cannot stop the skip."""
    n_cols = x1 - x0
    bright = [v >= BORDER_LUMA for v in col_luma]
    if sum(bright) / n_cols < BORDER_MIN_BRIGHT_FRAC:
        return x0, x1
    # Wide runs in column order: one pass closing each run where the flags
    # go dark (and once more at the strip's inner end).
    runs = []  # (start, end_exclusive) per run of >= BORDER_MIN_RUN columns
    run_start = None
    for i, flag in enumerate(bright):
        if flag and run_start is None:
            run_start = i
        elif not flag and run_start is not None:
            if i - run_start >= BORDER_MIN_RUN:
                runs.append((run_start, i))
            run_start = None
    if run_start is not None and n_cols - run_start >= BORDER_MIN_RUN:
        runs.append((run_start, n_cols))
    if not runs:
        return x0, x1  # only thin bright runs: keep the strip untouched
    if side == "left":  # leftmost wide run: its first column opens the window
        return x0 + runs[0][0], x1
    return x0, x0 + runs[-1][1]  # rightmost wide run: window ends past it


def _video_keep_np(col_luma, n_cols):
    """Bar-geometry decision for video mode: bool mask (over [x0, x1)) of
    the columns that stay in the window, or None when video mode does not
    engage. A bar column is col_luma < BAR_MEAN; a bar run is BAR_MIN_RUN or
    more contiguous bar columns; the remaining columns must still cover at
    least CONTENT_MIN_FRAC of the strip, else the strip is a dark room /
    black screen (everything looks like a bar) and must stay dark.

    col_luma: per-column mean of max(r,g,b) over strided rows (see caller).
    """
    bar = col_luma < BAR_MEAN
    # Run geometry without a per-column loop: same pad-and-diff trick as
    # _skip_dim_margin_np (+1 at a run start, -1 at a run end).
    b = bar.astype(np.int8)
    trans = np.diff(np.concatenate((np.zeros(1, np.int8), b, np.zeros(1, np.int8))))
    starts = np.flatnonzero(trans == 1)
    ends = np.flatnonzero(trans == -1)
    wide = (ends - starts) >= BAR_MIN_RUN
    if not wide.any():
        return None  # no bar run: the existing path stays untouched
    in_bar = np.zeros(n_cols, dtype=bool)
    for s, e in zip(starts[wide], ends[wide]):
        in_bar[s:e] = True
    keep = ~in_bar
    if keep.sum() < CONTENT_MIN_FRAC * n_cols:
        return None  # dark room / black screen: stay dark
    return keep


def _video_keep_std(col_luma, n_cols):
    """Pure-python twin of _video_keep_np: one column at a time, because
    this path only runs without numpy."""
    runs = []  # (start, end_exclusive) per run of >= BAR_MIN_RUN bar columns
    run_start = None
    for i in range(n_cols):
        if col_luma[i] < BAR_MEAN:
            if run_start is None:
                run_start = i
        elif run_start is not None:
            if i - run_start >= BAR_MIN_RUN:
                runs.append((run_start, i))
            run_start = None
    if run_start is not None and n_cols - run_start >= BAR_MIN_RUN:
        runs.append((run_start, n_cols))
    if not runs:
        return None  # no bar run: the existing path stays untouched
    keep = [True] * n_cols
    for s, e in runs:
        for i in range(s, e):
            keep[i] = False
    if sum(keep) < CONTENT_MIN_FRAC * n_cols:
        return None  # dark room / black screen: stay dark
    return keep


def _glow_lift(out):
    """Scale a video-mode median so its brightest channel reaches
    GLOW_MIN_MAX: all three channels share one factor, so the hue is kept
    and a medium-dark scene still lights the strip. A median of 0 has
    nothing to lift - black stays black."""
    m = max(out)
    if 0.0 < m < GLOW_MIN_MAX:
        s = GLOW_MIN_MAX / m
        return [c * s for c in out]
    return out


def _median_cols_np(arr, x0, x1, keep, side):
    """Edge-weighted per-channel median over the kept columns of [x0, x1)
    (keep: bool mask, see _video_keep_np) via 256-bin histograms.

    The ramp re-spans the kept positions in screen order: 1.0 at the
    screen-edge end of the list, 0.0 at the inner end - `side` orients it
    exactly as in _median_strip_np. Dropping the bar runs from the window
    is what keeps the bars from dragging the median to black.
    """
    n = int(keep.sum())
    if n <= 0:  # cannot happen: CONTENT_MIN_FRAC keeps >= 1 column
        return [0.0, 0.0, 0.0]
    if n == 1:  # single kept column: no ramp possible, weight 1.0
        col_w = np.ones(1, dtype=np.float64)
    elif side == "left":  # 1.0 at the screen-edge end, 0.0 at the inner end
        col_w = (n - 1 - np.arange(n, dtype=np.float64)) / (n - 1)
    else:  # right strip: 0.0 at the inner end, 1.0 at the screen-edge end
        col_w = np.arange(n, dtype=np.float64) / (n - 1)
    strip = arr[:, x0:x1][:, keep]
    # Ravel the broadcast weights ONCE per strip: bincount's scatter is
    # cheap, but re-materializing the (height, n) float copy inside the
    # channel loop cost ~2.7 ms per channel (measured 2026-12-22).
    pix_w = np.broadcast_to(col_w[None, :], (arr.shape[0], n)).ravel()
    out = []
    for c in range(3):
        cum = np.cumsum(
            np.bincount(strip[:, :, c].ravel(), weights=pix_w, minlength=256)
        )
        out.append(float(np.searchsorted(cum, cum[-1] / 2.0)))
    return out


def _median_cols_std(rgb_bytes, width, height, x0, keep, side):
    """Pure-python twin of _median_cols_np: every-4th-pixel samples of the
    kept columns, ramp over kept positions in screen order, same
    orientation rule. Slow; runs only if numpy is unavailable."""
    step = 4
    cols = [x0 + i for i, k in enumerate(keep) if k]
    n = len(cols)
    if n <= 0:  # cannot happen: CONTENT_MIN_FRAC keeps >= 1 column
        return [0.0, 0.0, 0.0]

    def col_weight(i):  # i = index within the kept columns
        if n == 1:  # single kept column: no ramp possible, weight 1.0
            return 1.0
        return (n - 1 - i) / (n - 1) if side == "left" else i / (n - 1)

    rs, gs, bs = [], [], []
    for y in range(0, height, step):
        row = y * width * 3
        for i, x in enumerate(cols):
            base = row + x * 3
            w = col_weight(i)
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


def _median_strip_np(rgb_bytes, width, height, x0, x1, side):
    """Edge-weighted per-channel median of columns [x0, x1) via 256-bin histograms.

    Each column's weight falls linearly from 1.0 at the screen edge to 0.0
    at the strip's inner boundary; `side` ("left"/"right") says which end of
    the strip faces the screen edge. It must be passed in, not inferred from
    x0: a skipped dim margin moves x0 off 0 on the left side.

    ONE strided column pass feeds two decisions. The brightness guard (mean
    luma) drives the old path: a screen-edge-side dim run is skipped (see
    _skip_dim_margin_np), so the ramp runs 1.0 at the first content column
    to 0.0 at the inner boundary. When the guard cannot decide (mostly-dim
    strip), video mode decides by shape instead: wide pure-black column runs
    are dropped from the window (_video_keep_np), the ramp re-spans the kept
    columns (_median_cols_np), and the raw median is glow-lifted
    (_glow_lift). The weighted median is the first bin whose cumulative
    weight reaches half of the total weight.

    np.median costs ~13 ms per 20% strip (two strips + capture would blow
    the 20 ms budget); weighted bincount + cumsum + searchsorted stays
    inside it (weighted sample_pair on 2560x1440: median 17.8 ms, min
    10.0 ms, loadavg ~9, measured 2026-12-22). Unlike the plain median,
    which averaged the two middle values on even pixel counts, the
    weighted path returns the single bin crossing half the total weight.
    """
    if x1 - x0 <= 0:
        return [0.0, 0.0, 0.0]
    arr = np.frombuffer(rgb_bytes, dtype=np.uint8).reshape(height, width, 3)
    # One strided pass, two reductions: mean -> col_luma (brightness
    # guard and video-mode shape check).
    pmax = arr[::8, x0:x1].max(axis=2)
    col_luma = pmax.mean(axis=0)
    if float((col_luma >= BORDER_LUMA).mean()) < BORDER_MIN_BRIGHT_FRAC:
        # The guard cannot decide (mostly-dim strip): shape decides. No bar
        # geometry -> unchanged window, the existing median below.
        keep = _video_keep_np(col_luma, x1 - x0)
        if keep is not None:
            return _glow_lift(_median_cols_np(arr, x0, x1, keep, side))
    x0, x1 = _skip_dim_margin_np(col_luma, x0, x1, side)
    n_cols = x1 - x0
    if n_cols <= 0:  # cannot happen: the guard keeps at least one bright column
        return [0.0, 0.0, 0.0]
    if n_cols == 1:  # single-column strip: no ramp possible, weight 1.0
        col_w = np.ones(1, dtype=np.float64)
    elif side == "left":  # 1.0 at the first content column, 0.0 at the inner boundary
        col_w = (n_cols - 1 - np.arange(n_cols, dtype=np.float64)) / (n_cols - 1)
    else:  # right strip: 0.0 at the inner boundary, 1.0 at the screen-edge side
        col_w = np.arange(n_cols, dtype=np.float64) / (n_cols - 1)
    strip = arr[:, x0:x1]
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


def _median_strip_std(rgb_bytes, width, height, x0, x1, side):
    """Edge-weighted median of every-4th-pixel samples in columns [x0, x1).

    No numpy. Same sampling grid as the old stdlib path, but each sample
    carries its column's edge weight: linear from 1.0 at the screen edge to
    0.0 at the strip's inner boundary. `side` ("left"/"right") says which
    end faces the screen edge (it cannot be inferred from x0 once a skip
    has moved x0 off 0). ONE stride-16 column pass feeds two decisions:
    mean -> col_luma (the brightness guard; a screen-edge-side dim run is
    skipped via _skip_dim_margin_std, so the ramp runs from the first
    content column), and the same col_luma feeds video mode's shape check
    (which re-spans the ramp over the kept columns - see _median_cols_std -
    and glow-lifts the raw median). Slow; runs only if numpy is unavailable.
    """
    step = 4
    if x1 - x0 <= 0:
        return [0.0, 0.0, 0.0]
    n_cols = x1 - x0
    rows = range(0, height, 16)
    n_rows = len(rows)
    # One pass, one reduction per column: total -> col_luma (mean; the
    # brightness guard and video-mode shape check).
    col_luma = []
    for x in range(x0, x1):
        total = 0
        for y in rows:
            base = y * width * 3 + x * 3
            m = max(rgb_bytes[base], rgb_bytes[base + 1], rgb_bytes[base + 2])
            total += m
        col_luma.append(total / n_rows)
    if sum(1 for v in col_luma if v >= BORDER_LUMA) / n_cols < BORDER_MIN_BRIGHT_FRAC:
        # The guard cannot decide (mostly-dim strip): shape decides. No bar
        # geometry -> unchanged window, the existing median below.
        keep = _video_keep_std(col_luma, n_cols)
        if keep is not None:
            return _glow_lift(
                _median_cols_std(rgb_bytes, width, height, x0, keep, side)
            )
    x0, x1 = _skip_dim_margin_std(col_luma, x0, x1, side)
    n_cols = x1 - x0
    if n_cols <= 0:  # cannot happen: the guard keeps at least one bright column
        return [0.0, 0.0, 0.0]

    def col_weight(i):  # i = column index within the strip
        if n_cols == 1:  # single-column strip: no ramp possible, weight 1.0
            return 1.0
        return (n_cols - 1 - i) / (n_cols - 1) if side == "left" else i / (n_cols - 1)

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


def _region_color(rgb_bytes, width, height, x0, x1, side):
    """Edge-weighted median color of columns [x0, x1); `side` ("left"/
    "right") is the screen-edge end of the strip (a skipped dim margin
    breaks the old x0 == 0 inference)."""
    if np is not None:
        return _median_strip_np(rgb_bytes, width, height, x0, x1, side)
    return _median_strip_std(rgb_bytes, width, height, x0, x1, side)


def sample_pair(rgb_bytes, width, height, state):
    """Return smoothed (left, right) edge-weighted median colors as
    integer (R,G,B) tuples.

    left = edge-weighted median of columns [0, width//5); right = of
    columns [4*(width//5), width). Within each strip the column weight
    falls linearly from 1.0 at the screen edge to 0.0 at the strip's inner
    boundary, so each side leans toward the color nearest its screen edge.
    The middle 60% is ignored. A dim screen-edge margin (video bars) is
    skipped first when the strip is clearly brighter (see module docstring).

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
    left_raw = _region_color(rgb_bytes, width, height, 0, edge, "left")
    right_raw = _region_color(rgb_bytes, width, height, 4 * edge, width, "right")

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

        # Case 8 (pillarbox bars): a video with black bars at both screen
        # edges must report the content color, not black. Left strip: cols
        # 0..99 black, 100..199 content (80,120,90); right strip mirrored;
        # the middle is an ignored sentinel.
        w8, h8 = 1000, 300
        edge8 = w8 // 5  # 200
        black8 = b"\x00\x00\x00"
        content8 = b"\x50\x78\x5a"     # (80, 120, 90), luma 120: bright
        sentinel8 = b"\x7b\x2d\x43"    # middle, ignored
        row8 = (black8 * 100 + content8 * 100
                + sentinel8 * (w8 - 2 * edge8)
                + content8 * 100 + black8 * 100)
        buf8 = bytearray(row8 * h8)
        left, right = sample_pair(bytes(buf8), w8, h8, {"alpha": 0.3})
        if not close(left, (80, 120, 90)) or not close(right, (80, 120, 90)):
            print(f"FAIL case 8: left={left} right={right}", file=sys.stderr)
            print("expected both strips (80, 120, 90): black bars skipped",
                  file=sys.stderr)
            return 1
        print("PASS case 8: pillarbox black bars skipped, content color wins")

        # Case 9 (relaxed dim margin): the margin is dim but NOT black
        # (luma 53 < 64); a strict black-only threshold would keep it and
        # return the margin color. Content (200, 200, 200) must win on both
        # sides.
        margin9 = b"\x32\x32\x35"      # (50, 50, 53), luma 53: dim, not black
        content9 = b"\xc8\xc8\xc8"     # (200, 200, 200)
        row9 = (margin9 * 100 + content9 * 100
                + sentinel8 * (w8 - 2 * edge8)
                + content9 * 100 + margin9 * 100)
        buf9 = bytearray(row9 * h8)
        left, right = sample_pair(bytes(buf9), w8, h8, {"alpha": 0.3})
        if not close(left, (200, 200, 200)) or not close(right, (200, 200, 200)):
            print(f"FAIL case 9: left={left} right={right}", file=sys.stderr)
            print("expected both strips (200, 200, 200): dim margin skipped",
                  file=sys.stderr)
            return 1
        print("PASS case 9: dim (non-black) margin skipped when content is bright")

        # Case 10 (brightness guard): the left strip is dark (40,40,40)
        # with a thin bright band (25 of 200 columns = 12.5% < 25%): the
        # guard keeps today's behavior, so the dark color stays. Right
        # strip all dark: guard off (0% bright).
        dark10 = b"\x28\x28\x28"       # (40, 40, 40), luma 40: dim
        bright10 = b"\xc8\xc8\xc8"     # (200, 200, 200)
        row10 = (dark10 * 150 + bright10 * 25 + dark10 * 25
                 + sentinel8 * (w8 - 2 * edge8)
                 + dark10 * edge8)
        buf10 = bytearray(row10 * h8)
        left, right = sample_pair(bytes(buf10), w8, h8, {"alpha": 0.3})
        if not close(left, (40, 40, 40)) or not close(right, (40, 40, 40)):
            print(f"FAIL case 10: left={left} right={right}", file=sys.stderr)
            print("expected both strips (40, 40, 40): bright band below the "
                  "25% guard", file=sys.stderr)
            return 1
        print("PASS case 10: bright minority below 25% guard keeps dark strip")

        # Case 11 (sliver tolerance): a thin (2 px) bright UI sliver at each
        # screen edge must NOT stop the dim-run skip - the window starts at
        # the first WIDE bright run. Left strip: cols 0..3 black, 4..5 sliver
        # (255,255,255, run of 2 < BORDER_MIN_RUN), 6..49 dim (40,40,40),
        # 50..99 black, 100..199 content (80,120,90); right strip mirrored;
        # middle an ignored sentinel. Under the old first-bright-column rule
        # the window would start at col 4 and the median would land in the
        # black run, so this case fails without the wide-run rule.
        sliver11 = b"\xff\xff\xff"
        dim11 = b"\x28\x28\x28"
        row11 = (black8 * 4 + sliver11 * 2 + dim11 * 44 + black8 * 50
                 + content8 * 100
                 + sentinel8 * (w8 - 2 * edge8)
                 + content8 * 100 + black8 * 50 + dim11 * 44
                 + sliver11 * 2 + black8 * 4)
        buf11 = bytearray(row11 * h8)
        left, right = sample_pair(bytes(buf11), w8, h8, {"alpha": 0.3})
        if not close(left, (80, 120, 90)) or not close(right, (80, 120, 90)):
            print(f"FAIL case 11: left={left} right={right}", file=sys.stderr)
            print("expected both strips (80, 120, 90): thin edge sliver must "
                  "not block the skip", file=sys.stderr)
            return 1
        print("PASS case 11: thin edge sliver skipped, window starts at wide run")

        # Case 12 (video mode, dark scene): bars + medium-dark content. The
        # brightness guard cannot decide (every column luma < 64: dock 40,
        # bar 0, content 35), so video mode decides by shape: the 50-wide
        # black run is a bar run, the 150 remaining columns (dock + content)
        # carry the ramp. Left: the dock (40,40,40) sits at the screen edge
        # and wins the ramp (its 50 of 150 positions carry 6225/11175 ~ 55.7%
        # of the weight, over half), glow lifts 40 -> 90. Right: only the
        # content (30,35,30) remains, glow lifts 35 -> 90 (30*90/35 = 77.1).
        dock12 = b"\x28\x28\x28"          # (40, 40, 40), luma 40: dim
        dark_content12 = b"\x1e\x23\x1e"  # (30, 35, 30), luma 35: dim
        row12 = (dock12 * 50 + black8 * 50 + dark_content12 * 100
                 + sentinel8 * (w8 - 2 * edge8)
                 + black8 * 100 + dark_content12 * 100)
        buf12 = bytearray(row12 * h8)
        left, right = sample_pair(bytes(buf12), w8, h8, {"alpha": 0.3})
        if not close(left, (90, 90, 90)) or not close(right, (77, 90, 77)):
            print(f"FAIL case 12: left={left} right={right}", file=sys.stderr)
            print("expected left=(90, 90, 90) right=(77, 90, 77): video mode "
                  "excludes the bar run, glow lifts the dark median",
                  file=sys.stderr)
            return 1
        print("PASS case 12: dark scene + bars -> video mode, glow floor")

        # Case 13 (video mode, sparse content): a 160-wide bar run leaves
        # only 40 of 200 columns (20% < CONTENT_MIN_FRAC): the strip is a
        # dark room / black screen, video mode does not engage and the old
        # guard also fails (20% bright < 25%), so both strips stay dark.
        row13 = (black8 * 160 + content8 * 40
                 + sentinel8 * (w8 - 2 * edge8)
                 + content8 * 40 + black8 * 160)
        buf13 = bytearray(row13 * h8)
        left, right = sample_pair(bytes(buf13), w8, h8, {"alpha": 0.3})
        if not close(left, (0, 0, 0)) or not close(right, (0, 0, 0)):
            print(f"FAIL case 13: left={left} right={right}", file=sys.stderr)
            print("expected both strips (0, 0, 0): bars leave < 25% content",
                  file=sys.stderr)
            return 1
        print("PASS case 13: bars + sparse content stay dark (no video mode)")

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
