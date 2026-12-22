#!/usr/bin/env python3
"""Screen sampler for Arena ambient lighting.

Captures the screen with grim (PPM/P6), averages the OUTER LEFT and RIGHT
third of the display (the middle third is ignored), and smooths across
calls with an exponential moving average.

If a third is nearly dark (every channel of the mean < 64), the sampler
uses that third's most prominent vivid color instead (bins of 5-bit-per-
channel colors scored by count x saturation x value, with a minimum
presence floor), so a small bright window on a dark desktop glows. A
truly black region has no vivid bin and stays dark: no color is invented.

Usage:
  sampler.py --once       capture once, print "left R,G,B" / "right R,G,B"
  sampler.py --selftest   no screen: synthetic buffers, expect PASS

API (used by ambient.py in step 3):
  sample_pair(rgb_bytes, width, height, state) -> ((R,G,B), (R,G,B))
  state: dict with optional "alpha" (EMA factor, default 0.3) and internal
  "prev_left"/"prev_right" keys carrying the previous float colors.
"""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

GRIM_TIMEOUT_S = 2.0

# A region whose mean has every channel below this counts as "dark" and
# gets the prominent-vivid-color fallback (step 12).
DARK_MEAN_MAX = 64
# A color bin must cover at least 1/2000 (0.05%) of the region's pixels to
# count as prominent, so a handful of stray pixels can never win.
MIN_BIN_DIVISOR = 2000
MIN_BIN_PIXELS_FLOOR = 32

try:
    import numpy as np
except ImportError:  # stdlib fallback if numpy ever goes missing
    np = None


def _mean_region(rgb_bytes, width, height, x0, x1):
    """Plain mean of pixels in columns [x0, x1).

    Deliberately a plain mean: we do NOT ignore near-black pixels. Keeping
    dark regions dark preserves the "mood" of that third of the screen.
    """
    if np is not None:
        img = np.frombuffer(rgb_bytes, dtype=np.uint8).reshape(height, width, 3)
        return np.mean(img[:, x0:x1, :], axis=(0, 1)).astype(np.float64)
    # Pure-python fallback (slow, only used if numpy is unavailable).
    sr = sg = sb = 0
    n = (x1 - x0) * height
    stride = width * 3
    for y in range(height):
        row = y * stride + x0 * 3
        for x in range(x0 * 3, x1 * 3, 3):
            base = row + (x - x0 * 3)
            sr += rgb_bytes[base]
            sg += rgb_bytes[base + 1]
            sb += rgb_bytes[base + 2]
    return [sr / n, sg / n, sb / n]


_executor = None


def _get_executor():
    """Lazy shared pool: 8 workers = 6 channel sums + 2 region finishes."""
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=8)
    return _executor


def _region_setup_np(rgb_bytes, width, height, x0, x1):
    """Histogram prep for one region: uint16 keys, per-bin counts, and the
    channels as one contiguous (3, n) block (each row is a bincount weight)."""
    img = np.frombuffer(rgb_bytes, dtype=np.uint8).reshape(height, width, 3)[:, x0:x1]
    q = img >> 3
    key = (q[..., 0].astype(np.uint16) << 10
           | q[..., 1].astype(np.uint16) << 5
           | q[..., 2].astype(np.uint16)).ravel()
    counts = np.bincount(key, minlength=32 * 32 * 32)
    # float32 weights: bincount upcasts to double before accumulating (exact
    # for uint8 channel values), and the smaller input halves that traffic.
    w3 = np.transpose(img, (2, 0, 1)).reshape(3, -1).astype(np.float32)
    return key, counts, w3


def _vivid_from_bins(counts, s_r, s_g, s_b, n_pixels):
    """Prominent vivid color from a finished histogram, or None.

    count x sat x value telescopes to (max channel sum - min channel sum)
    / 255, so scoring never needs per-bin means; only the winner's row is
    divided. Ties and results match the mean-based formula exactly.
    """
    score = (np.maximum(np.maximum(s_r, s_g), s_b)
             - np.minimum(np.minimum(s_r, s_g), s_b)) / 255.0
    floor = max(MIN_BIN_PIXELS_FLOOR, n_pixels / MIN_BIN_DIVISOR)
    score[counts < floor] = 0.0
    best = int(np.argmax(score))
    if score[best] <= 0.0:
        return None
    return [float(c) / counts[best] for c in (s_r[best], s_g[best], s_b[best])]


