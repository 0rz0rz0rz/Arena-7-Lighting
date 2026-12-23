Mode: autonomous
# Plan: Border-aware ambient strips

After a compaction or in a new session: read this file, PLAN-notes.md and
PLAN-inbox.md first, then continue at "Now".

## Goal
1. "when playing videos with a black boarder around it, the light stais off
   because the weigting tells it so" — ambient lights must follow video
   content instead of black letterbox/pillarbox bars.
2. Chosen behavior (user answer to the border-skip question): "Relaxed +
   guard" — skip black and dim margin columns when the rest of the strip is
   clearly brighter.

## Done when
- [x] A synthetic pillarbox frame (black bars at both screen edges, bright
  content between) samples the content color on both sides, not black
  (new selftest case).
- [x] Dim edge margins (luma < 64) are skipped only when >=25% of the strip's
  columns are clearly bright; a dark strip with a sparse bright minority keeps
  today's dark result (new selftest case).
- [x] All 7 existing selftest cases still pass;
  `python3 arena-7-lighting/sampler.py --selftest` prints PASS.
- [x] sample_pair on a 2560x1440 bordered buffer stays inside the 20 ms
  budget; median and loadavg recorded beside the number.
- [x] arena-7-lighting.service restarted after the edit; stale-daemon check
  passes (start newer than both file mtimes); `sampler.py --once` prints
  left/right lines on the live screen.
- [x] README documents border-aware strips (one grep-able line).

## Steps
- [x] 1. Border-aware strips in sampler.py (column-luma pass, edge-margin
  skip, brightness guard, ramp from the first content column; numpy and
  stdlib paths) plus selftest cases 8-10. Check: selftest prints PASS with
  all 10 cases.
- [x] 2. Timing probe .probes/border_timing.py: median/min of sample_pair on
  a 2560x1440 pillarbox buffer. Check: median <= 20 ms, loadavg recorded.
- [x] 3. Restart daemon and live check: systemctl --user restart; stat mtime
  vs ExecMainStartTimestamp; sampler.py --once. Check: start newer than both
  mtimes; two color lines printed.
- [x] 4. README line about border-aware strips. Check: grep -n border
  README.md shows the new line.

## Now
Steps 1-4 done and checked; every Done-when point verified. Tester skipped:
2 changed files (sampler.py, README.md) and each point carries a named step
check. Next: housekeeping, then the user's own test gates commit/push.

## Running
- none

## Waiting for you
- Waiting: your test of the change; commit and push follow only after your
  word (autonomous mode commits and pushes nothing).# Notes

## Decisions
- Base: aa93a5e (starting commit, `git rev-parse HEAD`); the housekeeper
  diffs against it.
- Diagnosis measured on the user's screenshot (2560x1440): left strip 41.2%
  #000000 + 10.0% #0f0f0f (black run x=47..274 at row 700); right strip 43.9%
  #000000 + 9.6% #0f0f0f (run x=2323..2549); left edge 0..46 is dock gray
  #323235 (~51 luma). The edge ramp weights the black run heaviest, so the
  weighted median lands on black.
- User chose "Relaxed + guard": skip dim margins (column luma < 64) from the
  screen edge only when >=25% of the strip's columns are bright (luma >= 64);
  otherwise keep today's behavior. No config toggle in this job.
- Ramp side must not be inferred from x0 == 0 after skipping (a skipped left
  strip no longer starts at 0): pass the side explicitly.
- Row stride 8 for the column-luma pass to stay inside the 20 ms budget
  (current sample_pair median 17.8 ms on 2560x1440, loadavg ~9, measured
  2026-12-22).
- Restart arena-7-lighting.service after editing sampler.py (daemon imports
  it; AGENTS.md stale-daemon check applies).
