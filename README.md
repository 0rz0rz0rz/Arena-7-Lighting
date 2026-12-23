# Arena 7 Lighting

SteelSeries Arena 7 speaker lighting for Linux. The speakers mirror your
screen — each side samples the matching 20% strip of the display, weighted
toward its screen edge — or run per-zone styles (Static color, Color cycle,
Breathing, Off) on the four zones: left base, left rear, right base, right
rear. Black video borders do not switch the light off: when the columns at
the screen edge are dark and the rest of the strip is clearly brighter,
sampling starts at the first run of consecutive bright columns wide enough to
be content instead — a thin bright line at the edge (a window accent) does not
count — so letterboxed videos still light up (a genuinely dark room still stays dark). Everything is driven by one config file
(`~/.config/arena-7-lighting/config.json`); the daemon hot-reloads it, so
changes from any control surface below reach the lights within about a second.

## Screenshots

<table>
  <tr>
    <td><img src="docs/screenshots/standalone-webview.png" alt="Standalone AppImage" width="320"></td>
    <td><img src="docs/screenshots/plugin-panel.png" alt="Noctalia plugin panel" width="320"></td>
  </tr>
  <tr>
    <td align="center">Standalone AppImage (webview, Noctalia-themed)</td>
    <td align="center">Noctalia plugin panel</td>
  </tr>
</table>

Three ways to run it, plus tests and requirements below.

## (a) Core daemon + control window

The daemon (`arena-7-lighting/ambient.py`) renders the lights; the control
window (`arena-7-lighting/main.py`) is a PySide6 WebEngine view of the shared
Luau UI the Noctalia plugin uses, themed by Noctalia. Details:
[arena-7-lighting/README.md](arena-7-lighting/README.md).

One-time setup, from a checkout of this repo:

- **Grant hidraw access** (**sudo**), then unplug and replug the USB cable:

  ```
  sudo cp arena-7-lighting/99-arena-rgb.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=usb
  ```

- **Install the daemon autostart** (systemd user service; `__ARENA_DIR__` is
  replaced with this checkout's path):

  ```
  mkdir -p ~/.config/systemd/user && sed "s|__ARENA_DIR__|$PWD/arena-7-lighting|" arena-7-lighting/arena-7-lighting.service > ~/.config/systemd/user/arena-7-lighting.service && systemctl --user daemon-reload && systemctl --user enable arena-7-lighting.service
  ```

- **Open the control window**:

  ```
  python3 arena-7-lighting/main.py
  ```

## (b) Noctalia plugin

A Noctalia panel + bar widget (`noctalia-plugin/arena-7-lighting/`, id
`0rz0rz0rz/arena-7-lighting`) with the same controls: quick row, four zone
cards, global sliders, presets, service start/stop. Needs Noctalia 5.4 or
newer (plugin API 43), `python3` and `systemctl` on PATH, and this repo
checked out — the helper finds the core modules by walking up from the
plugin directory (override with `ARENA_CORE_DIR`). The same one-time udev
rule from (a) is required, because the daemon needs hidraw access. Details
and the helper contract:
[noctalia-plugin/arena-7-lighting/README.md](noctalia-plugin/arena-7-lighting/README.md).

```
noctalia plugins lint noctalia-plugin/arena-7-lighting
noctalia msg plugins source add arena-7-lighting path /path/to/this/repo/noctalia-plugin
noctalia msg plugins enable 0rz0rz0rz/arena-7-lighting
```

Then add the **Arena 7 Lighting** widget to a bar (Noctalia Settings → Bar)
and click it, or toggle the panel from a terminal:

```
noctalia msg panel-toggle 0rz0rz0rz/arena-7-lighting:main
```

## (c) Standalone AppImage

For people without Noctalia: `dist/Arena-7-Lighting-0.1.0-x86_64.AppImage`
bundles the control window (WebEngine + shared UI) and the daemon. Rebuild it with:

```
bash appimage/build-appimage.sh
```

It needs the same one-time udev rule from (a) for hidraw access. Inside the
AppImage there is no systemd unit: with `$APPIMAGE` set, the app runs
`ambient.py` as a child process — Start/Stop manage that child, and the
autostart toggle only saves the config flag (no `systemctl enable`). Check a
build offscreen with `QT_QPA_PLATFORM=offscreen ./dist/*.AppImage --selftest`
(renders the window, saves a PNG, prints the theme source).

## (d) Tests

From a checkout:

```
python3 tests/run.py
```

Covers the control window render (offscreen WebEngine: labels, zero Lua/console
errors), the helper `run()` file contract, theme resolution from a fixture
color scheme, and child-mode start/stop/status. Everything is sandboxed: the
real daemon, config and presets are never touched. Needs `python3`, PySide6
(with WebEngine) and `lupa`.

## (e) Requirements

- `python3` — daemon, control window and plugin helper.
- PySide6 (with WebEngine) + `lupa` — control window and tests (bundled inside the AppImage).
- `grim` — screen capture for Ambient mode.
- numpy — optional; the sampler falls back to the standard library.
- Noctalia 5.4 or newer (plugin API 43) — only for the plugin.
- The one-time udev rule above (**sudo**) — every run mode needs it.

## License

MIT — see [LICENSE](LICENSE).
