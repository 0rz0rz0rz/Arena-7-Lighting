# Plan: 50/50 sampler with center-to-edge weight peak

After a compaction or in a new session: read this file, PLAN-notes.md and
PLAN-inbox.md first, then continue at "Now".

## Goal
1. User: "drop the black bar recognision, it does not work that great. lets
   try sampling of 50/50 of the screen, with higher weighting frim the center
   to the outside"
2. User: "maybe start with 10% in the middle peak on the way towards the edge
   and dropooff towards the edge again. so that the edge is noth the maximum"
   -> confirmed in question: peak near the edge, 10% in from the edge,
   dropping over the last 10%.
3. User: "Keep the floor" — the min-glow lift stays, now unconditional.

## Done when
- [x] sampler.py carries no bar/border recognition: no BORDER_*/BAR_*/
  CONTENT_MIN_FRAC constants, no _skip_dim_margin_*/_video_keep_* functions
  (grep clean).
- [x] Left = columns [0, W//2), right = [W//2, W); per half the weight runs
  piecewise-linear 0.1 at the screen center -> 1.0 at 10% in from the edge
  -> 0.1 at the screen edge; the edge is not the maximum.
- [x] Glow floor: a raw median with 0 < max channel < 90 is scaled to 90
  (hue kept) before the EMA; pure black stays black.
- [x] Selftest passes on the numpy path AND the stdlib twin (numpy=None):
  half split, outer weighting beats inner, edge sliver no hijack, glow lift,
  gray unchanged, profile unit check.
- [x] sample_pair median <= 20 ms on 2560x1440 (probe exit 0; loadavg and
  the row stride used recorded beside the number).
- [x] arena-7-lighting.service restarted; stale-daemon check passes (start
  newer than sampler.py and ambient.py mtimes); `sampler.py --once` prints
  two color lines.
- [x] Live probe: ~15 captures over ~30 s, every capture succeeds, colors
  printed for the user to judge.

## Steps
- [x] 1. Rewrite sampler.py: drop bar/border detection; half geometry + new
  weight profile; unconditional glow floor; rewrite the selftest cases.
  Check: `cd arena-7-lighting && python3 sampler.py --selftest` -> every
  case PASS + final PASS, exit 0; stdlib-twin run (numpy=None) -> same.
- [x] 2. Adapt .probes/border_timing.py to the new sampler (pillarbox sanity
  + timing) and run `nice taskset -c 0-7 python3 .probes/border_timing.py`;
  if the median exceeds 20 ms add/tune a row stride in sampler.py until
  inside budget. Check: probe exit 0, median <= 20 ms, loadavg + stride
  recorded.
- [x] 3. Restart the daemon and live-check: systemctl --user restart; stat
  mtime vs ExecMainStartTimestamp; sampler.py --once. Check: start newer
  than both mtimes; two color lines printed.
- [x] 4. Adapt .probes/live_stability.py (no bar-state logic): ~15 captures
  over ~30 s printing left/right + max channel. Check: exit 0, ~15 lines.

## Now
Done: steps 1-4 finished and checked; the user confirmed the live feel
("seems great for now") and asked for commit and push. Housekeeping done:
both READMEs + AGENTS.md fixed (stale border/20%-strip text replaced),
no code problems, timing re-verified 11.66 ms at stride 4. Archived
after housekeeping; commit + push follow.

## Running
- none — ambient.py pid 1159190 (arena-7-lighting.service) keeps
  running: the user's lighting service, start newer than sampler.py
  (housekeeper check).

## Waiting for you
- Resolved 2026-12-23: live feel test — the user says it seems great;
  no tuning needed.
- Resolved 2026-12-23: commit and push — the user asked for both.
# Notes

## Decisions
- Base: 4f26f52 (clean tree); the housekeeper diffs the job against it.
- Old job (bar-geometry video mode) cancelled by the user 2026-12-23
  ("drop the black bar recognision"); plan archived at
  docs/plans/arena-7-lighting-bar-geometry-video-mode-CANCELLED.md; its
  notes live in the git history (PLAN-notes.md at 4f26f52).
- Weight profile per half-screen, t = fraction from the screen center (0)
  towards the screen edge (1), piecewise linear through (0, 0.1),
  (0.9, 1.0), (1.0, 0.1): constants WEIGHT_MID=0.1, WEIGHT_PEAK=1.0,
  PEAK_POS=0.9, WEIGHT_EDGE=0.1. Undo: change the constants.
  Source: user "start with 10% in the middle peak on the way towards the
  edge and dropooff towards the edge again. so that the edge is noth the
  maximum" + chose the "near the edge" option (peak 10% in, drop over the
  last 10%).
