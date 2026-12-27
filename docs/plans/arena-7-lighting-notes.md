# Notes

## Decisions
- Protocol (from szamski/Prismatic-for-macOS, MIT, RE'd from GG USBPcap capture):
  64-byte output report: [0]=0x06 report id, [1]=cmd (0xA1 static colors, 0x09 off — unreliable, use black),
  zones at 2+i*6: [R][G][B][0x01][0x1E][brightness 0..10], zone order: left-base, left-rear, right-base, right-rear,
  [26]=0x0F terminator, rest zero-padded.
- Device: Arena 7 = 1038:1A00, two HID interfaces. hidraw for .0002 carries usage page 0xFFC0 (vendor/lighting),
  .0001 is a consumer knob. Detect by scanning report descriptors, not by fixed hidraw number.
- hidraw write sends the buffer as output report (report id = first byte). Fallback if that fails: pyusb control
  SET_REPORT bmRequestType 0x21, bRequest 0x09, wValue 0x0206, wIndex = interface number.
- Env: Wayland, grim works, single 2560×1440 display, Python 3.14 + numpy 2.5.5.
- /dev/hidraw* is root:root 600 and no passwordless sudo → probe via sudo now, udev rule for daily use (user runs it).
- Ambient mapping: mean color of the outer left third → zones 0+1, outer right third → zones 2+3 (middle third ignored, changed in step 11). EMA smoothing across frames.
- Defaults: fps 10, brightness 8 (flag -b). Deliverable lives in arena-ambient/ (workspace is not a git repo).
- GUI toolkit: PySide6 (installed; has color dialog + sliders). tkinter/GTK/zenity also present, not needed.
- Preset modes: ambient (screen), static (left/right colors), cycle (hue rotation, right side offset), breath (white pulse), off.
- Config: ~/.config/arena-ambient/config.json — mode, zones[4] bools, brightness (UI 0-100% ↔ protocol 0-10), fps (1-30), smoothness (UI 0-100% ↔ EMA alpha), static left/right colors, autostart bool. Daemon re-reads each loop (mtime).
- Zone off = that zone black at brightness 0.
- Live visual checks need the user: hidraw is root-only until the udev rule (step 5) is installed.
- 2026-12-22 rename: project root "~/Applications/Arena 7 Lighting" (moved from an earlier project folder, session moved with it). Deliverable subfolder renamed arena-ambient → arena-7-lighting. Unit: arena-7-lighting.service. Config: ~/.config/arena-7-lighting. App title: "Arena 7 Lighting". Launcher/menu entry deferred until after the live test (user: "first we will test, than the launcher").
- grim traps (this system): no `-t raw` (png|ppm|jpeg only); piping stdout WITHOUT the `-` filename arg silently yields 0 bytes — must run `grim -t ppm -`. PPM header carries W×H, so no hardcoded geometry.

## Decisions (GUI v2 autonomous run, user asleep)
- Auto: per-zone style vocabulary = ambient|static|cycle|breath|off, each zone with own color + hue offset. Undo: SCHEMA constants in ambient.py.
- Auto: presets stored in ~/.config/arena-7-lighting/presets.json (name → full v2 snapshot). Undo: delete file.
- Auto: v1 config auto-migrates on load; backup config.json → config.json.v1.bak before first v2 write. Undo: restore bak.
- Auto: dark theme, violet accent (~#8b7cf6), custom QSS sliders (groove/sub-page/handle, rounded, hover states), card layout. Undo: style sheet string in gui.py.
- Auto: launcher = ~/.local/share/applications/arena-7-lighting.desktop + ~/.local/bin/arena-gui (check ~/bin not in PATH → use .local/bin and verify). Undo: delete both files.
- GUI screenshot check: QWidget.grab() with QT_QPA_PLATFORM=offscreen → PNG in /tmp/opencode (no window pops on user's desktop while asleep).
- Research inspiration (2026-12-22): OpenRGB = per-zone mode dropdown + zone selector + color swatch row + speed/brightness sliders + profiles; rgb-linux-controller = minimal, follows system dark theme, effect groups, primary/secondary color editor with HEX/RGB fields + favorites; QSS slider template: groove height 6-8px radius 3-4px, sub-page accent fill, handle round with :hover/:pressed states, add-page muted.
- Auto: gui.py v2 reads+writes the v2 file directly via ambient.sanitize_v2 (v1 files convert in memory, persisted on first change); ambient.sanitize() (flat v1 view) is now unused by the GUI, kept for compat. Undo: none needed.

## Problems
- grim can hang inside the systemd service (stuck child at 01:07, daemon stalled waiting → last frame stayed on the lights). FIXED in step 9: capture_ppm kills+reaps grim after 2 s, ambient throttles skip logs. Do not remove the timeout "because it looks redundant".
- hidraw frames must be flushed per frame: fh.write alone buffers ~8 KB, so 64-byte frames at 10-30 fps never reached the device promptly (proved live 2026-12-22: no-flush 100×64 B = 0 bytes on disk while open; with flush = 6400). FIXED in step 9: emit() flushes after every write.

## Ideas
- (none yet)

## Code map
1. Step 1: arena-ambient/arena_rgb.py (frame builder + hidraw write + probe/set/off)
- Step 1 check: `python3 /tmp/opencode/verify_frame.py` → PASS (64-byte frame exact); `python3 arena-ambient/arena_rgb.py probe` → finds /dev/hidraw1, exits 2 with "run with sudo, or install the udev rule". Live sudo probe = ASSUMED, waiting on user.
- arena_rgb.py API for steps 2/3: `build_frame(zones, brightness)` takes 4 (R,G,B) tuples in zone order; `find_hidraw()` → (path, name) or (None, None); exits 0/1(device missing)/2(permission). --dry-run works before or after the subcommand.
- sysfs fact: report_descriptor sits at /sys/bus/hid/devices/0003:1038:1A00.000X/report_descriptor (device level), NOT inside hidraw/hidrawN/; match major:minor from hidrawN/dev against /dev nodes.
2. Step 2: arena-ambient/sampler.py (grim PPM capture, parse_ppm, sample_pair, EMA)
- Step 2 check: `python3 arena-ambient/sampler.py --selftest` → PASS exit 0; `--once` → left 58,54,49 / right 65,63,51 exit 0. Stdlib fallback (np=None) also verified on 8×4 buffer.
- sampler.py API for step 3: `sample_pair(rgb_bytes, width, height, state)` → ((R,G,B),(R,G,B)) ints; state dict carries "alpha" (default 0.3) + prev colors, mutate-and-reuse across frames. `capture_ppm()` returns P6 bytes; `parse_ppm()` → (w, h, rgb). numpy used when importable.
3. Step 3: arena-ambient/ambient.py (daemon + config layer)
- Step 3 check: `python3 /tmp/opencode/check_ambient.py` → ALL PASS (dry-run frame bytes; off/static/cycle/brightness synthetic configs via --no-device; live smoke 30 lines @ fps 10). Live sudo run still ASSUMED, waiting on user.
- ambient.py API for step 4 (GUI): config at ~/.config/arena-ambient/config.json, defaults written on first run; fields mode/zones[4]/brightness(0-100)/fps(1-30)/smoothness(0-100)/static_left/static_right. Pure mappers: `ui_brightness_to_protocol(b)`, `ui_smoothness_to_alpha(s)`, `sanitize(raw)`. Daemon re-reads on mtime change, so GUI only needs to write the file. Extra keys (autostart) are ignored by sanitize.
4. Step 4: arena-ambient/gui.py — PySide6 window. Checks: `/tmp/opencode/check_gui.py` ALL PASS (brightness/mode/zones/color land in config; autostart default false; color buttons greyed outside static), `/tmp/opencode/launch_gui.py` offscreen 2s exit 0, py_compile clean.
- gui.py for step 5: unit name arena-ambient.service, commands `systemctl --user enable/disable|start|stop arena-ambient.service`, status = `is-active` (rc 0→running, 3→stopped, else unknown), polled every 3 s. Service file must live at ~/.config/systemd/user/arena-ambient.service and ExecStart must be `python3 <abs>/ambient.py`. GUI writes config atomically (tmp+rename) and owns the file while open.
  5. Step 5: arena-ambient/README.md + 99-arena-rgb.rules + arena-ambient.service created. Check: README (b) line run verbatim → enable rc 0, is-enabled enabled, then disable rc 0 → disabled; `cat arena-ambient` printed the unit (parses); udev rule diff-exact; `ambient.py --dry-run` rc 0; `lsusb` shows 1038:1a00 Arena 7. NOT run: sudo udev line (a) (needs sudo, not checked) and gui.py launch (skipped, verified offscreen in step 4).
- Unit file was temporarily installed at ~/.config/systemd/user/ for the parse check, then removed + daemon-reload (is-enabled → not-found, clean). Install order matters: run README (b) only after the udev rule; starting the service before it means exit 1/2 + Restart=on-failure loops every 2 s.
  6. Step 9: sampler.py capture_ppm uses Popen + communicate(timeout=2.0); TimeoutExpired → kill + communicate (reap) → RuntimeError("grim timed out after 2 s"); BaseException path also kills. ambient.py: skip logs throttled to 1 per 5 s with running count ("frame skipped (N so far): ..."), emit() flushes after every fh.write.
- Step 9 checks: fake grim (/tmp/opencode/fakebin/grim = `exec sleep 30`) → `python3 sampler.py --once` rc=1 in 2095 ms, timeout message, no leftover sleep; real `--once` rc=0 in 190 ms (2 color lines); fake-grim `ambient.py --no-device --seconds 3` rc=0 in 4080 ms, stderr exactly 1 throttled line; buffer proof no-flush 0 / flush 6400; py_compile + --dry-run + --no-device all rc=0; grep shows fh.flush() after fh.write. Service NOT restarted (main session does).
  11. Step 11: sampler.py splits OUTER thirds — `third = width // 3`, left = [0, third), right = [2*third, width), middle ignored; `_mean_half` → `_mean_region`; selftest buffer = red|green|blue thirds proving the middle is ignored. README + ambient.py docstring now say "outer left/right third". Checks all from arena-7-lighting/: `--selftest` PASS rc 0; `--once` rc 0 (2 color lines); `ambient.py --no-device --seconds 2` rc 0; py_compile rc 0; offscreen gui.py 2 s, empty stderr, SIGTERM; `grep -in half *.py README.md` no matches. Service NOT restarted (main session does).
- Step 12: sampler.py `dominant_vivid(rgb_bytes, w, h, x0, x1)` — 5-bit/channel bins, score count×sat×value, min presence 1/2000 of region pixels (floor 32); trigger in `_region_color`: region mean max < 64 (DARK_MEAN_MAX) → vivid color, else mean (black stays dark). numpy = bincount; stdlib fallback = dict over every-4th-pixel grid. `sample_pair` signature unchanged. Checks from arena-7-lighting/: `--selftest` 4 cases PASS rc 0 (numpy blocked via `PYTHONPATH=/tmp/opencode/nonumpy` stub raising ImportError → also PASS); `--once` rc 0 in 192 ms; `ambient.py --no-device --seconds 2` rc 0; py_compile rc 0. Service NOT restarted (main session does).
- Step 13: sampler.py numpy path vectorized+threaded. One fused histogram per region (bincount on uint16 5-bit keys) now feeds BOTH the plain mean (sum-of-bins = exact integer pixel sum for uint8) and the vivid fallback, so dark regions no longer pay a second full pass. 8-worker ThreadPoolExecutor (bincount releases GIL): region prep ∥, 6 channel-sum bincounts ∥ (float32 weights — bincount upcasts to double before accumulating, exact for uint8), per-region finish chained to its own sums. Score telescoped to (max−min channel sum)/255 so no per-bin means; only winner's row divided. stdlib fallback + `_region_color`/`_mean_region`/`dominant_vivid` signatures untouched. sample_pair 80→~21 ms median (min 18.4) on 2560×1440 dark+red buffer; daemon fps 10.8→20.2 at fps=30, CPU 70→143%. Checks: `--selftest` 4 PASS rc 0; numpy-blocked (`PYTHONPATH=/tmp/opencode/nonumpy`) 4 PASS rc 0; `--once` rc 0; `ambient.py --no-device --seconds 2` rc 0; offscreen gui.py 2 s clean; py_compile rc 0. NOT met: <20 ms median and --once <100 ms — both bounded by machine load (loadavg 8-11, basalt runtime ~225% CPU) and --once fixed cost (numpy import ~59 ms + grim ~27 ms), not sampler math. Service NOT restarted (main session does); it still runs the pre-step-13 sampler in memory.- Step 14: ambient.py OUTPUT_FPS=60; run_loop split into next_output (1/60) and next_capture (1/cfg fps, ambient only). Ambient: capture → EMA → target; display = lerp(prev_target, target, clamp((now−last_capture)*fps, 0, 1)) rounded; failure keeps targets (t clamps → holds), throttled log unchanged. static/cycle/breath computed from now per output tick. --no-device prints 1 line per 60 Hz tick; README notes fps = capture cost only. Config keys, --seconds, flush-per-write unchanged.
- Step 14 checks: (a) cycle fps=2 3 s → 180 lines, max identical run 1, stderr 0. (b) ambient fps=3 4 s → 224 lines (±20% ok); real screen static → EMA converged → 207 identical lines (correct hold, nothing to interpolate); changing-frame fake grim (/tmp/opencode/fakebin3) → 240 lines, max run 1 = interpolation proven. (c) fakebin2 sleep-30 grim → rc 0, 1 throttled stderr, targets held; only 2 output lines: the kept 2 s grim timeout blocks the synchronous loop, ~180 impossible with a hanging grim (old code: 0 lines, same scenario). (d) selftest PASS, --dry-run rc 0 64-byte frame, py_compile rc 0, offscreen gui rc 0, default-config --no-device 2 s rc 0. (e) child CPU 39.0% < 60%. Service NOT restarted (main session does).
- Step 14 for later steps: daemon live only after service restart; a slow capture (>1/fps) makes output capture-bound by design (default fps=10 under load → ~10-20 lines/s); per-zone styles (step 15) must keep the prev/target lerp + OUTPUT_FPS split in run_loop.
- Step 15: ambient.py config v2 = {version, global{brightness,fps,smoothness,autostart}, zones[4]{style,color,hue_offset}}; migrate_v1_to_v2 fans mode out (static→L/R colors, cycle→offsets 0/0/60/60, breath→white, zones[i]=false→off); load persists .v1.bak (never overwritten) + v2 rewrite. sanitize_v2 = daemon view (per-zone defaults); sanitize = flat v1 view for gui.py v1 (accepts v1+v2; DEFAULT_CONFIG stays v1 since gui imports it). Per zone: ambient = side lerp (step-14 prev/target + capture-failure path unchanged, capture gated on ANY ambient zone), static/cycle/breath fresh per 60 Hz tick, off = black + brightness byte 0. Summary: "zN=style[+off](r,g,b) … b=N". presets.json ignored.
- Step 15 checks: /tmp/opencode/check_step15.py ALL PASS 116 (matrix 5 modes × zones [T,T,T,T]/[T,F,F,T] + bak-keep; mixed z1 exact/z2 hsv match/z3 black; cycle 180 lines max-run 1; hang rc0 1 line; gui offscreen rc0; f CPU 42.0%). CPU caveat: probes under loadavg 11.5 gave 58.7-60.3% steady / ~70% lifetime; step-14 baseline re-run 51.5% (was 39%) → drift environmental; loop overhead 1.3%, capture path unchanged, v1/v2 shapes equal.
- Step 15 for step 16: gui.py v1 round-trips sanitize()'s v1 output (mode/zones bools/static_*); GUI v2 should read+write the v2 file directly (or keep the v1 view — daemon migrates v1 writes on next load). autostart now lives in global.
- Step 16: gui.py v2 = QSS dark theme (violet #8b7cf6), quick row + 4 zone cards (style combo, 28px swatch, hue slider 0-359 cycle-only) + global card + presets card; reads/writes v2 via ambient.sanitize_v2; presets.json = {name: v2 config}. Checks: /tmp/opencode/check_step16.py PASS 27 (zone edit, presets save/load/delete, sliders, autostart, v1 in-memory load, screenshot 480x936); /tmp/opencode/launch_gui.py offscreen 2 s rc 0 stderr empty; py_compile; ambient --dry-run rc 0; sampler --selftest PASS. Screenshot /tmp/opencode/gui_v2.png.
- Step 16 seam for 17: gui.py reads module attrs CONFIG_PATH/PRESETS_PATH at construction (tests patch both, or pass AmbientGUI(config_path=, presets_path=)); launcher just execs `python3 <dir>/gui.py`. QSS trap: pseudo-state must follow the subcontrol (`QSlider::sub-page:horizontal:disabled`); `QSlider:disabled::sub-page:...` misparses and paints the whole widget.
- Step 17: launcher files = ~/.local/share/icons/hicolor/128x128/apps/arena-7-lighting.png (stdlib zlib+struct, dark rounded bg #16161d + violet ring/dot #8b7cf6), ~/.local/share/applications/arena-7-lighting.desktop (Exec /usr/bin/python3 "<proj>/arena-7-lighting/gui.py", quoted path w/ spaces), ~/.local/bin/arena-gui (+x, #!/bin/sh exec). ~/.local/bin already in PATH for bash AND fish → no fish_add_path needed. Shell configs untouched.
- Step 17 check: /tmp/opencode/check_step17.py ALL PASS (a IHDR 128×128 625 B; b keys Type/Name/Exec/Icon/Comment/Categories + exec exists; c timeout-5 offscreen rc 124 stderr empty; d PATH). Icon menu refresh (update-icon-caches / desktop DB) not run — ASSUMED menu picks it up; delete the 3 files to undo.
- Step 18a: README.md rewritten to match v2 — per-zone styles (ambient/static/cycle/breath/off + color + hue offset), quick buttons, presets Save/Load/Delete, 60 Hz note on the CPU-rate slider, config v2 + config.json.v1.bak migration, presets.json, arena-gui launcher, 2 new troubleshooting entries. Setup (a)/(b) lines kept verbatim (paths/unit verified against files).
- Step 18a checks: (b) safe part (mkdir+cp+daemon-reload) rc 0; is-enabled/is-active read-only = enabled/active, NOT re-enabled per instruction; gui.py + arena-gui offscreen timeout rc 124 stderr 0 B; lsusb shows 1038:1a00; status/journalctl/start-on-active rc 0; grep -inE 'arena-ambient|new workflow|half' zero hits; all referenced paths exist. udev sudo line NOT rerun (rule already at /etc/udev/rules.d/99-arena-rgb.rules).
- Step 18a observation: service restarted 02:41:51 before my checks (not me — ASSUMED main session); daemon may already run current code. Remaining in 18: tester pass, housekeeping (archive, AGENTS.md lesson, processes stopped).

## 2026-12-23 — USB-drop hardening + 30% brightness floor (finished)


## Decisions

- Base: 38829e1 (starting commit, `git rev-parse HEAD`); the housekeeper diffs against it.
- Diagnosis (2026-12-23): the speaker's own USB link resets — `usb 3-2: USB disconnect` at 19:54:58 and 20:20:12, re-enumerates ~3 s later as a new full-speed device; no xhci/over-current errors; device is self-powered (AC). At the second drop the agent was idle (Fire TV session idle 20:19:58→20:21:51; first drop coincided with an unrelated Gradle build in SmartTV-Apps). Audio was playing through the card at both drops (pipewire `front:2p` errors). The lighting daemon is the only writer to /dev/hidraw1 (fuser), streaming 64-byte frames at OUTPUT_FPS=60 even when the frame is unchanged. User chose daemon hardening via the question tool.
- Decision: one implementer runs steps 1+2 (same file area, sequential); step 4 (service restart + live verify) is main's (step renumbered when the 30%-floor request arrived).
- Decision: after a reconnect the daemon force-resends the current frame even if identical — the reset speaker lost its LED state.
- Decision: with no --seconds deadline the daemon waits for the device (1 s poll) instead of exiting; startup exit codes 1 (not found) / 2 (permission) unchanged; --no-device output unchanged.
- Decision: tests never touch the real device, real config, or the running service — temp dirs + mocks only.
- Decision: the AppImage bundle carries a copy of ambient.py (build-appimage.sh L40) and stays stale until rebuilt — tell the user in the final report; rebuild only if asked.
- User follow-up (2026-12-23, verbatim): "okay, also make it so the lights never turn off completely, even when there is only black screen. the flashing on and of is anoying. keep them alway at min 30% ti begin with and see how it goes"
- Decision (floor): every zone that is not style "off" keeps final color brightness >= 30% of full scale in the emitted frame (max channel >= ceil(0.30*255)); lifting scales channels proportionally (hue kept); pure-black color (black screen) falls back to the zone's configured color (with hue_offset as the normal path) at the floor; floor wins over a low global brightness setting; style "off" zones stay dark; all-zones-off sleep path unchanged; same math feeds --no-device lines (format unchanged) and must not break skip-identical or the reconnect resend.
- Decision (assumption, stated to the user, no objection yet): zones explicitly set "off" in the app stay off — the floor covers lit zones. Undo: flip the floor condition + tests if the user objects.
- Step 1+2 evidence (implementer report, counts as checked): tests/test_ambient_daemon.py 7/7 OK (2.1 s); tests/run.py 18 passed/0 failed/0 skipped; ambient.py +73/-12 (RECONNECT_POLL_S, identical-frame cache, reconnect wait+resend, deadline-aware, guarded close). Step-1 red confirmed: static scene wrote 1920 B (30 frames) not 64; loss tests died on OSError(19). Implementer ASSUMED: reconnect test uses a cycle config (a static frame would be skipped before the failure); extra test asserts identical resend after ENODEV. Service still runs OLD code until step 4.
- Step 3 evidence (implementer report, counts as checked): floor = MIN_BRIGHTNESS_FRACTION 0.30, pure helpers floor_color/zone_fallback_color at the one chokepoint build_zones (feeds device frame, --no-device and dry-run; off + all-zones-off sleep paths untouched); 5 floor tests added. Red: black ambient (0,0,0) < 77, dim (10,20,30) max 30 < 77, mixed-config lit zones 0 < 77; bright-untouched guard + 7 old tests passed. Green: 12/12 (2.6 s); suite 23 passed/0 failed/0 skipped. --dry-run smoke: dim zone 1a 33 4d (26,51,77), off zone 00 00 00 + brightness byte 0, bright zone c8 64 32 untouched. Implementer ASSUMED: fallback = zone color with hue_offset rotated into the hue; a breath zone rounding to exact black near its trough shows the configured color — current config is 4 ambient zones, so not live.
- Decision: tester pass skipped — 2 changed files (ambient.py, tests/test_ambient_daemon.py); every Done-when point is proven by a step check except the real-world watch (Waiting line).
- Step 4 evidence (main's check, 21:12): `systemctl --user restart arena-7-lighting.service` → active/running, NRestarts=0, PID 1938420, ExecMainStartTimestamp 21:12:05 newer than ambient.py mtime 21:10:33 and sampler.py 15:45:47 (stale-daemon check passed); journal shows "using /dev/hidraw1 (hidraw1)", no crash/restart lines in 65 s; kernel USB log clean since the restart. Skip-identical + floor on the real device/screen: UNVERIFIED until the user watches (Waiting line).

## Problems

- (none yet)

## Ideas

- If drops continue after hardening: lower OUTPUT_FPS 60→30, or move to a rear USB port / different cable (hardware side).

## Code map

1. Daemon loop: `arena-7-lighting/ambient.py` — run_loop() ~L322, emit() ~L339, OUTPUT_FPS=60 L59, OFF_POLL_S L53.
2. Device discovery: `arena-7-lighting/arena_rgb.py` — find_hidraw() (sysfs scan, usage page 0xFFC0), build_frame() (REPORT_ID 0x06, 64 B).
3. Tests: `tests/run.py` discovers test_*.py (QT offscreen); `tests/host_support.py` sandbox helpers.
4. Service: `~/.config/systemd/user/arena-7-lighting.service` (Restart=on-failure, RestartSec=2) runs ambient.py from the project dir.
## 2026-12-23 — floor 30% -> 15%, black-screen glow at the floor (finished)


## Decisions

- Base: 38829e1 (still HEAD; the hardening job's changes are uncommitted in the tree — this tweak sits on top). Archived hardening plan: docs/plans/arena-7-lighting-daemon-hardening-brightness-floor-FINISHED.md.
- Reading of the note: the first sentence is the user observing the black-screen glow (the zone "color" field — what the UI color picker sets); the ask is a dimmer floor (15%), not removing the glow. Undo: if they meant "no glow in that color", change floor_color's fallback.
- Decision: MIN_BRIGHTNESS_FRACTION 0.30 -> 0.15 (floor = ceil(0.15*255) = 39).
- Decision: the pure-black fallback lands at exactly the floor — the configured color (hue_offset rotated in) scaled so max channel == 39 (bright colors come down, dim ones lift). Why: with a plain constant change, a black-screen glow would stay at the configured color's full brightness whenever that is >= the floor — no visible change — and the user asked for a visibly dimmer glow. Non-black colors keep the lift-only floor (never dimmed).
- Decision: sweep "30%" mentions in code + READMEs; docs/plans archives stay as history.
- Decision: tester pass skipped when <=3 files and step checks prove every point (same as the hardening job).

## Problems

- (none yet)

## Evidence

- Step 1 (implementer report, counts as checked): ambient.py MIN_BRIGHTNESS_FRACTION 0.30->0.15 (floor 39); floor_color pure-black path now scales the configured color (hue_offset rotated in) to exactly the floor — bright comes down, dim lifts; non-black stays lift-only; docstring/comment updated. tests/test_ambient_daemon.py: expectations 39, new bright case (249,0,255)->(38,0,39). README.md test line 30%->15%. Red: 3 fails for the right reason (dim gave (26,51,77) not (13,26,39); bright stayed full (249,0,255)), other 10 passed. Green: 13/13 (2.6 s); suite 24 passed/0 failed/0 skipped. Smoke (function level, temp config mirroring live, no device/grim): black input -> all zones (38,0,39), max 39. Sweep: 5 floor-related mentions changed; left sampler.py "30% of rows" (sampler selftest fraction), ambient.py "EMA alpha ~0.30" (smoothness), docs/plans (history), PLAN files (main); README "dim/minimum glow" lines carry no number. ASSUMED: smoke at function level only — a real --dry-run would capture the live screen (not black, out of sandbox). Service on OLD code until step 2.

- Step 2 (main's check, 21:30): `systemctl --user restart arena-7-lighting.service` -> active/running, NRestarts=0, PID 1971731, ExecMainStartTimestamp 21:30:51 newer than ambient.py mtime 21:28:11 and sampler.py 15:45:47 (stale-daemon check passed); journal "using /dev/hidraw1 (hidraw1)", no crash lines in 65 s; kernel USB log clean since the restart. The 15% glow itself: user's eyes (Waiting line).

## Ideas

- (none new; the hardware-suspect line for the USB drops stands in docs/plans/arena-7-lighting-notes.md)
## 2026-12-23 — neutral floor glow, no selected color on black (finished)


## Decisions

- Base: 38829e1 (still HEAD; tree carries the uncommitted hardening + 15% tweak). Archived plans: docs/plans/arena-7-lighting-daemon-hardening-brightness-floor-FINISHED.md, docs/plans/arena-7-lighting-floor-15pct-FINISHED.md.
- Reading of the note: on a dark letterboxed video the weighted-median sample of the screen halves is pure black, so the floor's configured-color fallback lit the selected magenta; the user calls that annoying -> the black-path glow must be neutral (white-grey at the floor), not the selected color. The selected color stays for the styles that use it (static/cycle/breath). Undo: restore the configured-color fallback in floor_color if they change their mind.
- Decision: floor stays 15% (39); only the black-path color changes to (39,39,39). zone_fallback_color and the colorsys import dropped if grep shows no other user.
- Decision: tester pass skipped when <=3 files and step checks prove every point (same as prior jobs).

## Problems

- (none yet)

## Evidence

- Step 1 (implementer report, counts as checked): floor_color black path -> neutral (39,39,39), zone param dropped; zone_fallback_color deleted (grep: no other caller); colorsys import dropped (cycle path uses ambient's own hsv_to_rgb); module docstring updated; two black test cases renamed, expect (39,39,39) regardless of configured color; root + arena README glow lines "in their zone color" -> "dim neutral grey". Red: 2 fails for the right reason (dim-configured black gave (13,26,39); magenta-configured gave (38,0,39) vs expected (39,39,39)), other 11 passed. Green: 13/13 (2.6 s); suite 24 passed/0 failed/0 skipped. Smoke (function level, temp config 249,0,255): black -> (39,39,39); dark non-black (5,0,6) -> (32,0,39) — mirror hues still lift, only pure black goes neutral. Sweep: 4 spots changed; left sampler.py:194 "peak-zone color" (weighting doc), ambient.py:5/29/31/313 (style/pipeline descriptions — static/breath still use the configured color), docs/plans (history), PLAN files (main). ASSUMED: breath-trough pure black also goes neutral now (same floor_color path) — consistent with "no selected color on black". Service on OLD code until step 2.

- Step 2 (main's check, 21:39): `systemctl --user restart arena-7-lighting.service` -> active/running, NRestarts=0, PID 1987031, ExecMainStartTimestamp 21:39:40 newer than ambient.py mtime 21:37:59 and sampler.py 15:45:47 (stale-daemon check passed); journal "using /dev/hidraw1 (hidraw1)", no crash lines in 65 s; kernel USB log clean since the restart. The neutral glow on the real dark-video scene: user's eyes (Waiting line).

## Ideas

- (none new)

## 2026-12-23 — floor 15% -> 5% (finished)

## Decisions

- Base: 3c4d618 (HEAD — the commit the user asked for after round 3; the tree was clean at that commit). Archived plans: docs/plans/arena-7-lighting-{daemon-hardening-brightness-floor,floor-15pct,neutral-floor-glow}-FINISHED.md.
- Decision: MIN_BRIGHTNESS_FRACTION 0.15 -> 0.05 (floor = ceil(0.05*255) = 13). Neutral black path, lift-only-for-non-black, reconnect and skip-identical all unchanged.
- Decision: sweep "15%"/0.15 floor mentions in code + READMEs; docs/plans archives stay as history.
- Decision: tester pass skipped when <=3 files and step checks prove every point (same as prior rounds).

## Problems

- Round 4 step 1: implementer ses_d5b856b46ffeH4a6WCqEznlDwD reported CONTEXT FULL after finishing the tests-first half (tests in tree expect 5%: default 0.05, bright-black (13,13,13), dim lift (4,9,13); red recorded: 2 fails for the right reason — (39,39,39) and (13,26,39) vs the literals — other 11 pass). Rest (ambient.py constant/comment/docstring, README line, checks A-green + B) dispatched to a fresh implementer per the workflow's CONTEXT FULL rule.

## Evidence

- Round 4 step 1 evidence (two implementer reports, count as checked): tests updated first; red recorded; then ambient.py MIN_BRIGHTNESS_FRACTION 0.05 + comment "ceil(0.05 * 255) = 13" + docstring "(5%)", README.md:107 "the 5% brightness floor". Green: 13/13 (2.6 s); suite 24 passed/0 failed/0 skipped. Smoke (function level): black -> (13,13,13); (5,0,6) -> (11,0,13); floor 13. Worker fixed its own check-A failure: the old dim input (10,20,30) sits ABOVE the new floor (max 30 >= 13) so lift-only left it untouched while the literal (4,9,13) implied scaling down — input changed to (2,4,6) -> (4,9,13), intent and literal kept, 13/13 after. Sweep: tests:311 "15%" left (quotes the user's request history, ends "make the lowest 5%"); docs/plans history; sampler.py "glow floor" is a separate concept (max 90, no 15%/0.15); AGENTS.md:9 carries no number. Service on OLD 15% code until step 2.
- Step 2 (main's check, 22:02): `systemctl --user restart arena-7-lighting.service` -> active/running, NRestarts=0, PID 2022919, ExecMainStartTimestamp 22:02:50 newer than ambient.py mtime 21:57:52 and sampler.py 15:45:47 (stale-daemon check passed); journal "using /dev/hidraw1 (hidraw1)", no crash lines in 65 s; kernel USB log clean since the restart. The 5% glow itself: user's eyes (Waiting line).

## Ideas

- (none new)