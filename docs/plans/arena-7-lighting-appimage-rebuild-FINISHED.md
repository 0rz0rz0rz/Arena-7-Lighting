Mode: autonomous

# Plan: Arena 7 Lighting — rebuild AppImage from current tree + smoke test

After a compaction: read this file and PLAN-inbox.md first, then continue at "Now".

## Goal
1. "everything works, GG. Build the AppImage as well for testing" → rebuild `dist/Arena-7-Lighting-0.1.0-x86_64.AppImage` from the current checkout (bundled modules unchanged since last build, but rebuild proves the script on this tree) and smoke-test it so the user can run it themselves.

## Done when
- [x] `bash appimage/build-appimage.sh` exits 0 and dist AppImage exists (cached rebuild).
- [x] `--selftest` offscreen exit 0 + PNG; child-mode probe PASS (no device, no real daemon).
- [x] Report gives the user the path + what they need (udev rule) to run it.
- [x] No commit (not requested).

## Steps
- [x] 1. Rebuild + smoke (selftest PNG, child-mode stand-in probe). Check: exit codes + PNG + probe PASS.

## Now
Step 1 done (rebuild + selftest + child probe all passed). Remaining: main session reports path + udev note to the user.

## Running
- (none)

## Waiting for you
- (none)# Notes

## Decisions
- Repo name: `arena-7-lighting` (GitHub-safe form of "Arena 7 Lighting"), owner 0rz0rz0rz, private, MIT LICENSE. Auto: gh creates it. Undo: `gh repo delete`.
- Plugin id `0rz0rz0rz/arena-7-lighting`, `plugin_api = 43`, layout mirrors Umbriel-Settings (`noctalia-plugin/<id>/`). Auto: id naming. Undo: rename folder + id before push.
- Plugin shares the existing core: helper resolves `arena-7-lighting/` by walking up from pluginDir (fallback env `ARENA_CORE_DIR`); same config file `~/.config/arena-7-lighting/config.json`, same daemon (systemctl --user) as gui.py. Plugin = control surface, daemon renders. Auto: reuse instead of copy. Undo: helper copy into plugin dir.
- Standalone AppImage bundles gui.py + core + PySide6-Essentials only (numpy optional, sampler has stdlib fallback). When `$APPIMAGE` is set, gui.py spawns ambient.py as a child process instead of systemctl. Auto: child-process mode. Undo: gui.py flag `--use-systemd`.
- AppImage build adapts Umbriel's pinned recipe: python-appimage 3.12.15 base + appimagetool 1.9.1, sha256-verified (URLs+pins in Umbriel appimage/pins.sh, read-only reference). No lupa/Luau in the app (PySide6 GUI only).
- Live verification enables the plugin on this machine from a path source (`noctalia msg plugins source add` + `enable`); reversible (source remove/disable). Panel pops up briefly on the user's screen; grim screenshot as evidence.
- Probe results (2026-12-22): pypi+github reachable; /tmp 23G free; lua+luau in /usr/bin; numpy 2.5.5, PySide6 6.12.1 system; keyboard 1038:1a00 present; arena-7-lighting.service active (user unit).
- Auto (filed from inbox): helper never opens /dev (daemon renders); `dry_run: true` accepted + echoed. Config/presets overridable via `ARENA_CONFIG_PATH` / `ARENA_PRESETS_PATH`; presets default = presets.json beside config. quick-all accepts only ambient/cycle/off; set-zone all 5 daemon styles. Undo: hardcode/none.
- Auto (filed from inbox): plugin autostart toggle goes through set-global and persists the config flag only; gui.py additionally runs `systemctl --user enable/disable`. AppImage README mentions the difference. Undo: extend helper set-global with the systemctl call.
- Auto (filed from inbox): step 7 live check — bar widget opens the panel via `noctalia.togglePanel("0rz0rz0rz/arena-7-lighting:main")`; helper failures show as an inline red label under the Global card; daemon status polls every 3 s (onFrameTick). Rerun the logic test after panel edits: `lua /tmp/opencode/test_arena_panel.lua` (harness /tmp/opencode/arena_harness.lua). Undo: none (read-only checks).
- Auto: LICENSE holder = GitHub handle `0rz0rz0rz` ("Copyright (c) 2026 0rz0rz0rz"). Undo: edit the copyright line.

## Code map: Arena 7 Lighting

Root: `<project>/arena-7-lighting/` (Python 3, stdlib + numpy optional + PySide6 for GUI only).

