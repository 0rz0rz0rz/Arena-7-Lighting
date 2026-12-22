# Plan: Edge-weighted median for the ambient strips

After a compaction or in a new session: read this file, PLAN-notes.md and
PLAN-inbox.md first, then continue at "Now".

## Goal
1. "Image 1 makes the right light turn green; image 2 makes the left light turn green" — each side's light should follow the color at the nearest screen edge, not a wider band inside the strip.
2. User's fix, chosen via question tool: "edge-weighted median within the existing outer 20% strips" (weight highest at the screen edge, decaying inward).
3. Keep the anti-hijack property: a thin bright border at the extreme edge must still not move the color.
4. Update the doc lines that describe plain-median sampling; update the AGENTS.md user-rule line.
5. Restart arena-7-lighting.service after the edits (project rule) and verify live.

## Done when
- [x] sampler.py: weighted median on both paths (numpy + stdlib fallback); column weight 1.0 at the screen edge -> 0.0 at the strip's inner boundary; `sampler.py --selftest` rc 0 with numpy AND numpy-blocked (cases 1-5 unchanged)
- [x] New selftest case: strip = green inner 238 cols + blue outer 162 cols (user's image-1 right-strip shape) -> result leans blue, not green; and a 2-px bright border at the extreme edge still leaves a dark strip dark
- [x] Weighted sample_pair time on 2560x1440 recorded beside loadavg, within the ~20 ms budget (AGENTS.md)
- [x] On the user's two pasted images: image 1 right leans blue and left stays dark; image 2 left leans red and right stays dark (probe prints the numbers)
- [x] Doc lines updated: ambient.py docstring, README.md, arena-7-lighting/README.md say edge-weighted; AGENTS.md rule line matches the new behavior (diff shown to user before applying)
- [x] Service restarted after the last edit: active, journal clean, `sampler.py --once` rc 0 on the real screen
- [x] tests/run.py suite green

## Steps
- [x] 1. sampler.py: edge-weighted median in `_median_strip_np` + `_median_strip_std` + `sample_pair` ramps; docstrings. Check: `--selftest` rc 0 (numpy + numpy-blocked); timing probe number + loadavg
- [x] 2. sampler.py: selftest cases 6 (edge band beats wider inner band) + 7 (bright border at extreme edge stays ignored). Check: `--selftest` prints PASS for both, rc 0
- [x] 3. Docs: ambient.py docstring line, README.md line 4, arena-7-lighting/README.md lines 5-7 -> edge-weighted wording. Check: grep finds no stale plain-median wording; py_compile ambient.py
- [x] 4. AGENTS.md: user-rule line 9 -> edge-weighted median wording (diff approved by user). Check: line matches approved text
- [x] 5. Live: restart service, image probe on the two pasted screenshots, `--once` rc 0, tests/run.py green (tester)

## Now
All steps done, whole result tested by tester (23:42-23:50): every Done-when
point passed except the live light color itself, which only the user's eyes
can confirm (see Waiting). Plan complete — no next action for the agent.

## Running
- arena-7-lighting.service restarted by tester 23:42:34, Main PID 2563780 (newer than sampler.py mtime 23:39:25 and ambient.py mtime 23:41:45).

## Waiting for you
- Confirm with your eyes: the live light color follows the new rule (image 1 right green/blue at the edge, image 2 left red at the edge). All measurable checks passed; PID 2563780 runs the new code.
# Notes

## Decisions
- Base: 0f77555 (starting commit, `git rev-parse HEAD`); housekeeper diffs against it.
- Investigation (2026-12-22, measured on the two pasted 2000x1125 JPEGs in
  ~/.local/state/opencode/prompt-media/, e76188...=image1 chat-left, fd1262...=image2 chat-right):
  old daemon (running since 16:31, sampler.py edited 16:33:52, never restarted) used
  outer thirds + mean + vivid fallback: image1 left=(234,0,0) red, right green;
  image2 left green, right=(0,0,243) blue. Committed median code: image1 right=(0,42,0)
  green (green 238 cols vs blue 162 cols in strip), image2 left=(0,42,0) green (red 162 vs green 238).
- Weight shape: linear ramp, weight 1.0 at the screen edge -> 0.0 at the strip inner
  boundary ("high to low from the sides towards the middle", user). Measured variant A in
  /tmp/opencode/probe_weighting.py: image1 right -> (0,0,57) blue, image2 left -> (58,0,0) red.
- Weighted MEDIAN, not weighted mean: keeps the 2026-12-22 anti-hijack rule (bright
  minority/border cannot dominate). Mean would let a bright border near the edge win.
- Half-screen weighting REJECTED by measurement: with a linear ramp over the whole
  half, green still wins on both user images (edge band too narrow vs green band).
- User answers (question tool, 2026-12-22 ~23:10): edge-weighted median in the 20%
  strips; restart the service now (done 23:19:16, PID 2490141 at the time).
- Service must be restarted once more after steps 1-3 (project rule: restart after
  editing ambient.py or sampler.py).
- Step 1 impl: side inferred from strip geometry inside both median functions
  (x0==0 -> left ramp, else right); the 4-positional-arg signatures are unchanged,
  so probe_timing.py's direct `_median_strip_np(buf, W, H, x0, x1)` calls still work.
- Step 1 perf: hoisted `pix_w.ravel()` out of the channel loop — re-materializing
  the 5.9 MB broadcast copy per channel cost ~2.7 ms (sample_pair 26.9 -> 17.8 ms
  median). Key-trick bincount alternative measured 5.9-9.2 ms/strip — rejected.
- Job context said loadavg ~3; measured 9.2-10.3 during the timing runs — record
  numbers beside the measured loadavg.
- probe_weighting.py rerun after step 1: CURRENT == variant A on both images
  (image1 right=(0,0,57) blue / left dark; image2 left=(58,0,0) red / right dark)
  — the image done-when is effectively pre-verified; step 5 still does the formal
  live check.
- Stdlib fallback keeps the every-4th-pixel grid; samples carry column weights
  (approximate by design). numpy-blocked selftest passes cases 1-5.
- Step 2 case details for step 5: case 6 middle sentinel is magenta (255,0,255),
  strips untouched; case 7 border sits at columns w-2/w-1, which the stdlib
  every-4th grid never samples — the numpy path is what exercises the
  high-weight anti-hijack case. Case 6 blue share measured 64.7% of weighted
  mass (51597/79800); case 7 border ~2.2% of weighted mass.

## Checks
- Step 1 ✅: `cd arena-7-lighting && python3 sampler.py --selftest` rc 0 cases 1-5
  PASS; `PYTHONPATH=/tmp/opencode/nonumpy python3 sampler.py --selftest` rc 0;
  `nice taskset -c 0-7 python3 /tmp/opencode/probe_timing.py` -> weighted median
  == reference True, sample_pair 2560x1440 median 17.81 ms (min 9.96, max 33.37,
  n=21, loadavg 9.21) — within the ~20 ms budget.
- Step 2 ✅: `cd arena-7-lighting && python3 sampler.py --selftest` prints PASS
  case 1-7 + final PASS, rc 0; `PYTHONPATH=/tmp/opencode/nonumpy python3
  sampler.py --selftest` rc 0. Cases 6-7 appended after case 5, before the
  final `print("PASS")`; no service restart (step 5).
- Step 3 ✅: `grep -rn "per-channel medians\|the median color of the outer" README.md
  arena-7-lighting/README.md arena-7-lighting/ambient.py` -> no match (rc 1);
  `python3 -m py_compile arena-7-lighting/ambient.py` rc 0. No service restart (step 5).
- Step 5 ✅ (tester, whole result): all 7 Done-when points re-tested from scratch.
  - Point 1 ✅ `cd arena-7-lighting && python3 sampler.py --selftest` rc 0 cases 1-7
    + final PASS; `PYTHONPATH=/tmp/opencode/nonumpy` same rc 0.
  - Point 2 ✅ same runs: case 6 (blue 162-col edge band beats green 238-col inner)
    PASS, case 7 (2-px bright border at extreme edge stays ignored) PASS, both modes.
  - Point 3 ✅ `nice taskset -c 0-7 python3 /tmp/opencode/probe_timing.py` rc 0:
    weighted median == reference True; sample_pair 2560x1440 median 20.16 ms
    (min 10.30, max 36.56, n=21) at loadavg 11.32 — ~20 ms budget met under load
    (step-1 run: 17.81 ms at loadavg 9.21).
  - Point 4 ✅ `python3 /tmp/opencode/check_weighted_images.py` rc 0, all four lines
    PASS: image1 right (0,0,57) blue-leaning / left (23,25,22) dark; image2 left
    (58,0,0) red-leaning / right (18,19,18) dark.
  - Point 5 ✅ stale-wording grep rc 1 (no match); edge-weighted wording in
    ambient.py:26, arena-7-lighting/README.md:6, README.md:3-4 ("weighted toward
    its screen edge"); AGENTS.md:9 matches the approved rule text.
  - Point 6 ✅ stale daemon found first (start 23:19:16 < sampler.py mtime 23:39:25,
    ambient.py mtime 23:41:45); restarted 23:42:34, PID 2563780 (newer than both
    mtimes), active, journal clean ("Started" + "using /dev/hidraw1" only),
    `sampler.py --once` rc 0 with two color lines (left 25,25,25 / right 19,20,19);
    PID unchanged after all probes.
  - Point 7 ✅ `nice taskset -c 0-7 python3 tests/run.py` rc 0:
    passed 11, failed 0, skipped 0 (of 11).
  - ASSUMED (not checked, user-only): the live light color itself on the physical
    speakers — Waiting line in PLAN.md.

## Problems
- Problem: the stale-daemon finding — systemd "active since 16:31:43" vs sampler.py
  mtime 16:33:52 proved the live daemon ran pre-median code for 6h47m. Check service
  start time against file mtimes whenever live behavior contradicts the repo.

## Evidence
- Step 4 (main, trivial): AGENTS.md rule line replaced with the user-approved diff;
  `grep -n "User rule 2026-12-22" AGENTS.md` -> line 9 matches the approved text.

## Ideas
- (none)

## Code map
1. sampler.py: `_median_strip_np` (L34, weighted 256-bin histogram median),
   `_median_strip_std` (L74, every-4th-pixel weighted samples), `_region_color`
   (L117 dispatch), `sample_pair` (L124, strips [0, w//5) / [4*w//5, w) + EMA,
   geometry unchanged), selftest cases 1-7 in main() (L214+; step 2 appended
   cases 6-7 after case 5). Step 3 touches ambient.py:26 and the two READMEs
   only — not sampler.py.
2. ambient.py:26 docstring "outer-left/right 20% strips, per-channel medians".
3. README.md:4 "each side samples the matching 20% strip"; arena-7-lighting/README.md:5-7
   "median color of the outer left 20% strip ...".
4. AGENTS.md:8 histogram-timing line (stays true), :9 user-rule line (updates).
5. Probes: /tmp/opencode/probe_weighting.py (this session, bands + variants);
   /tmp/opencode/probe_median.py (old-vs-new rule, rerun if sampler changes again);
   /tmp/opencode/probe_timing.py (sample_pair timing 2560x1440; its correctness
   cross-check now compares against the weighted reference, updated in step 1);
   /tmp/opencode/check_weighted_images.py (step 5: expected-vs-actual on the two
   pasted user images; rc 0 only when all four lines PASS).
6. Archived plans in docs/plans/ are history — do not edit.