def _region_colors_np(rgb_bytes, width, height, third):
    """Colors of both outer regions from one histogram pass per region.

    The same bin counts/sums serve the plain mean (sum over all bins is the
    exact integer pixel sum for uint8 data) and the vivid fallback, so the
    dark-region path no longer pays for a second full pass. Everything heavy
    runs in the shared pool: region prep in parallel, channel-sum bincounts
    in parallel (numpy releases the GIL inside bincount), and the mean/vivid
    finish of each region as soon as its own sums are in.
    """
    ex = _get_executor()
    spans = ((0, third), (2 * third, width))
    setups = [ex.submit(_region_setup_np, rgb_bytes, width, height, x0, x1)
              for x0, x1 in spans]
    sum_futures = []
    metas = []
    for (x0, x1), setup in zip(spans, setups):
        # Chain per region: its bincounts start as soon as its prep lands,
        # without waiting for the other region.
        key, counts, w3 = setup.result()
        metas.append((counts, (x1 - x0) * height))
        sum_futures.append([ex.submit(np.bincount, key, w3[c], 32 * 32 * 32)
                            for c in range(3)])

    def finish(futs, counts, n):
        s_r, s_g, s_b = (f.result() for f in futs)
        mean = np.array([s_r.sum() / n, s_g.sum() / n, s_b.sum() / n])
        if max(mean) < DARK_MEAN_MAX:
            vivid = _vivid_from_bins(counts, s_r, s_g, s_b, n)
            if vivid is not None:
                mean = vivid
        return mean

    outs = [ex.submit(finish, futs, counts, n)
            for futs, (counts, n) in zip(sum_futures, metas)]
    return outs[0].result(), outs[1].result()