### Modules and roles
- `arena_rgb.py` — hidraw RGB driver + CLI (stdlib only). Protocol docstring lines 4–9: 64-byte output report, byte0 = report id `0x06`, byte1 = cmd `0xA1` (static), 4 zones × 6 bytes at offset 2: `[R][G][B][0x01][0x1E][brightness 0..10]`, terminator `0x0F` at byte 26, rest zero. Zone order 0=left-base, 1=left-rear, 2=right-base, 3=right-rear. VIDPID `1038:1A00` (line 20). `find_hidraw()` (43–72) scans `/sys/bus/hid/devices/*:1038:1A00.*/`, picks the interface whose report descriptor contains usage-page magic `06 c0 ff`, matches major:minor against `/dev/hidraw*`. `build_frame()` 75–89. CLI: `probe` | `set [R G B] | --left R,G,B --right R,G,B [--brightness 0..10]` | `off`, `--dry-run`; exit codes 0 ok / 1 no device / 2 permission.
- `sampler.py` — screen sampler. grim PPM/P6 via `grim -t ppm -` with 2 s timeout + kill/reap (`capture_ppm` 265–292, `GRIM_TIMEOUT_S` line 28). `sample_pair(rgb, w, h, state)` (206–241): mean of outer left/right thirds (middle ignored), EMA smoothing (alpha from state, default 0.3); dark third (mean < 64 all channels) falls back to prominent vivid color from 5-bit bins scored count×sat×value with 1/2000 floor (lines 30–36, 93–107); numpy fast path + stdlib fallback, 8-worker ThreadPool. `--once` prints `left R,G,B` / `right R,G,B`; `--selftest` = 4 synthetic cases (296–350) — the only tests in the project.
- `ambient.py` — daemon (main entry for the service). Loop: capture at cfg fps (only when a zone is "ambient"), output at fixed `OUTPUT_FPS = 60` (line 58) with lerp between captures; per-zone styles ambient/static/cycle(10 s)/breath(4 s)/off (lines 25–31, 268–296); off zones get brightness byte 0 (299–307). **Flush after every frame** (343–348) — hidraw buffers ~8 KB. Config hot-reload on mtime (366–368). Capture failure: hold last color, throttled log (395–405). CLI (431–440): `--config PATH --no-device --dry-run --seconds N`.
  - Config: `~/.config/arena-7-lighting/config.json` (line 48). v2 schema (74–79): `{"version":2,"global":{brightness 0-100,fps 1-30,smoothness 0-100,autostart},"zones":[{style,color,hue_offset} ×4]}`. v1→v2 migration (129–167): mode fans out to per-zone styles; `load_config` (229–265) copies original to `config.json.v1.bak` (never overwritten) and rewrites as v2; unwritable dir keeps in-memory v2. `sanitize()` (207–226) = legacy v1 view. UI maps: brightness/100×10, smoothness→alpha 0.05..1.0 (82–89).
- `gui.py` — **PySide6** (QtWidgets) GUI v2 (lines 29–34). One dark card window (min width 440, resize 480×h): quick row (All Ambient/Cycle/Off), 4 zone cards (style combo, color swatch, hue slider — 279–324), Global card (Brightness/Update rate/Smoothness sliders, autostart checkbox, Start/Stop + status label), Presets card, inline error label; QSS theme 56–175. Owns the v2 config: every change writes full file atomically (tmp+rename, 212–226); v1 converted in memory on load. Service control via `systemctl --user` subprocess (494–504); status poll `is-active` every 3 s (528–536). Presets in `presets.json` (GUI-only). Test seams: module attrs CONFIG_PATH/PRESETS_PATH + `set_zone_color()` (17–21). `arena-gui` wrapper lives in `~/.local/bin` + .desktop entry (README 50, FINISHED step 17).

### Service + udev
- `arena-7-lighting.service` — user systemd unit, `ExecStart=/usr/bin/python3 "<project>/arena-7-lighting/ambient.py"`, `Restart=on-failure`, `RestartSec=2`, `WantedBy=default.target`; installed to `~/.config/systemd/user/` (README 36).
- `99-arena-rgb.rules` (1 line): `KERNEL=="hidraw*", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1a00", GROUP="input", MODE="0660", TAG+="uaccess"` → `/etc/udev/rules.d/` + `udevadm control --reload && trigger --subsystem-match=usb` (README 30). AGENTS.md: uaccess alone did not work; GROUP="input" MODE="0660" is what works.

### Fixed rules worth carrying (AGENTS.md + docs/plans/arena-7-lighting-FINISHED.md)
- Flush per 64-byte frame; keep grim's 2 s capture timeout; restart `arena-7-lighting.service` after editing ambient.py/gui.py; smoke-test the device with ~10 s of continuous writes before trusting single-write probes.
- User's product rules (FINISHED goals 8–13): mood-mirroring lighting, per-zone styles, high-fidelity dark custom-slider GUI, presets, autostart toggle, launcher entry; v1 file kept as `config.json.v1.bak`, never overwritten.

