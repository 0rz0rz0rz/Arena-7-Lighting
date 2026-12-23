# Plan: Arena 7 neutral floor glow (no selected color on black)

After a compaction or in a new session: read this file and PLAN-notes.md first, then continue at "Now".

## Goal

1. "[screenshot: dark letterboxed game video] this lets the speakers turn magenta as well, that is really anoying" (2026-12-23) — the pure-black fallback must glow neutral, not the zone's selected color; keep the 15% floor and the never-fully-off behaviour.

## Done when

- [x] Pure-black sample -> neutral dim glow (39,39,39) whatever the zone's configured color is — test red-then-green (2 red, then 13/13)
- [x] Non-black samples unchanged: mirror, lift-only to the 15% floor; "off" zones stay dark — tests still green ((5,0,6) -> (32,0,39))
- [x] zone_fallback_color gone (verify with grep that nothing else calls it); colorsys import only if still used — both dropped; cycle path uses ambient's own hsv_to_rgb
- [x] No stale "zone color" glow wording in docstrings/READMEs (docs/plans archives are history) — 4 spots changed, rest justified
- [x] Full suite green: `python3 tests/run.py` (24/0/0)
- [x] Service live on the new code: restart 21:39, active/running, NRestarts=0, journal clean, start 21:39:40 newer than ambient.py mtime 21:37:59
- [ ] Waiting: user's eyes — dark video now gives a dim neutral glow, no magenta

## Steps

- [x] 1. (implementer) tests expect the neutral black-path glow (red against the configured-color fallback) -> floor_color black path neutral, drop the dead helper, docstring/README wording. Check: 13/13 + suite 24/0/0 — done
- [x] 2. (main, no dispatch) Restart the service, live-verify. Check: active/running, NRestarts=0, journal "using /dev/hidraw1", mtime-vs-start OK — done

## Now

Done: steps 1-2 + housekeeping (verified, nothing to fix, archive-ready yes). Archived after housekeeping, 2026-12-23. The Waiting eyes item stays open until the user confirms the dark-video scene.

## Running

- (none)

## Waiting for you

- Waiting: eyes on the dark-video scene — dim neutral glow expected, no magenta.