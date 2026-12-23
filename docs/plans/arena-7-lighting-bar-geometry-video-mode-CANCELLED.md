Mode: autonomous
# Plan: Bar-geometry video mode with min glow

After a compaction or in a new session: read this file, PLAN-notes.md and
PLAN-inbox.md first, then continue at "Now".

## Goal
1. User: "seem like it is roughly on the edge, sometimes it flickers but
   mostly stays dark" — measured cause: the skip is brightness-gated
   (BORDER_LUMA=64 on chrome-diluted column luma), so medium-dark video
   scenes flip the guard on/off (flicker) and stay under it (dark).
2. User chose "Bar geometry + min glow": detect bars by shape (pure-black
   column runs), exclude them from the window, and lift the sampled color
   to a minimum glow so dark scenes stay visibly lit.

## Done when
- [ ] Video mode triggers on bar geometry (a pure-black column run of at
  least BAR_MIN_RUN columns), not on strip brightness; it stays engaged
  across dark and bright scenes (no on/off flicker on a live video).
- [ ] A video-mode color with max channel below GLOW_MIN_MAX is scaled so
  max channel == GLOW_MIN_MAX (hue kept); a video-mode color at or above
  the floor is untouched.
- [ ] No bar run, or a bar run with < CONTENT_MIN_FRAC of columns left:
  today's behavior unchanged (dark room and black screen stay dark).
- [ ] Selftest cases 1-13 all pass (12 = dark scene + bars -> glow color;
  13 = bars + sparse content -> stays dark).
- [x] sample_pair on 2560x1440 median <= 20 ms (probe rerun, loadavg
  recorded).
- [ ] Live check: with a barred video on screen, several captures over
  ~30 s all report video mode on with max channel >= GLOW_MIN_MAX on both
  sides, and the video-mode state never flips between captures.
- [x] arena-7-lighting.service restarted; stale-daemon check passes;
  `sampler.py --once` prints two color lines.

## Steps
- [x] 1. Video mode in sampler.py (numpy + stdlib twins, four constants,
  glow lift before EMA) plus selftest cases 12-13. Check: selftest prints
  PASS with all 13 cases.
- [x] 2. Rerun .probes/border_timing.py. Check: median <= 20 ms, loadavg
  recorded.
- [ ] 3. Write and run .probes/live_stability.py: ~10 captures over ~30 s
  printing video-mode state + colors. Check: exit 0 with the state stable
  and every barred capture at or above the glow floor.
- [x] 4. Restart daemon and live check: systemctl --user restart; stat
  mtime vs ExecMainStartTimestamp; sampler.py --once. Check: start newer
  than both mtimes; two color lines printed.

## Now
Steps 1-2-4 done and checked (13-case selftest; timing 16.26 ms @ 8.92;
daemon restarted 11:51:03 with the video-mode sampler). Step 3 rerun
starting now against the user's playing video. Main alone writes the PLAN
files from now on (AGENTS rule 2026-12-23).

## Running
- step 3 live probe rerun by main (report to user, then decide).

## Waiting for you
- Waiting: your test of the change; commit and push follow only after your
  word (autonomous mode commits and pushes nothing).
- Waiting: step 3's live pass — put a letterbox/pillarbox video on screen
  and `/usr/bin/python3 .probes/live_stability.py` must exit 0; main
  reruns it on your word.