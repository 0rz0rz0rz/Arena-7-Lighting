Mode: autonomous

# Plan: Arena 7 standalone → Umbriel-style webview app

After a compaction or in a new session: read this file and PLAN-inbox.md first,
then continue at "Now".

## Goal
1. "make the stand alone appimage follow automatic noctalia shells theme changes"
2. "make the arena 7 stand alone app follow the coding design of the umbriel-settings app" → Rebuild the standalone AppImage like Umbriel-Settings: a Python/Qt host running Arena's `panel.luau` UI in a QtWebEngine view, themed by Noctalia the way Umbriel does it now.

## Done when
- [x] The standalone window renders Arena's controls (quick row, 4 zone cards, global, presets) in the Umbriel/Noctalia Material You look (webview), not native QSS. (steps 5-7) PASSED (test): `main.py --selftest` offscreen → labels Left base/Global/Presets/Arena 7 Lighting, console+host errors []; PNG /tmp/opencode/arena-selftest-real.png (480x760, 2085 colors) shows quick row + 4 zone cards + Global in teal Noctalia look; app_window.py uses QWebEngineView, zero setStyleSheet/QSS.
- [x] A Noctalia theme change restyles the window live (watcher → CSS vars); source order like Umbriel: user-template palette → qt6ct KDE scheme (`noctalia.colors`) → Qt palette. (steps 4,6) PASSED (test): /tmp/opencode/arena-theme-live/probe.py 9/9 — real QFileSystemWatcher on a qt6ct fixture: rewrite scheme → one `changed` signal, css `--primary` #78c88c→#c8505a; unrelated usage_counts.json write → no signal; app_window.py:101 `theme.changed.connect(bridge.themeCss.emit)`. Order tiers each tested: palette file wins ("noctalia"), then qt6ct, then Qt.
- [x] Without Noctalia it still looks right (Qt-palette fallback). (step 4) PASSED (test): empty XDG sandbox → load_roles source "qt", css `--primary` == Qt palette Highlight (#308cc6), css non-empty; render tests sandbox the same way.
- [x] In the AppImage (no systemd) Start/Stop/status spawn+watch `ambient.py` as a child; with systemd they use `systemctl --user`. (step 3) PASSED (test): test_child start/stop/status lifecycle with fake ARENA_CHILD_CMD + systemctl-stub path (run.py); bundled python's /proc environ shows APPIMAGE+APPDIR set by the AppImage runtime → child mode automatic.
- [x] The Noctalia plugin (`panel.luau`/`bar.luau` + `arena_helper.py`) keeps working unchanged. (steps 2-3 keep the helper CLI + file contract) PASSED (test): CLI `state --response` → ok/config JSON; run() tested; panel.luau (11:10) + plugin.toml (10:52) predate the job's first file (12:40) and their diff vs HEAD is the earlier accordion/follow plans; bundled copies byte-identical to repo.
- [x] `bash appimage/build-appimage.sh` produces an AppImage that renders offscreen and bundles lupa + QtWebEngine + the shared UI. (step 8) PASSED (test): dist AppImage (13:05, newer than every runtime file) offscreen `--selftest` → labels, errors []; extract shows lupa 2.8, QtWebEngineProcess + libQt6WebEngineCore.so.6, ui_shared/{panel.luau,lib,arena_helper.py}.
- [x] Tests pass: render (non-empty tree, expected labels, zero Lua errors), helper `run()`, theme (`--primary`), child start/stop/status. (step 9) PASSED (test): `python3 tests/run.py` → passed 11, failed 0, skipped 0.

## Steps
M1 — checkout app renders offscreen with Noctalia colors (no AppImage yet):
- [x] 1. Vendor host core: `arena-7-lighting/host/{runtime.py,bridge.py,paths.py}` from Umbriel (adapt paths for Arena; UI dir = `noctalia-plugin/arena-7-lighting`, entry `panel.luau`). Check: `python -c` imports; LuaHost boots a trivial inline `.luau`, `render()` → non-empty tree.
- [x] 2. SPIKE — Arena `host/api.py` (noctalia/panel globals; `runAsync` runs `arena_helper.py` in-process) + add `arena_helper.run(argv)`. Check: LuaHost boots `panel.luau` with `api.globals()`; onOpen→state; tree contains "Left base"/"Global"/"Presets"; zero Lua errors. PASSED: probe found all labels, zero Lua errors, load_core OK; CLI main() unchanged.
- [x] 3. `arena_helper.py` child-mode daemon (port `gui.py` `_child_argv/_start_child/_stop_child/_poll_status`; spawn `ambient.py` when `$APPIMAGE`/no systemd). Check: child start/stop/status with a fake `ARENA_CHILD_CMD`. PASSED: 18/18 checks in /tmp/opencode/arena-child-test/test_child.py.
- [x] 4. Theme resolver: `noctalia_theme.py` + `kde.py` (Qt-free). Check: `load_roles()` on a `noctalia.colors` fixture → surface+primary; `css_variables()` `--primary` equals the fixture's. PASSED: /tmp/opencode/arena-theme-test/test_theme.py → PASS (surface #11172a, primary #78c88c from fixture; `--primary: #78c88c;` in css; load_roles source "qt6ct" via XDG_CONFIG_HOME override).
- [x] 5. Vendor web renderer: `host/web/{index.html,renderer.js,style.css,dragdrop.js}` + `fonts/` (verbatim). Check: files present; a sample tree maps to expected DOM/classes. PASSED: files present at sane sizes; `node --check` OK; channel name `host` matches bridge; all 12 panel.luau ui kinds dispatched.
- [x] 6. `host/theme.py` + `app_window.py` + `.probes/render_probe.py` (offscreen WebEngine). Check: probe → non-blank PNG + tree has the Arena labels.
- [x] 7. `main.py` entry (run `panel.luau`, QApplication, AppWindow, icon, single instance); retire native `gui.py`. Check: `python -m …` offscreen renders Arena's panel with config + Noctalia colors. PASSED: selftest → labels found, errors [], theme source "qt6ct" (real Noctalia), PNG /tmp/opencode/arena-selftest.png; 2nd launch exits 0 (single instance). gui.py deleted; entrypoint.sh still references it (step 8).
M2 — AppImage:
- [x] 8. Build: rewrite `build-appimage.sh` + requirements/pins/lock (lupa, tomlkit, PySide6-WebEngine) + entrypoint + `.desktop`. Check: build produces an AppImage; offscreen selftest renders from it. PASSED: build exit 0 → dist/Arena-7-Lighting-0.1.0-x86_64.AppImage (134M); offscreen selftest from the bundle: labels found, console_errors [], host.errors [], theme qt6ct, PNG /tmp/opencode/arena-selftest.png.
- [x] 9. Tests + docs: render / helper `run()` / theme / child tests; minimal README + project AGENTS.md. Check: tests pass.

## Now
All 9 steps done; plan complete. Remaining: commit + push only if the user asks (not requested).

## Running
- Verification run (all stopped): tests/run.py; theme probe; `main.py --selftest` (real env); AppImage `--selftest` (offscreen); AppImage window offscreen twice (killed by PID/ group; leftover children 756163/756166 killed by PID); `main.py` brief run (timeout rc 124); helper CLI `state`; AppImage `--appimage-extract` in /tmp/opencode (removed).

## Waiting for you
- (none planned — no commit/push requested; global AGENTS.md untouched by instruction)
# Notes

## Step 1 result (host core vendored)
- Check: `python3 /tmp/opencode/arena-host-probe/probe.py` → PASS: imports paths/runtime/bridge; shared_ui_dir() = `<root>/noctalia-plugin/arena-7-lighting`; LuaHost booted a trivial .luau, onOpen tree rendered (column, 2 children, 0 errors).
- Import pattern mirrors gui.py: `sys.path.insert(0, .../arena-7-lighting/host)` then plain imports (hyphen blocks package import; no __init__.py added).
- bridge.py DOES import PySide6.QtCore (inherent: it is the QWebChannel object); system PySide6 6.12.1 present, nothing installed. runtime.py/paths.py are stdlib+lupa only.
- host/paths.py: CHECKOUT_UI = PACKAGE_DIR/`../noctalia-plugin/arena-7-lighting` (host is 1 level under the package dir, unlike Umbriel's 2); override env `ARENA_7_LIGHTING_UI_DIR`; BUNDLED_UI = `arena-7-lighting/ui_shared` (step 8 must copy UI there); app_data_dir = `$XDG_DATA_HOME/arena-7-lighting/app-ui` (inlined, no umbriel_core).
- runtime.py: `start()` default entry is now `panel.luau`; error prefix "arena-7-lighting UI error". Step 2's api.py must supply `panel`/`noctalia` globals via `start(globals_=...)`.

## Decisions
- Rebuild = vendor Umbriel-Settings' standalone host into Arena (copy its MIT files, attribute), not reimplement. Umbriel is the reference at <umbriel-reference>.
- UI = Arena's existing `noctalia-plugin/arena-7-lighting/panel.luau` (+ `lib/helper.luau`), unchanged; the host runs it as the app entry (it already defines onOpen/onClose/onFrameTick and uses ui.*+panel.*). No new app.luau wrapper unless sizing demands it.
- Backend = `arena_helper.py` (stdlib-only). Add `run(argv)` like `umbriel_settings.py` so the host calls it in-process; keep the CLI main() for the plugin.
- Helper contract stays file-based (req/res JSON); `lib/helper.luau` reads the response file, so in-process run() must write it (umbriel's run() does).
- Theme source order = Umbriel's `noctalia_theme.load_roles()`: user-template palette file → qt6ct KDE scheme (`noctalia.colors`) → Qt palette. On this machine kcolorscheme+qt are enabled, so the KDE fallback already yields Noctalia colors. Template install (edits Noctalia config) is optional setup, not required to follow; back up before any config edit.
- Theme delivery = `css_variables()` → `bridge.themeCss` → renderer injects `<style id="theme">`; ui nodes use role names (`fill="surface_container"`, `color="on_surface_variant"`) that resolve to those vars. Arena's panel.luau already uses these role names + literal swatch colors.
- AppImage child daemon: port `gui.py` child_mode logic (_child_argv/_start_child/_stop_child/_poll_status) into arena_helper/host; active when `$APPIMAGE` set or no systemd. Child handle must live in the host process (in-process run() keeps it alive across calls).
- Core path inside AppImage: `arena_helper.load_core()` walks up for `arena-7-lighting/ambient.py`; in the bundle the helper sits in ui_shared while ambient.py is in arena_lighting → entrypoint/host must set `ARENA_CORE_DIR` (verify in step 5/8).
- Native `gui.py` retired (replaced by the webview host). Daemon `ambient.py` + `arena_rgb.py` + `sampler.py` stay (helper + child use them).
- Build reuses Umbriel's base-image/appimagetool pins; add wheel pins for lupa==2.8, tomlkit==0.15.2, PySide6-WebEngine (match Umbriel's PySide6 6.12.0 line; Arena was on 6.12.1-Essentials). Prune Qt like Umbriel's build (keep WebEngine/WebChannel/PrintSupport/QML-Quick/OpenGL, en-US locale, QtWebEngineProcess); keep the readelf NEEDED gate.
- Testing: mirror Umbriel's headless approach (QT_QPA_PLATFORM=offscreen). Old `--selftest` used QWidget.grab(); the webview needs Umbriel's render-test style (tree non-empty + no Lua errors). Keep `.probes/` scripts out of the repo tree.

## Problems
- (risk) WebEngine bundling is large (~140 MB AppImage) and pruning is fiddly; Umbriel's build-appimage.sh is the template + readelf gate.
- (risk) lupa wheel must be pinned/available for the build's PIP_NO_INDEX fetch.
- (risk) panel.luau is a 460x640 attached panel; as a standalone window confirm it lays out well (may need a wrapper/size tweak).
- (risk) arena_helper must find ambient.py inside the AppImage (ARENA_CORE_DIR / co-location) — easy to miss.
- (risk) Noctalia writes templates atomically (new inode) → a QFileSystemWatcher file watch ends; use Umbriel's watch_with_parents (watch folders too, re-add).

## Spike findings (step 2) — confirmed read-only, low risk
- Umbriel `runtime.py` UI_KINDS already implements every `ui.*` widget Arena's `panel.luau` uses: column row scroll label box button toggle slider colorPicker select input.
- Umbriel `api.py` already provides every `noctalia.*` global Arena's `panel.luau` + `lib/helper.luau` call: pluginDir pluginDataDir mkdirAll writeFile readFile readFileAsync fileExists removeFile runAsync nowMs json.encode/decode string.trim.
- So the spike is wiring `runAsync`→`arena_helper.run()` + pointing paths at Arena, NOT building widget/API support. The file-based helper contract (write req → runAsync → readFileAsync res) is already Umbriel's runAsync shape.
- STEP 2 PASSED: panel.luau renders all labels (Left base/rear, Right base/rear, Global, Presets, Arena 7 Lighting) under LuaHost, zero Lua errors; run(argv) in-process; CLI main() byte-identical; load_core finds ambient.py in checkout.
- CRITICAL for steps 6/7: QtScheduler (bridge.py) delivers helper callbacks ONLY on the GUI thread via the Qt event loop. app_window must own a QApplication and pump processEvents()/run a loop, else no helper callback fires and the tree stays empty (probe confirmed: empty before pumping, populated after).

## Step 3 result (child-mode daemon in arena_helper.py)
- Check: `python3 /tmp/opencode/arena-child-test/test_child.py` → RESULT: PASS, 18/18 (child start→pid alive→status running across two run() calls→stop→pid gone→status stopped; systemctl stub path untouched, no child spawned; CLI main() exit 0). Step-2 probe re-run: PROBE PASS.
- Child mode = `$APPIMAGE` set OR `systemctl` binary missing (`child_mode_default()`); handle is module-level `_child_proc` (survives in-process run()); `ARENA_CHILD_CMD` (shlex-split) overrides child argv. Default argv: `[sys.executable, ambient.__file__, --config config_path()]` (same shape gui.py used).
- `service_status()` is child-aware too, so `state` in `cmd_state`/panel reports the child under AppImage. Step 8: AppImage sets $APPIMAGE at runtime → child mode automatic; no extra wiring needed.

## Step 4 result (theme resolver vendored)
- Check: `python3 /tmp/opencode/arena-theme-test/test_theme.py` → PASS: fixture .colors (XDG_CONFIG_HOME override) → read_scheme (17,23,42)/(120,200,140); palette_from_kde_scheme surface=#11172a primary=#78c88c; load_roles source "qt6ct"; css_variables emits `--primary: #78c88c;`.
- host/kde.py: inlined `xdg_config_home` (was umbriel_core.paths); dropped titlebar functions (titlebar_theme.py not vendored). host/noctalia_theme.py: `import kde` flat (sys.path pattern); DATA_DIR_NAME="arena-7-lighting"; dropped template-install machinery (tomlkit/backups not vendored — Ideas item if ever needed).

## Step 5 result (web renderer vendored verbatim)
- Check: sizes sane (index 608B, renderer 23693B, style 8642B, dragdrop 7573B, fonts ttf 2.4MB + map 134894B + LICENSE); `node --check` OK on both js (v26.15.0); all files byte-identical to Umbriel except the one attribution line prepended.
- Channel contract verified: renderer.js reads `channel.objects.host` + signals glyphMap/renderTree/themeCss + slots ready/invoke/key — exactly bridge.py's Bridge members; step 6 MUST `channel.registerObject("host", bridge)` (Umbriel app_window.py:138 pattern).
- All ui kinds panel.luau uses (column row label button slider toggle select input box scroll colorPicker) are dispatched by renderer.js; column/row/box via default div.
- index.html `<title>` still says "Umbriel Settings" (verbatim rule) — step 7 may retitle; CSP allows only file:/qrc:/inline-style, so fonts must load from the web dir (file://), no CDN.

## Step 6 result (webview window + offscreen probe)
- Check: `QT_QPA_PLATFORM=offscreen python3 .probes/render_probe.py` → PASS: labels Left base/Global/Presets/Arena 7 Lighting found, console_errors [], host.errors [], 6 painted colors, PNG /tmp/opencode/arena-render-probe.png shows the full panel (quick row, 4 zone cards, Global sliders at live config values). Real config untouched (probe sandbox: ARENA_CONFIG_PATH + XDG dirs in /tmp).
- app_window.py: slim Umbriel (no desktop watcher/try-mode/window-state/statusBar; quit_on_signals kept for step 7). Frame timer is continuous 16 ms — panel.luau accumulates deltaMs itself, Umbriel's per-frame re-arm doesn't exist here. Theme in the probe = Qt-palette fallback (sandbox has no Noctalia files); Noctalia colors proven only by step 4's test.
- Step 7 needs: main.py = QApplication → AppWindow → show → quit_on_signals(app, win) → app.exec(); clean exit = probe's teardown order (scheduler pools shutdown → deleteLater → sendPostedEvents(DeferredDelete)). panel.luau reads no APP options; onClose/onExit both just bump helper.generation.

## Step 7 result (main.py entry, gui.py retired)
- Check: `QT_QPA_PLATFORM=offscreen python3 arena-7-lighting/main.py --selftest` (real env) → PASS: labels Left base/Global/Presets/Arena 7 Lighting found, console_errors [], host.errors [], theme source "qt6ct" (real Noctalia kcolorscheme, not the Qt fallback), PNG /tmp/opencode/arena-selftest.png viewed (full panel, Noctalia teal accents), exit 0. Single-instance smoke: 2nd offscreen launch exits 0 at once (raised running window), 1st killed by PID.
- main.py mirrors gui.py's sys.path pattern + Umbriel app.py order; `--selftest` interface kept: $ARENA_SELFTEST_OUT (default /tmp/opencode/arena-selftest.png), prints path, no exec; teardown = pools shutdown → deleteLater → DeferredDelete. Never touches the daemon (panel `state` is read-only).
- Icon = appimage/recipe/arena-7-lighting.png; candidates tried: $ARENA_APP_ICON, beside main.py, checkout recipe path. Step 8: copy the icon beside main.py inside the AppImage (or set ARENA_APP_ICON in entrypoint).
- PENDING step 8: `appimage/recipe/entrypoint.sh` still execs gui.py (now deleted) → must run main.py; build-appimage.sh still `cp`s gui.py → copy main.py/instance.py/app_window.py + host/ + web/ + UI to ui_shared instead.

## Step 8 result (AppImage build)
- Check: `bash appimage/build-appimage.sh` → exit 0, dist/Arena-7-Lighting-0.1.0-x86_64.AppImage 134M; `QT_QPA_PLATFORM=offscreen ./dist/*.AppImage --selftest` → exit 0, labels Left base/Global/Presets/Arena 7 Lighting, console_errors [], host.errors [], theme source qt6ct, PNG /tmp/opencode/arena-selftest.png (full panel, Noctalia teal). stderr "QVulkanInstance: Failed to initialize Vulkan" is benign offscreen noise.
- Deps = lupa 2.8 + PySide6 6.12.0 meta (pulls Essentials/Addons/WebEngine/Pdf) + shiboken6; hashes mirrored verbatim from Umbriel's requirements.lock minus tomlkit (verified: nothing imports it; noctalia_theme uses stdlib tomllib). numpy stays optional (sampler fallback). requirements.txt = `PySide6==6.12.0` + `lupa==2.8`, same as Umbriel's shape.
- Layout in bundle: `$APPDIR/arena-7-lighting/{main.py,app_window.py,instance.py,host/,ambient.py,arena_rgb.py,sampler.py,arena-7-lighting.png}` + `ui_shared/{panel.luau,lib/,arena_helper.py}`. load_core: walk-up from ui_shared finds ambient.py when the app dir is named `arena-7-lighting`; entrypoint also exports ARENA_CORE_DIR (fallback, honored after walk-up).
- Pins/fetch unchanged (base image + appimagetool identical to Umbriel's; Arena's cache/ kept). Stale 6.12.1 cache wheels deleted (fetch rejects cached wheels outside the lock; cache is gitignored). Trap: `cp` of the plugin `lib/` dir needs `-R` (first build failed there).

## Step 9 result (test suite + docs)
- Check: `python3 tests/run.py` from repo root → passed 11, failed 0, skipped 0 (render 3, helper 2, theme 3, child 3). `timeout 12 env QT_QPA_PLATFORM=offscreen python3 arena-7-lighting/main.py` → rc 124 (window ran, empty log). Real config mtime unchanged by the suite; no leftover child processes.
- tests/ mirrors Umbriel style (unittest + host_support.py sandbox: XDG dirs + ARENA_CONFIG_PATH + fake ARENA_CHILD_CMD/systemctl stub; render test sandboxes like .probes/render_probe.py, imports app_window inside setUpClass). run.py prints passed/failed/skipped counts, exit 1 on failure.
- Docs: root README (a)/(c) rewritten for main.py webview + new (d) Tests + (e) Requirements; arena-7-lighting/README (c) rewritten + GUI wording; AGENTS.md += 3 lines (vendored host, ARENA_CORE_DIR bundle layout, offscreen WebEngine teardown recipe). gui.py/arena-gui mentions gone from both READMEs.

## Ideas
- After it works, consider an "Install Noctalia palette template" action (like Umbriel) for exact roles, instead of only the KDE fallback.

## Code map (reference: Umbriel-Settings)
- Host: `python/umbriel_settings/{app.py,app_window.py,__main__.py}`, `host/{runtime.py,bridge.py,api.py,theme.py,paths.py}`, `host/web/{index.html,renderer.js,style.css,dragdrop.js,fonts/}`.
- Theme: `python/umbriel_core/{noctalia_theme.py,kde.py,paths.py,backups.py}`.
- Helper run(): `noctalia-plugin/umbriel-settings/umbriel_settings.py` (`run(argv)`), `lib/helper.luau`.
- Build: `appimage/{build-appimage.sh,fetch-pinned.sh,pins.sh,requirements.lock,recipe/}`.
- Arena side: `arena-7-lighting/{gui.py(child logic to port),ambient.py(CONFIG_PATH,sanitize_v2,load_config,VALID_MODES,_clamp_*)}`, `noctalia-plugin/arena-7-lighting/{panel.luau,lib/helper.luau,arena_helper.py,plugin.toml}`, `appimage/build-appimage.sh`.