## Noctalia reference (Umbriel-Settings, read-only)

Noctalia: `/usr/bin/noctalia`, **v5.8.0** (`noctalia -v`). Project: `<umbriel-reference>`.

### 1. plugin.toml schema
`<umbriel-reference>/noctalia-plugin/umbriel-settings/plugin.toml` (59 lines):
Top-level fields: `id` (`author/plugin`), `name`, `version`, `plugin_api` (API level, here 43), `author`, `license`, `icon` (glyph name), `description`, `dependencies` (CLI commands the plugin may run), `tags`.
`[[widget]]` = bar widget (`id`, `entry`, nested `[[widget.setting]]` with `key`/`type`/`label_key`/`description_key`/`default`/`options[{value,label_key}]`).
`[[panel]]` (`id`, `entry`, `width`, `height`, `placement`, `position`, `keyboard_focus`, `dismiss_on_outside_click`, `capture_keys`).

### 2. Panel and bar widget registration + API
- Registration is manifest-only: `[[panel]]`/`[[widget]]` entries name a `.luau` file; the host loads it and calls exported global lifecycle functions.
- `panel.luau`: thin wrapper — requires `lib/shell.luau`, defines `layout(_, parts)` via global `ui.column`, delegates `onOpen/onClose/onFrameTick/onConfigChanged/onKey/onDrop/onExit`.
- `bar.luau`: exports `update()`, `onClick()` → `noctalia.togglePanel("<id>:main")`, `onExit()`. Renders via globals `ui.row/ui.glyph/ui.label` + `barWidget.render(...)`, reads settings with `noctalia.getConfig(...)`, watches state with `noctalia.state.watch(...)`.
- Shell commands go through `lib/helper.luau` `M.call(command, request, cb, opts)`:
  - Request/response files: `dataDir/run/<command>-<runId>-<counter>.req.json` / `.res.json`; dataDir = `noctalia.pluginDataDir()`.
  - Invocation: `{"python3", "-Xpycache_prefix=" .. dataDir .. "/pycache", pluginDir .. "/umbriel_settings.py", command, "--request", requestPath, "--response", responsePath}` via `noctalia.runAsync(argv, cb, timeout)`; max 8 concurrent commands.
  - Helper prints a small status JSON to stdout (`{ok:true,...}`); payload read async from `.res.json`. Timeouts: write commands 60 s, reads 20 s.
- Other noctalia.* APIs observed: `pluginDir`, `pluginDataDir`, `mkdirAll`, `writeFile`, `readFile`, `readFileAsync`, `fileExists`, `removeFile`, `json.encode/decode`, `nowMs`, `notify`, `getSetting`, `getColor`, `state.set`, `string.trim`, `fuzzyScore`, `appIconPath`, `getenv`, `copyToClipboard`.

### 3. Plugin install/enable on this machine
- Offline: `noctalia plugins lint [path ...]` (0 errors/0 warnings on umbriel-settings, no writes). Instance: `noctalia msg plugins list | enable <author/plugin> | disable | source list|add|remove | update <source-name>`.
- `noctalia msg plugins source add <name> <git|path> <location>`; enabled list in `~/.local/state/noctalia/settings.toml` `[plugins] enabled` (mirror in `~/.config/noctalia/noctalia-config.toml:73`).
- Git sources: `~/.local/state/noctalia/plugins/sources|materialized/{official,community}`; path sources used in place.
- Per-plugin data: `~/.local/state/noctalia/plugins/data/<author>/<plugin>/` (cache/, pycache/, run/). Log: `~/.cache/noctalia/noctalia.log`.
- Install flow: `noctalia plugins lint <dir>`, `noctalia msg plugins source add <name> path <parent-of-plugin-dir>`, `noctalia msg plugins enable <id>`.

### 4. AppImage build recipe (Umbriel, reference)
- `appimage/build-appimage.sh` (134 lines) + `fetch-pinned.sh` + `pins.sh` (sha256-pinned python-appimage base 3.12.15, appimagetool 1.9.1) + `recipe/` (entrypoint.sh, .desktop) + `requirements.lock` (PySide6==6.12.0, tomlkit, lupa; PIP_NO_INDEX=1).
- AppDir via python-appimage; bundles python package + shared UI; massive Qt prune (57–111) with readelf NEEDED check; package via extracted appimagetool (no FUSE), zstd, mksquashfs block 256K, compression 22 → `dist/<Name>-<version>-<arch>.AppImage`.
- Our app needs no lupa (PySide6 GUI only); bundle PySide6-Essentials, prune like Umbriel.

