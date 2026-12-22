Mode: autonomous

# Plan: Ambient RGB for SteelSeries Arena 7 (Linux)

In a new session: read this file and PLAN-inbox.md first, then continue at "Now".

## Goal
1. "ambient lighting effect, that continues the 'mood' of the right and left half of my display to the lighting effect"
2. "build a fitting gui ... autostart on/off, one of the 4 regions on/off, brightness, update frequency, smoothness, other preset modes"
3. "change everything app name specific to 'Arena 7 Lighting' ... rename your current work folder"
4. "make the sampleing rate much higher" + "smoothness interpolates more steps when update rate is reduced"
5. "build a high fidelity GUI ... more like some sliders on your own, check the web for nice guis and take some inspiration. let me chose different styles per light area, custom presets, everything clean and modern. ill go to bed now"
6. Launcher/menu entry (from earlier: "first we will test, than the launcher")

## Done when
- [x] Items 1-4 core: probe, sampler (outer thirds), daemon+modes, GUI v1, rename, speed (20 fps), live user-confirmed
- [x] Step 14 smooth output — tester: cycle fps=2 gave 180 lines in 3 s, max identical run 1; hanging grim rc 0, 1 throttled stderr line.
- [x] Per-zone styles — tester: 5-mode migration matrix passed; mixed ambient/static/cycle+90/off summary passed.
- [x] Presets — tester: save/load/delete round-trip passed in isolated config.
- [x] GUI v2 — tester: zone/global/v1 conversion passed; /tmp/opencode/gui_v2.png is 480x936 PNG.
- [x] Launcher — tester: desktop keys/Exec/icon passed; offscreen timeout rc 124, no traceback.
- [x] Tester re-run + housekeeping — tester re-run passed; housekeeping done.

## Steps
- [x] 1-12. (see git-less history in PLAN-notes; all done, steps 1-12 ticked there)
- [x] 13. Speed: sampler vectorized (89→21 ms, 20 fps, CPU ~1.2 cores)
- [x] 14. OUTPUT_FPS 60 Hz + interpolation between captures — 180 lines/3 s, run=1, hang safe.
- [x] 15. Config v2: per-zone styles + presets in ambient.py; v1 auto-migrate; checks with synthetic configs — matrix and mixed output passed.
- [x] 16. GUI v2 (gui.py): dark modern QSS theme, custom sliders, per-zone style controls + color pickers, presets save/load/delete, autostart/Start/Stop/status — isolated seams passed; screenshot 480x936.
- [x] 17. Launcher: .desktop entry + arena-gui script; verify command starts GUI — keys/path/icon passed; timeout rc 124.
- [x] 18. Service restart, tester pass, housekeeper (README split out as 18a) — restart/tester/housekeeper done
  - [x] 18a README update — checks a-c passed

## Now
Final tester pass complete: 7 test groups passed, 0 failed. Live service stayed active on PID 3193665; isolated runs did not change the real config. Next: housekeeping only.

## Running
- Tester started temporary ambient, fake-grim, sampler, py_compile, arena_rgb dry-run, and arena-gui timeout processes; all exited. No fake sleep remained. No service was restarted or stopped.

## Waiting for you
- Live light visuals need the user's eyes.
- Menu icon after a session restart needs the user's eyes.
- Reboot survival needs a reboot.
- Morning: test GUI v2 + per-zone styles + presets; say what to tune (accent color, layout)
- Launcher files go into ~/.local (home dir) — reversible by deleting them