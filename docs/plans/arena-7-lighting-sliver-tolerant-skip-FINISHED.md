Mode: autonomous
# Plan: Sliver-tolerant border skip

After a compaction or in a new session: read this file, PLAN-notes.md and
PLAN-inbox.md first, then continue at "Now".

## Goal
1. User: "seems that this is not enough, maybe try the left and right 1/3
   instead of 1/5?" — verified on their frame: 1/3 alone still returns
   (15,15,15); the real culprit is a 2 px teal sliver at the screen edges
   (cols 8..9 / 2550..2551, luma ~210) that halts the contiguous dim-run
   skip, leaving the black bar in the window.
2. Make the border skip start the window at the first WIDE bright run
   (>= BORDER_MIN_RUN columns) so thin bright slivers at the edge cannot
   block it. Keep 1/5 strips.

## Done when
- [x] A synthetic sliver frame (2 px bright line at each edge, dim dock,
  black bar, wide bright content) samples the content color on both sides
  (new selftest case 11; fails under the old first-bright-column rule).
- [x] The user's real screenshot frame samples non-black video colors on
  both sides through the new sample_pair (probe numbers recorded).
- [x] All 10 existing selftest cases still pass.
- [x] sample_pair on 2560x1440 median <= 20 ms (probe rerun, loadavg
  recorded beside the number).
- [x] arena-7-lighting.service restarted; stale-daemon check passes;
  `sampler.py --once` prints two color lines.

## Steps
- [x] 1. Sliver-tolerant skip in sampler.py (numpy + stdlib twins, constant
  BORDER_MIN_RUN) plus selftest case 11. Check: selftest prints PASS with
  all 11 cases.
- [x] 2. Rerun .probes/border_timing.py. Check: median <= 20 ms, loadavg
  recorded.
- [x] 3. Real-frame probe .probes/user_frame_check.py on the pasted
  screenshot: print left/right through sample_pair. Check: both sides
  max channel >= 50, exit 0.
- [x] 4. Restart daemon and live check: systemctl --user restart; stat
  mtime vs ExecMainStartTimestamp; sampler.py --once. Check: start newer
  than both mtimes; two color lines printed.

## Now
Housekeeping done 2026-12-23: every Done-when point re-verified by command
(selftest 11 PASS, real-frame probe, timing probe, live `--once`, stale check),
README + AGENTS.md border wording fixed to the wide-run rule, plan archived to
docs/plans/arena-7-lighting-sliver-tolerant-skip-FINISHED.md. Nothing left but
the user's own test, which gates commit and push.

## Running
- none: housekeeper finished, no probe or dev server left. arena-7-lighting.service
  keeps running (the user needs the live light path).

## Waiting for you
- Waiting: your test of the change; commit and push follow only after your
  word (autonomous mode commits and pushes nothing).

## Decisions
- Base: aa93a5e (starting commit, `git rev-parse HEAD`); the working tree
  already carries the uncommitted border-aware-strips job from before this
  plan (sampler.py, README.md, AGENTS.md), so a diff against Base shows both
  jobs. The housekeeper of that job archived it under docs/plans/.
- Auto: keep 1/5 strips (user proposed 1/3; measured on their frame with the
  sliver fix: 1/5 -> (61,65,55)/(121,137,147), 1/3 -> (59,63,56)/(115,129,121)
  — no meaningful gain). Undo: set the strip edge to width//3.