### 5. Noctalia community validator (optional, later)
- Umbriel runs Noctalia's official validator offline: `~/.local/state/noctalia/plugins/sources/official/repo/.github/actions/validate-plugins/validate-plugins.py`. Could run on our plugin before push (nice-to-have).
## Step 1 check (helper)
- `python3 noctalia-plugin/arena-7-lighting/tests/test_arena_helper.py` → passed=21 failed=0 errors=0 skipped=0; real-config `state` CLI run: exit 0, config sha256 unchanged (read-only proven).

## Step 2 check (scaffold)
- `noctalia plugins lint noctalia-plugin/arena-7-lighting` → 0 errors, 0 warnings (icon `lightbulb` valid; widget id renamed main→bar: lint rejects duplicate entry ids across [[widget]]+[[panel]]).
- Parse: `/usr/bin/luau /tmp/opencode/parse_check.luau` (generated by gen_parse_check.py; CLI has no loadfile/io, so contents are inlined into loadstring) → bar.luau, panel.luau, lib/helper.luau all PARSE OK; `python3 -c "import tomllib;tomllib.load(open('noctalia-plugin/arena-7-lighting/plugin.toml','rb'))"` → OK.

## Step 3 check (panel UI)
- `noctalia plugins lint noctalia-plugin/arena-7-lighting` → 0 errors, 0 warnings. Parse: `/usr/bin/luau /tmp/opencode/parse_check.luau` → bar/panel/helper PARSE OK.
- Headless logic test (harness reused): `lua /tmp/opencode/test_arena_panel.lua` → PANEL LOGIC OK; 318 callbacks, slowest 0.2 ms (≤ 25 ms budget). Harness: /tmp/opencode/arena_harness.lua = Umbriel tests/harness.lua copy + 2 patches (argv assert → arena_helper.py; failure payloads written to the .res.json like the real helper).

## Step 8 check (docs)
- `head -3 LICENSE` → MIT + "Copyright (c) 2026 0rz0rz0rz"; `grep -c ""` → README.md 92, plugin README 77 lines. Files: LICENSE, README.md, noctalia-plugin/arena-7-lighting/README.md, docs/notes/noctalia-plugin-api43.md, + 4 pointer lines in arena-7-lighting/README.md.
- Noctalia commands in docs: lint (run, steps 2/3), `msg plugins source add`/`enable` (PLAN-notes §3 syntax, Umbriel pattern), `msg panel-toggle` (`noctalia msg --help` rc=0 + Umbriel README); live runs = step 7. `bash -n appimage/build-appimage.sh` skipped (not step 8).

## Step 7 check (live Noctalia)
- lint 0/0; `noctalia msg plugins source add` truncates locations at spaces (msg splits args on whitespace) → source entry written directly into ~/.local/state/noctalia/settings.toml (backup .bak/settings.toml.20261222-102825) + `config-reload`; `plugins list` → `0rz0rz0rz/arena-7-lighting [arena-7-lighting] 0.1.0 enabled requires python3, systemctl`.
- Screenshot docs/screenshots/plugin-panel.png 2560×1440, 565902 B; panel crop 449×735 std 37.8 (non-uniform); shows header "Arena 7 Lighting", quick row, zone cards w/ select+colorPicker+hue slider. First capture at +0.6 s caught "Loading…" shell — panel needs ~1.5-2 s for helper state. noctalia.log: plugin loaded (2 entries), no arena errors.
- set-zone zone0 static red: helper exit 0, config sha 1a9138…→fe62… same second (mtime 1797931884), service active PID 3193665 unchanged; restored atomically, sha256 back to 1a9138… identical.

## UI facts verified in Step 3 (noctalia.d.luau + official repo @ 21e572e)
- Available at api 43: ui.column/row/scroll/label/glyph/button/select/slider/toggle/colorPicker (API 41)/input/box/separator/progress; closures valid as handlers (API 9); panel.render/setNeedsFrameTick (API 18)/onFrameTick(deltaMs); palette roles on_surface_variant, surface_container, error, outline_variant, primary (all used by official plugins).
- Unavailable (api > 43): ui.segmented (60), ui.fillLabel (51), label.shadow (51). Handler args are strings: select onChange (index, text); slider onChange value + onDragEnd no-args; toggle "true"/"false"; input uncontrolled (value seeds once, stable key keeps text, fresh key re-seeds).
- Sliders commit on onDragEnd, never onChange: the host fires onChange as an echo when a render moves a slider (Umbriel ui/controls.luau pattern; harness echoSliderValues models it).