- Geometry: left = columns [0, W//2), right = [W//2, W); the middle is no
  longer ignored. Odd width: left takes W//2, right the remainder.
- Glow floor kept, now unconditional (user: "Keep the floor"):
  GLOW_MIN_MAX=90, raw median with 0 < max channel < 90 scaled to 90
  (hue kept) before the EMA; pure black stays black. Accepted change: a
  dim-but-nonzero screen now lifts (old code kept dim strips dark without
  bar geometry).
- Removed: BORDER_LUMA, BORDER_MIN_BRIGHT_FRAC, BORDER_MIN_RUN, BAR_MEAN,
  BAR_MIN_RUN, CONTENT_MIN_FRAC, _skip_dim_margin_np/_std,
  _video_keep_np/_std and the col_luma passes that fed them. Kept:
  _glow_lift (unconditional now), 256-bin histogram median, EMA smoothing,
  capture_ppm/parse_ppm, --once/--selftest CLI. ambient.py untouched
  (sample_pair signature and state keys unchanged).
- Perf risk: 50/50 = 2.5x the pixels of the old 40% total; old median
  16.3-17.8 ms vs the 20 ms budget -> stride-1 expected ~40 ms. Row-stride
  knob in the numpy histogram pass (2 or 4) if over budget; the stdlib
  path already strides rows by 4. Record the chosen stride + loadavg.
- Pillarbox math (why bars need no detection now): a 256-col bar on 2560
  covers the outer 20% of each half and carries ~27% of the half's total
  weight (< 50%), so the content color still wins the weighted median.
  Bars wider than ~450 cols on 2560 would still dominate - watch in the
  live check.
- Selftest rewrite: old cases 1-13 encoded 20% strips + edge ramp + bar
  skips; new cases cover half split, profile direction (peak-zone color
  beats a dimmer inner majority), thin edge sliver no hijack, glow lift +
  pure black stays black, gray >= 90 unchanged, profile unit check, EMA
  convergence. numpy path and stdlib twin (numpy=None) must agree.
- AppImage bundle keeps a copy of sampler.py (build-appimage.sh); NOT
  rebuilt in this job - the daemon is the live path. Rebuild only on ask.

## Checks
- Step 1 (2026-12-23, implementer report): `python3 sampler.py --selftest`
  -> 8 PASS case lines (1, 1b, 2-7) + final PASS, exit 0; stdlib twin
  (/tmp/opencode/stdlib_twin_probe.py, numpy=None) -> same, exit 0; grep
  clean: no BORDER_*/BAR_*/CONTENT_MIN_FRAC/_skip_dim_margin/_video_keep in
  sampler.py; sampler.py -576/+228; ambient.py imports clean. ASSUMED:
  numpy path stride 1, no stride knob yet (step 2 adds one if > 20 ms);
  case-2 fixture peak band ~60% of weight, verified numerically. Live
  --once/daemon NOT checked (headless) -> steps 3-4.
- Step 2 (2026-12-23, implementer report): stride-1 median 68.37 ms FAIL
  (loadavg 11.25); ROW_STRIDE=4 added to _median_half_np (rows only) ->
  median 13.51 ms (min 10.74, mean 14.17, n=200, loadavg 10.34), exit 0;
  sanity PASS (content (90,140,100) both sides, bars ~27% weight,
  weighting alone); selftest all PASS exit 0 both paths. ASSUMED: 32%
  margin holds at loadavg ~10; no low-load re-measure.
- Step 3 (2026-12-23, main shell): restart 15:47:38 CET, ActiveState=
  active; start 15:47:38 > sampler.py mtime 15:45:47 > ambient.py
  2026-12-22 23:41:45 (stale check passes); `sampler.py --once` printed
  left 83,90,90 / right 86,90,90 (both max=90: the glow floor is lifting a
  dim screen); journal tail Stopping/Stopped/Started + using /dev/hidraw1,
  clean. The 15:15:47 "grim timed out" skip line is from the OLD pid and
  predates the restart.
- Step 4 (2026-12-23, implementer rewrite + main full run): probe
  rewritten — 15 captures, 2 s apart, fresh state per capture (raw
  medians), no bar logic; smoke 3 captures OK in the subagent (exit 0);
  main full run `/usr/bin/python3 .probes/live_stability.py` exit 0, PASS
  all 15: captures 1-8 left=(86,90,90) right=(64,90,90) (dim screen
  lifted to the floor), 9-10 pure black (screen blanked; black stays
  black by design), 11-15 left=(84,84,90) right=(90,72,90). ASSUMED: the
  black captures were a screen blank, not a sampler failure (capture
  succeeded; black-in is black-out per spec).

## Problems
- none yet

## Ideas
- If wide bars (~450+ cols on 2560) still dominate: move PEAK_POS inward
  or lower WEIGHT_EDGE - constants only, no redesign.

## Code map
1. sampler.py: sample_pair -> _region_color -> _median_half_np (numpy,
   ROW_STRIDE=4 rows) + stdlib twin; _profile_weight(t)/_col_t(n, side) build the
   0.1->1.0@0.9->0.1 ramp; _glow_lift unconditional (before EMA); selftest
   in main().
2. Probes: .probes/border_timing.py (step 2), .probes/live_stability.py
   (step 4) - both adapted from the old job.
3. Daemon: ambient.py run_loop() imports capture_ppm/parse_ppm/
   sample_pair; restart arena-7-lighting.service after sampler edits
   (AGENTS.md rule) and run the stale-daemon check.