- Auto: BORDER_MIN_RUN = 8 columns for the wide bright run (sliver is 2 px;
  dock's brightest run is 6). Undo: change the constant.
- Measured on the user's frame (2560x1440 screenshot): old skip windows
  L(8,512) R(2048,2552) -> (0,0,0); wide-run skip L(275,512) R(2048,2323)
  -> (61,65,55)/(121,137,147) for k=8/16/32 alike.
- The sliver is a UI accent line (teal #4fdad2) at x=8..9 and x=2550..2551,
  not video content; probe /tmp/opencode/sliver_compare.py printed the
  column-luma profile.
- Tester skipped: the job changed 1 code file (sampler.py) plus git-ignored
  probes, and every Done-when point carries a named step check (selftest 11
  PASS incl. case 11, real-frame probe, timing probe, restart + stale + --once).

## Problems
- Problem: Mismatch: README.md said sampling "starts at the first content
  column", the code starts the window at the first run of >= BORDER_MIN_RUN (8)
  consecutive bright columns and keeps a strip with only thin runs untouched
  (`grep -n "first content column" README.md` -> README.md:9; rule at
  sampler.py:17-19, 84-90). Fixed 2026-12-23 (housekeeping): the sentence now
  says the first wide-enough run of bright columns and that a thin edge line
  does not count. AGENTS.md:11 carried the same stale "first content column"
  wording plus "cases 8-10"; now the wide-run rule and cases 8-11.
- No code problem: sampler.py was not touched, so the running daemon (started
  10:55:53, newer than sampler.py mtime 10:53:12) still runs the checked code.

## Checks
- Step 1: `cd arena-7-lighting && python3 sampler.py --selftest` -> 11 PASS
  case lines + PASS, exit 0 (numpy path).
- Step 1 stdlib twin: `python3 /tmp/opencode/stdlib_twin_probe.py`
  (sys.modules['numpy']=None) -> same 11 PASS + PASS, exit 0.
- Step 1 regression: `python3 /tmp/opencode/old_rule_probe.py` -> case 11
  buffer gives (40,40,40)/(40,40,40) under the old first-bright-column rule,
  so case 11 fails without the fix (median lands in the dim run, not the
  black run - the job text guessed black; the point of the case holds).
- Step 1 fallback: guard-passes-but-no-wide-run probe -> both twins return
  (x0, x1) untouched; py_compile clean.
- Step 2: `nice taskset -c 0-7 python3 .probes/border_timing.py` -> sanity
  PASS, median=12.12 ms min=11.85 mean=12.26 (n=200), loadavg 10.22 9.50 6.54,
  exit 0 (baseline 12.23 ms @ loadavg 10.23: wide-run pass costs ~0.1 ms,
  within noise; <= 20 ms).
- Step 3: `/usr/bin/python3 .probes/user_frame_check.py` -> frame 2560x1440,
  left=61,65,55 right=121,137,147, both max >= 50, PASS exit 0 (matches the
  wide-run expectation; measured, not trusted).
- Step 4: `systemctl --user restart arena-7-lighting.service` rc=0;
  is-active=active; ExecMainStartTimestamp Wed 2026-12-23 10:55:53 CET newer
  than both mtimes (sampler.py 10:53:12, ambient.py 22.12 23:41:45);
  `sampler.py --once` printed "left 25,25,25" + "right 19,19,19", rc=0;
  journal tail clean (Stopping/Stopped/Started + hidraw1; no traceback, no
  permission denied). Done-when restart bullet covered by this evidence.

## Housekeeping checks (2026-12-23)
- Done-when re-verified by command, not taken from the step reports:
  - `cd arena-7-lighting && python3 sampler.py --selftest` -> 11 PASS case
    lines + PASS, rc=0 (cases 1-10 still pass, case 11 present).
  - `/usr/bin/python3 .probes/user_frame_check.py` -> frame 2560x1440,
    left 61,65,55 / right 121,137,147, both max >= 50, PASS rc=0.
  - `nice taskset -c 0-7 python3 .probes/border_timing.py` -> sanity PASS,
    median=12.03 ms min=11.85 mean=12.08 (n=200) at loadavg 10.29 9.71 7.10,
    PASS rc=0 (<= 20 ms).
  - `python3 sampler.py --once` -> "left 25,25,25" / "right 19,19,19", rc=0;
    service active, ExecMainStartTimestamp 10:55:53 newer than sampler.py
    10:53:12 and ambient.py 22.12 23:41:45 (stale check passes).
- Diff vs Base: `git diff aa93a5e --stat` -> AGENTS.md, README.md,
  arena-7-lighting/sampler.py; `git status --short` -> the previous job's
  archive docs/plans/arena-7-lighting-border-aware-strips-FINISHED.md is
  untracked and stays that way (no commit/push allowed). No UI file in the
  diff, so the two tracked screenshots still show the current UI (not re-shot).
- Doc compare: README.md:9 and AGENTS.md:11 fixed (Problem above). sampler.py
  docstrings already state the wide-run rule (module 17-19,
  _skip_dim_margin_np 64-67, _skip_dim_margin_std 96-98); the "first content
  column" phrases at 141/160/187 name where the weight ramp starts, which after
  a skip is the wide run's first column -> consistent, left untouched (editing
  them would only force a daemon restart for no runtime change).
- Sub-READMEs: `grep -rn -i "border\|letterbox\|20%" arena-7-lighting/README.md
  noctalia-plugin/arena-7-lighting/README.md` -> only the 20%-strip wording,
  still true. AGENTS.md 25 lines (limit 60), tracked in git -> no .bak copy.

## Ideas
- If a real bright window border at the edge ever needs to dominate, that is
  a different rule; current median already ignores thin borders as minorities.

## For next steps
- Step 2: skip now adds one vectorized diff/flatnonzero pass over the strip's
  columns (<=512 cols); timing probe should still land <= 20 ms.
- Step 3: new rule should reproduce the measured wide-run windows
  L(275,512) R(2048,2323) on the user's frame -> (61,65,55)/(121,137,147);
  verify with the probe, do not trust this line.
- Step 4: done — daemon restarted 2026-12-23 10:55:53, sliver-tolerant
  sampler live; stale-daemon check passed (evidence under Checks).

## Code map
1. Skip: arena-7-lighting/sampler.py _skip_dim_margin_np / _skip_dim_margin_std
   (guard BORDER_MIN_BRIGHT_FRAC, then start of window); constants at module
   top next to BORDER_LUMA.
2. Selftest cases 1-11 in sampler.py --selftest.
3. Probes: .probes/border_timing.py (timing), new .probes/user_frame_check.py
   (real-frame colors).
4. Daemon: arena-7-lighting/ambient.py run_loop(); service
   arena-7-lighting.service restarted after sampler edits.