## Step 1 check (picker width + bar follow) — live part FAILED, step unticked
- Passed: lint 0/0; luau parse bar/panel/helper OK; `lua /tmp/opencode/test_arena_panel.lua` → PANEL LOGIC OK (rerun after panel edits, per inbox).
- Failed live: panel centered (outer 1056..1492, center 1274 vs 1280) and picker fills card (~386 px) after config-reload + plugins update. FRESH-title probe proved Lua reloads per open; manifest width 460→300 probe changed nothing → manifest cached in shell PID 1539. width=100 probe → picker unchanged → host ignores the prop.
- Reload paths out of scope: `plugins disable/enable` writes settings.toml; restarting noctalia stops a program we did not start.

## Step 2 check (picker width, live) — PASSED
- lint 0/0; luau parse bar/panel/helper OK; `lua /tmp/opencode/test_arena_panel.lua` → PANEL LOGIC OK (318 callbacks, 0.2 ms).
- `noctalia msg plugins disable/enable` → `plugins list`: arena-7-lighting enabled. panel-toggle + 2.2 s + grim /tmp/opencode/step2-check.png: picker SV square + hue strip x 1080..1239 = 160 px vs card x 1068..1480 = 413 px. Panel outer ≈1056..1492 (center 1274 vs 1280): still centered on msg-toggle (no click context; follow test needs a real widget click).

## Step 1 check (expandable picker) — PASSED
- lint 0/0; luau parse bar/panel/helper OK; `lua /tmp/opencode/test_arena_panel.lua` → PANEL LOGIC OK (326 callbacks, slowest 0.3 ms). New asserts: default collapsed (swatch:0..3, no color:*), swatch:1 onClick → color:1 in tree + swatch gone, reopen → collapsed again. Harness needed no patch (ui.box already mocked).
- Live: panel-toggle + 2.2 s + grim /tmp/opencode/collapsed-check.png: 4 cards, each select + 24×24 swatch (red/blue/green/orange at x 1193..1216, pitch 146 px) + hue row; no picker; all 4 cards in view vs ~1.5 in step2 (pitch ~310 px). Outer 460×640 is manifest-fixed, unchanged. Expansion not clickable via CLI — logic test covers it.

## Step 1 check (accordion) — PASSED
- lint 0/0; luau parse bar/panel/helper OK; `lua /tmp/opencode/test_arena_panel.lua` → PANEL LOGIC OK (329 callbacks, slowest 0.2 ms). New asserts: swatch tooltip; expand keeps swatch visible; click on the open zone collapses; zone 2 swatch collapses zone 1 (accordion); reopen resets all four.
- Live: `noctalia msg panel-toggle "0rz0rz0rz/arena-7-lighting:main"` (bare `main` = unknown panel error) + 2.2 s + grim /tmp/opencode/accordion-check.png + panel-close ok. Crop /tmp/opencode/accordion-crop.png: 4 cards, select + 24×24 swatch (pure red at x~1193) + hue row, no picker; 548 saturated body pts = the 4 swatches.

## Step 1 check (AppImage rebuild + smoke) — PASSED
- `nice taskset -c 0-7 bash appimage/build-appimage.sh` → exit 0 (log /tmp/opencode/appimage-rebuild-build.log); dist AppImage 43375096 B re-stamped mtime 1797935496 (2026-12-22 11:31:36, was 1797932018/10:33:38); same size = deterministic rebuild.
- Selftest: `QT_QPA_PLATFORM=offscreen ARENA_SELFTEST_OUT=/tmp/opencode/appimage-rebuild-selftest.png ./dist/Arena-7-Lighting-0.1.0-x86_64.AppImage --selftest` → exit 0, PNG 42753 B, 480×888 (propagateSizeHints warning benign).
- Child probe: /tmp/opencode/arena_appimage_child_probe.py vs fresh --appimage-extract → 10/10 PASS exit 0. TRAP: run it with the REAL bundled interpreter `opt/python3.12/bin/python3.12`, not `usr/bin/python3.12` (that is a bash wrapper; child cmdline then starts with /bin/bash and the argv assertion fails — first run 9/10). No device touched, no systemd; user daemon PID 3193665 unchanged.

## Filed from PLAN-inbox (housekeeping 2026-12-22)
- AppImage child mode is driven by the ARENA_CHILD_CMD stand-in (/tmp/opencode/arena_appimage_child_probe.py, 10/10); AppRun passes args/env through; rebuilds are cached/fast (appimage/cache/).
- PLAN-inbox.md: agents APPEND, never rewrite — one step agent dropped earlier lines once (2026-12-22); main session restored them at 10:35.
