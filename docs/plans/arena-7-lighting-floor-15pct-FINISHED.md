# Plan: Arena 7 floor 30% -> 15% (black-screen glow at the floor)

After a compaction or in a new session: read this file and PLAN-notes.md first, then continue at "Now".

## Goal

1. "all black screen makes them light up in the "static color" selected color. and 30% is maybe a little bright, make it 15%" (2026-12-23) — keep the black-screen glow in the selected color, but at 15% instead of 30%.

## Done when

- [x] Floor is 15% (39 = ceil(0.15*255)): dim colors still lift, never below — test red-then-green (3 red, then 13/13)
- [x] Black screen: glow lands at exactly the floor in the selected color (bright configured colors come down, dim ones lift) — test ((249,0,255) -> (38,0,39))
- [x] No stale "30%" in code comments/docstrings/READMEs (docs/plans archives are history — untouched) — sweep: 5 changed, rest justified
- [x] Full suite green: `python3 tests/run.py` (24/0/0)
- [x] Service live on the new constant: restart 21:30, active/running, NRestarts=0, journal clean, start 21:30:51 newer than ambient.py mtime 21:28:11
- [ ] Waiting: user's eyes — is the 15% glow right? ("see how it goes")

## Steps

- [x] 1. (implementer) tests expect the 15% floor + normalized black-screen fallback (red against 0.30) -> change MIN_BRIGHTNESS_FRACTION, floor_color's black path, comment/docstring/README mentions. Check: 13/13 + suite 24/0/0 — done
- [x] 2. (main, no dispatch) Restart the service, live-verify. Check: active/running, NRestarts=0, journal "using /dev/hidraw1", mtime-vs-start OK — done

## Now

Done: steps 1-2 + housekeeping (verified, nothing to fix, archive-ready yes). Archived after housekeeping, 2026-12-23. The Waiting eyes item was answered by the user: the selected-color glow is unwanted on dark scenes — round 3 (neutral floor glow) carries it.

## Running

- (none)

## Waiting for you

- Waiting: eyes on the glow — 15% instead of 30%, same selected color. If the color choice itself is wrong, say so.