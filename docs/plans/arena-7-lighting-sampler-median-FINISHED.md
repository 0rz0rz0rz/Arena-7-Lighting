# Plan: Tone down brightest-color fallback, scan outer 20%

After a compaction or in a new session: read this file and PLAN-inbox.md first,
then continue at "Now".

## Goal
1. "tone down the effect of the brightest color gets priority when there are not much color on the screen, with mic bright window border the colors flash often or do not represent the median color of my screens edges"
2. "also change it from the left and right 1/3 to the left and right 20% of the screen that gets scanned"

## Done when
- [x] Sampler scans the outer 20% each side (left [0, W//5), right [4*W//5, W)); middle ignored
- [x] Region color = per-channel median of ALL pixels in the strip; mean + vivid-bin fallback + dark trigger + floor all removed; a minority bright border never moves the median
- [x] Competing bright colors no longer make the output flip between frames (probe numbers, /tmp/opencode)
- [x] `sampler.py --selftest` PASS rc 0, with numpy and with numpy blocked
- [x] Docs updated: README.md, arena-7-lighting/README.md, ambient.py docstring say 20% + median; no stale "third"/"vivid" text
- [x] `sample_pair` median time <= ~20 ms on 2560x1440 (loadavg reported); `ambient.py --no-device --seconds 2` rc 0; py_compile rc 0
- [x] Service restarted by main session; live `--once` prints colors

## Steps
- [x] 1. sampler.py: outer 1/3 -> outer 20% (W//5), module docstring, selftest case 1 geometry. Check: `--selftest` rc 0
- [x] 2. sampler.py: mean+vivid fallback -> per-channel median of all strip pixels (numpy: exact via 256-bin histogram; stdlib: sampled median); delete bins/floor/trigger. Check: `--selftest` rc 0 numpy + blocked, case 2 rewritten (border no longer hijacks), median case added; sample_pair <= ~20 ms + loadavg
- [x] 3. Probe script: old-vs-new on synthetic dark+border frames (steady, pulsing, competing colors). Check: probe prints numbers; new output stable, no flips
- [x] 4. Docs: README.md, arena-7-lighting/README.md, ambient.py docstring. Check: grep clean
- [x] 5. Main session: restart service, live `--once` + `--no-device` check

## Now
Step 5 done (2026-12-22, main session): service restarted and active on /dev/hidraw1; live `--once` rc 0; `--no-device` rc 0. All Done-when ticked from Notes step checks + main-session report. Job finished; housekeeping archived this plan 2026-12-22.
Running: none.

# Notes

## Decisions
- 2026-12-22 user chose: region color = per-channel median of ALL strip pixels. Mean, vivid-bin fallback, DARK_MEAN_MAX trigger, presence floor: all deleted. Reason: user wants "median color of the screen edges"; a thin bright border must never hijack or flash. (Earlier bright-pixel-median idea superseded.)
- numpy median must stay fast: exact per-channel median via 256-bin histogram (bincount+cumsum+searchsorted), not np.median (6x737k elements would blow the ~20 ms budget). Stdlib path: median of every-4th-pixel sample, same as old stdlib sampling.
- 20% = width // 5; left [0, edge), right [4*edge, width). (done in step 1)
- Selftest: case 1 (20% geometry) unchanged; case 2 rewritten -> dark + small red block stays dark (no hijack); cases 3-4 semantics hold (median of uniform = value); add median-representativeness case (majority (30,40,50) + 30% bright red -> median = majority).
- Service restart is main session's job (AGENTS.md), after steps pass.

## Ideas
(none open)

## Problems
- Old vivid score = count x (max-min)/255: a tinted dark background bin (huge count) beats a bright border; border only wins on zero-spread backgrounds. Probes /tmp/opencode/probe_vivid{,2,3}.py show old outputs.
- Flashing mechanism: argmax flips between competing bins + mean hovering at DARK_MEAN_MAX + pulsing border. Median fixes flips; literal on/off blinking of the border still follows the screen (told user; smoothness slider softens).

## Code map
1. sampler.py (post step 2): `_median_strip_np` (exact 256-bin histogram median), `_median_strip_std` (every-4th-pixel sample median), `_region_color` (dispatch), `sample_pair` (EMA), selftest cases 1-5 in main(). No mean/vivid code remains.
2. ambient.py:26 docstring "outer-left/right third means". README.md:4 "matching third". arena-7-lighting/README.md:6-8 "outer left third"/"most prominent vivid color".
3. Service: arena-7-lighting.service (user), config fps=30 smoothness=30 (alpha 0.335), zones 1+3 ambient. Tests dir = GUI host tests, no sampler tests.

## Step 2 check
- `python3 sampler.py --selftest` rc 0 (5 cases + PASS, numpy); `PYTHONPATH=/tmp/opencode/nonumpy python3 sampler.py --selftest` rc 0 (stub numpy.py raises ImportError); `python3 -m py_compile sampler.py` rc 0; grep for DARK_MEAN_MAX|MIN_BIN|vivid|mean|ThreadPool: no matches. Timing (/tmp/opencode/probe_timing.py, nice taskset -c 0-7): sample_pair 2560x1440 median 5.95 ms (min 5.57, max 9.92, n=21) at loadavg ~14/16 cores; histogram median == np.median exactly on random strips.

## Step 3 check
- `nice taskset -c 0-7 python3 /tmp/opencode/probe_median.py` rc 0, OVERALL PASS. S1 old (255,0,0) hijack vs new (8,8,8); S2 old R-swing 143 (112..255) vs new swing 0; S3 old (255,0,0) vs new (30,40,50); S4 new (240,200,90) glow kept, old mean (170,142,65); S5 both sane (new = exact majority).

## Step 4 must know
- Docs targets: ambient.py:26, README.md:4, arena-7-lighting/README.md:6-8; grep "third"/"vivid"/"mean" clean after.

## Step 4 check
- From project root: `grep -rin "third\|vivid\|prominent" README.md arena-7-lighting/README.md arena-7-lighting/ambient.py` no matches (rc 1); `grep -in "mean" arena-7-lighting/ambient.py README.md arena-7-lighting/README.md` no matches (rc 1); `python3 -m py_compile arena-7-lighting/ambient.py` rc 0. Archived plans under docs/plans/ still say "third"/"vivid" — historical records, intentionally not rewritten.
- Probe /tmp/opencode/probe_median.py (old rule embedded from git 26bdd1e, 20% geometry, EMA 0.335) — rerun it if sampler changes again.
- Probe base is neutral (8,8,8), not (8,10,16): a tinted bg bin outscores a thin border in the OLD scoring, so hijack/oscillation needs zero spread (confirmed by scratch runs).
