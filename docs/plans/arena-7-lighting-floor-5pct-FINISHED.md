# Plan: Arena 7 floor 15% -> 5%

After a compaction or in a new session: read this file and PLAN-notes.md first, then continue at "Now".

## Goal

1. "make the lowest 5%" (2026-12-23) — the minimum-glow floor drops from 15% to 5%; everything else (neutral black glow, lift-only for non-black, reconnect, skip-identical) unchanged.

## Done when

- [x] Floor is 5% (13 = ceil(0.05*255)): dim colors lift to it, pure black glows neutral (13,13,13) — test red-then-green (2 red, then 13/13)
- [x] Non-black lift-only and bright-untouched behaviour unchanged — tests still green
- [x] No stale "15%" floor wording in code comments/docstrings/READMEs (docs/plans archives are history) — 3 files changed; tests:311 quote left as request history
- [x] Full suite green: `python3 tests/run.py` (24/0/0)
- [x] Service live on the new constant: restart 22:02, active/running, NRestarts=0, journal clean, start 22:02:50 newer than ambient.py mtime 21:57:52
- [ ] Waiting: user's eyes — is the 5% glow right?

## Steps

- [x] 1. (implementer) tests expect the 5% floor (red against 0.15) -> MIN_BRIGHTNESS_FRACTION 0.05 + comment/docstring/README wording. Check: 13/13 + suite 24/0/0 — done (incl. a test-input fix, notes Evidence)
- [x] 2. (main, no dispatch) Restart the service, live-verify. Check: active/running, NRestarts=0, journal "using /dev/hidraw1", mtime-vs-start OK — done

## Now

Done: steps 1-2 + housekeeping (verified, nothing to fix, archive-ready yes). Archived after housekeeping, 2026-12-23. The Waiting eyes item stays open until the user confirms the 5% glow.

## Running

- (none)

## Waiting for you

- Waiting: eyes on the glow — 5% instead of 15%, same neutral-on-black behaviour.