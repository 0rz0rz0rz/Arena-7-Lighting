Mode: autonomous

# Plan: Arena 7 Lighting — Noctalia plugin + standalone AppImage + private repo

After a compaction or in a new session: read this file and PLAN-inbox.md first,
then continue at "Now". Long notes and code map: PLAN-notes.md.

## Goal
1. "build me a noctalia plugin with the same functionality" (same as the Arena 7 Lighting GUI: quick row, 4 zone cards with style/color/hue, global brightness/fps/smoothness/autostart, service start/stop + status, presets).
2. "make a stand-alone app version for peaople without noctalia. make the stand alone app a appimage."
3. "create a for now private github repo named after this priject here and add a MIT License there as well."
4. Reference only: "you can LOOK at ~/Applications/Umbriel-Settings do NOT write anything there" — read-only, enforced.
5. "Work on your own, GLHF" — autonomous mode.

## Done when
- [x] `noctalia plugins lint noctalia-plugin/arena-7-lighting` → 0 errors, 0 warnings.
- [x] Helper unit tests pass (fake config/device, no real writes).
- [x] Live: plugin enabled on this machine, panel opens, screenshot in docs/screenshots/, a config change through the helper is picked up by the running daemon.
- [x] gui.py still works from checkout (offscreen grab probe passes) and manages ambient.py as a child process when `$APPIMAGE` is set.
- [x] `bash appimage/build-appimage.sh` produces `dist/Arena-7-Lighting-<ver>-x86_64.AppImage`; it runs `--selftest` offscreen (exit 0, screenshot) without touching the device.
- [x] MIT LICENSE at repo root; README covers plugin install + AppImage usage + udev requirement.
- [x] `gh repo view 0rz0rz0rz/arena-7-lighting` shows PRIVATE; `git ls-remote origin` lists the pushed refs; repo contains LICENSE.
- [x] Nothing written under ~/Applications/Umbriel-Settings (checked with find -newermt).

## Steps
- [x] 1. Plugin helper: `noctalia-plugin/arena-7-lighting/arena_helper.py` + `tests/test_arena_helper.py`. Commands: state, set-zone, set-global, quick-all, preset list/save/delete/apply, service status/start/stop, device probe; reuses `arena-7-lighting/` modules via sys.path walk-up. Check: `python3 noctalia-plugin/arena-7-lighting/tests/test_arena_helper.py` all pass, temp config only.
- [x] 2. Plugin scaffold: `plugin.toml`, `lib/helper.luau`, `bar.luau` (manifest id `0rz0rz0rz/arena-7-lighting`, api 43, panel `main` + widget `main`). Check: `noctalia plugins lint` 0 errors; `luau` parses every .luau.
- [x] 3. Panel UI: `panel.luau` (+ `lib/ui.luau` if needed) with quick row, 4 zone cards, global sliders, presets, service controls. Check: lint 0 errors + luau parse + headless render test if feasible, else step 7 screenshot covers it.
- [x] 4. GUI AppImage support: patch `arena-7-lighting/gui.py` — child-process mode when `$APPIMAGE`, `--selftest` offscreen grab flag. Check: probe script in `.probes/` grabs a PNG offscreen from checkout.
- [x] 5. AppImage build: `appimage/build-appimage.sh` + `pins.sh` + `recipe/` (python-appimage 3.12.15 base, appimagetool 1.9.1, PySide6-Essentials wheel, sha256 pins, Qt prune). Check: script runs → `dist/*.AppImage` exists.
- [x] 6. AppImage smoke: run built AppImage `--selftest` (QT_QPA_PLATFORM=offscreen) → exit 0 + PNG; child ambient mode with `--no-device --dry-run` starts and stops. Check: exit codes + screenshot path.
- [x] 7. Live Noctalia check: `plugins source add arena-7-lighting path .../noctalia-plugin`, `enable`, toggle panel, grim screenshot → docs/screenshots/plugin-panel.png; helper set-zone → daemon reload visible in journal. Check: screenshot + journal line.
- [x] 8. LICENSE (MIT) + README/docs update (plugin, AppImage, udev, requirements). Check: `head -3 LICENSE`, README grep.
- [x] 9. GitHub: push-skill personal-data check, `gh repo create 0rz0rz0rz/arena-7-lighting --private`, commit all, push. Check: gh repo view (visibility PRIVATE) + git ls-remote.

## Now
Job finished 2026-12-22 ~11:05: all 9 steps done, tester sweep 8/8 PASS, step 9 pushed
(single clean commit 7ecf238 on `main`, repo PRIVATE). Old local history kept as branch
`main-baseline` (never pushed; contains personal paths — local only).

## Running
- Tester agent: re-runs lint, helper tests, live panel/config round-trip, GUI probes, AppImage rebuild+smoke, docs check, Umbriel-untouched check. GitHub point deferred to step 9.

## Waiting for you
- (none — repo creation + push were explicitly requested)