- Autonomous from 2026-12-23 (user: "work on your own, no commit/push before
  i have't testet it"): no questions, no commit, no push; the user's own test
  gates commit/push.
- Tester skipped: the job changed 2 files (sampler.py, README.md) and every
  Done-when point carries a named step check (selftest PASS, timing probe,
  restart + stale check + live --once, README grep).
- Auto: the AppImage in dist/ keeps the old sampler (build-appimage.sh copies
  sampler.py into the bundle) and was NOT rebuilt; the live light path is the
  systemd service, restarted in step 3. Undo: run appimage/build-appimage.sh
  and relaunch the app.

## Problems
- Problem: Mismatch: README.md said the edge columns must be "near-black";
  sampler.py skips any column with luma < BORDER_LUMA=64, dark gray included
  (selftest case 9: (50,50,53) margin skipped — the user's own dock gray
  #323235 luma ~51 is exactly this case). Fixed 2026-12-23 (housekeeping):
  "near-black" -> "dark".

## Ideas
- Config toggle to switch border-skip off if the old behavior is ever wanted.

## Code map
1. Strips: arena-7-lighting/sampler.py sample_pair() -> _region_color() ->
   _median_strip_np() / _median_strip_std(); all three now take an explicit
   side ("left"/"right"). Dim-margin skip: _skip_dim_margin_np (row stride
   8) / _skip_dim_margin_std (stride 16); constants BORDER_LUMA=64 and
   BORDER_MIN_BRIGHT_FRAC=0.25 at module top.
2. Selftest cases 1-10 in sampler.py --selftest; cases 8-10 cover the
   border skip (pillarbox, dim margin, guard).
3. Daemon: arena-7-lighting/ambient.py run_loop() calls sample_pair; service
   arena-7-lighting.service must be restarted after sampler.py edits.
4. Suite: python3 tests/run.py (does not cover the sampler; its selftest is
   the sampler's check).

## Check log
- Step 4 (2026-12-23, main, trivial edit): README.md sentence added after the
  four-zone list; `grep -n border README.md` -> line 7. Written directly
  (trivial work, no dispatch).
- Step 1 (2026-12-23): `cd arena-7-lighting && python3 sampler.py --selftest`
  -> PASS, all 10 case lines + final PASS, exit 0; stdlib twin re-checked with
  a sys.modules['numpy']=None probe (/tmp/opencode/std_path_check.py), same
  result. Cases 1-7 lines unchanged.
- Step 2 (2026-12-23): `nice taskset -c 0-7 python3 .probes/border_timing.py`
  -> sanity left=right=(90,140,100); median=12.23 ms min=11.99 mean=12.35
  (n=200, numpy path) at loadavg 10.23/11.69/12.44; <= 20 ms PASS. Baseline
  17.8 ms was at loadavg ~9 (2026-12-22); today's box is busier yet faster.
- Step 3 (2026-12-23): `systemctl --user restart arena-7-lighting.service` ->
  is-active=active; ExecMainStartTimestamp 00:48:37 newer than sampler.py mtime
  00:35:32 and ambient.py mtime 2026-12-22 23:41:45; `python3 sampler.py
  --once` prints "left 16,22,29" / "right 16,22,29"; journal -n 5 clean (no
  traceback, no permission errors).
- Housekeeping (2026-12-23): `git diff aa93a5e --stat` -> README.md +5/-2,
  sampler.py +172/-23; `git status --short` no untracked files. PLAN-inbox.md
  was deleted after step 1 — nothing to file. README "near-black" -> "dark"
  (Problem above). sampler.py docstrings match the code (ramp paragraph +
  border paragraph; 17.8/10.0 ms match edge-weighted-median-FINISHED.md
  17.81/9.96). Sub-READMEs consistent (arena-7-lighting/README.md:6 "edge-
  weighted median ... 20% strip" still true). Screenshots untouched: no UI
  file in the diff. `python3 arena-7-lighting/sampler.py --selftest` re-run
  PASS, 10 cases, rc 0. AGENTS.md +2 lesson lines (23 -> 25, limit 60;
  tracked in git, no backup needed). No open `^- [ ]` boxes in PLAN.md.
  No job processes left; arena-7-lighting.service keeps running (user needs
  it). PLAN.md md5 82ea0fb44833fc119b46df9ee65d5a05 unchanged at move.