def _dominant_vivid_std(rgb_bytes, width, height, x0, x1):
    """stdlib path: dict over a grid sample (every 4th pixel), same semantics."""
    bins = {}
    step = 4
    for y in range(0, height, step):
        row = y * width * 3
        for x in range(x0, x1, step):
            base = row + x * 3
            r, g, b = rgb_bytes[base], rgb_bytes[base + 1], rgb_bytes[base + 2]
            key = (r >> 3) << 10 | (g >> 3) << 5 | (b >> 3)
            entry = bins.get(key)
            if entry is None:
                bins[key] = [r, g, b, 1]
            else:
                entry[0] += r
                entry[1] += g
                entry[2] += b
                entry[3] += 1
    sampled = len(range(0, height, step)) * len(range(x0, x1, step))
    min_count = max(MIN_BIN_PIXELS_FLOOR // 4, sampled // MIN_BIN_DIVISOR)
    best, best_score = None, 0.0
    for r, g, b, n in bins.values():
        if n < min_count:
            continue
        r, g, b = r / n, g / n, b / n
        mx = max(r, g, b)
        sat = (mx - min(r, g, b)) / mx if mx > 0 else 0.0
        score = n * sat * (mx / 255.0)
        if score > best_score:
            best, best_score = (r, g, b), score
    return list(best) if best is not None else None


def dominant_vivid(rgb_bytes, width, height, x0, x1):
    """Most prominent vivid color of columns [x0, x1), or None.

    Quantizes to 5 bits per channel, scores each occupied bin by
    count x saturation x value, and requires the bin to cover at least
    1/2000 of the region so stray pixels cannot win. Black bins score 0,
    so a fully dark region returns None (never invent color).
    """
    if np is not None:
        key, counts, w3 = _region_setup_np(rgb_bytes, width, height, x0, x1)
        s_r, s_g, s_b = (np.bincount(key, w3[c], 32 * 32 * 32) for c in range(3))
        return _vivid_from_bins(counts, s_r, s_g, s_b, (x1 - x0) * height)
    return _dominant_vivid_std(rgb_bytes, width, height, x0, x1)


def _region_color(rgb_bytes, width, height, x0, x1):
    """Mean of the region; if it is nearly dark, its prominent vivid color."""
    mean = _mean_region(rgb_bytes, width, height, x0, x1)
    if max(mean) < DARK_MEAN_MAX:
        vivid = dominant_vivid(rgb_bytes, width, height, x0, x1)
        if vivid is not None:
            return vivid
    return mean


def sample_pair(rgb_bytes, width, height, state):
    """Return smoothed (left, right) mean colors as integer (R,G,B) tuples.

    left = mean of columns [0, width//3); right = mean of columns
    [2*(width//3), width). The middle third is ignored.

    rgb_bytes: packed RGB, row-major, width*height*3 bytes.
    state: dict, mutated in place. Keys: "alpha" (float, default 0.3),
    "prev_left"/"prev_right" (float triples from the previous call).
    First call on a fresh state returns the raw means.
    """
    expected = width * height * 3
    if len(rgb_bytes) != expected:
        raise ValueError(
            f"buffer is {len(rgb_bytes)} bytes, expected {expected} "
            f"for {width}x{height} RGB"
        )
    third = width // 3
    if np is not None:
        left_raw, right_raw = _region_colors_np(rgb_bytes, width, height, third)
    else:
        left_raw = _region_color(rgb_bytes, width, height, 0, third)
        right_raw = _region_color(rgb_bytes, width, height, 2 * third, width)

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

        # Case 1 (regression): red|green|blue thirds; middle must be ignored.
        width, height = 2560, 1440
        third = width // 3
        # Row-major image: red outer-left third, green middle, blue outer-right.
        # The middle green third proves the split ignores it.
        row = (b"\xff\x00\x00" * third
               + b"\x00\xff\x00" * (width - 2 * third)
               + b"\x00\x00\xff" * third)
        buf = bytearray(row * height)
        state = {"alpha": 0.3}
        # Run the full pipeline (averaging + EMA) several times; on a constant
        # buffer the EMA converges to the same values, so every call must
        # already report the exact colors.
        for i in range(5):
            left, right = sample_pair(bytes(buf), width, height, state)
            if left != (255, 0, 0) or right != (0, 0, 255):
                print(f"FAIL case 1 at call {i + 1}: left={left} right={right}", file=sys.stderr)
                print("expected left=(255, 0, 0) right=(0, 0, 255)", file=sys.stderr)
                return 1
        print("PASS case 1: red|green|blue thirds, middle ignored")

        # Case 2: dark region + a 40x40 pure-red block -> prominent vivid red.
        w2, h2 = 900, 300
        buf2 = bytearray(b"\x00\x00\x00" * (w2 * h2))
        for y in range(100, 140):
            off = (y * w2 + 50) * 3
            buf2[off:off + 40 * 3] = b"\xff\x00\x00" * 40
        left, right = sample_pair(bytes(buf2), w2, h2, {"alpha": 0.3})
        if not close(left, (255, 0, 0)) or right != (0, 0, 0):
            print(f"FAIL case 2: left={left} right={right}", file=sys.stderr)
            return 1
        print("PASS case 2: dark region + red block -> vivid red")

        # Case 3: uniformly near-black region -> stays dark (mean kept).
        buf3 = bytes((10, 6, 3)) * (w2 * h2)
        left, right = sample_pair(buf3, w2, h2, {"alpha": 0.3})
        if not close(left, (10, 6, 3)) or max(left) >= 20 or right != (10, 6, 3):
            print(f"FAIL case 3: left={left} right={right}", file=sys.stderr)
            return 1
        print("PASS case 3: near-black region stays dark")

        # Case 4: uniform gray (mean >= 64) -> plain mean, no vivid fallback.
        buf4 = bytes((100, 100, 100)) * (w2 * h2)
        left, right = sample_pair(buf4, w2, h2, {"alpha": 0.3})
        if left != (100, 100, 100) or right != (100, 100, 100):
            print(f"FAIL case 4: left={left} right={right}", file=sys.stderr)
            return 1
        print("PASS case 4: bright gray region keeps plain mean")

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
