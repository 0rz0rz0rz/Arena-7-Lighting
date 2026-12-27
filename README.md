# Arena 7 Lighting

SteelSeries Arena 7 speaker lighting for Linux. The speakers mirror your
screen — each side samples the matching half of the display, weighted from
the screen center toward a peak 10% in from the edge — or run per-zone styles
(Static color, Color cycle, Breathing, Off) on the four zones: left base,
left rear, right base, right rear. There is no black-bar or border recognition.
A vividness setting makes grey desktops more colorful.
Dim scenes are brightened so they still light the room, very dark ones fade
evenly down to a dim neutral grey glow, and only zones set to Off go dark.
Everything is driven by one config file
(`~/.config/arena-7-lighting/config.json`); the daemon hot-reloads it, so
changes from any control surface below reach the lights within about a second.
The lights fade out while the screen is locked or the computer sleeps (can be
switched off).

## Screenshots

<table>
  <tr>
    <td valign="top"><img src="docs/screenshots/standalone-webview.png" alt="Control window with every zone on Ambient" width="270"></td>
    <td valign="top"><img src="docs/screenshots/standalone-color.png" alt="Control window editing a static color" width="270"></td>
    <td valign="top"><img src="docs/screenshots/plugin-panel.png" alt="Noctalia plugin panel" width="270"></td>
  </tr>
  <tr>
    <td align="center">Control window / AppImage</td>
    <td align="center">Editing one zone's color</td>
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
  sudo cp arena-7-lighting/70-arena-7-lighting.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=usb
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
`0rz0rz0rz/arena-7-lighting`) with the same controls: all-zones row, a live
drawing of the speakers with a zone editor, global sliders, presets, start/stop. Needs Noctalia 5.4 or
newer (plugin API 43), `python3` and the one-time udev rule from (a); without
the rule the panel offers the command for it. What it runs, reads and writes:
[noctalia-plugin/arena-7-lighting/README.md](noctalia-plugin/arena-7-lighting/README.md).

The plugin folder is complete on its own: `arena_core/`, the udev rule and the
license are copies made by `tools/sync_plugin_core.py` (run it after changing
the daemon; a test checks them). If the systemd service from (a) is installed,
the plugin controls that. Otherwise it runs its own copy of the daemon, which
ends with Noctalia, and "Start on login" becomes "Start with Noctalia".

```
noctalia plugins lint noctalia-plugin/arena-7-lighting
noctalia msg plugins source add arena-7-lighting path /path/to/this/repo/noctalia-plugin
noctalia msg plugins enable 0rz0rz0rz/arena-7-lighting
```

Then add the **Arena 7 Lighting** widget to a bar (Noctalia Settings → Bar)
and click it (scroll for brightness, right click for lights off and on), or toggle the panel from a terminal:

```
noctalia msg panel-toggle 0rz0rz0rz/arena-7-lighting:main
```

## (c) Standalone AppImage

For people without Noctalia: `Arena-7-Lighting-0.4.0-x86_64.AppImage` from the
[releases page](https://github.com/0rz0rz0rz/Arena-7-Lighting/releases) bundles
the control window (WebEngine + shared UI) and the daemon. Make it executable
and run it. To build it yourself into `dist/`:

```
bash appimage/build-appimage.sh
```

It needs the same one-time udev rule from (a) for hidraw access. Inside the
AppImage there is no systemd unit: with `$APPIMAGE` set, the app runs
`ambient.py` as a child process that Start/Stop manage. The lights stay on
after you close the window, and the next window finds that daemon again (its
pid is in `daemon.pid` beside the config). Nothing starts at login in this
mode, so the "Start on login" switch is hidden. Check a
build offscreen with `QT_QPA_PLATFORM=offscreen ./dist/*.AppImage --selftest`
(renders the window, saves a PNG, prints the theme source).

## (d) Tests

From a checkout:

```
python3 tests/run.py
```

Covers the control window render (offscreen WebEngine: labels, zone editor,
load errors, zero Lua/console errors), the daemon's write-only-on-change,
reconnect and capture-timing behaviour, screen capture against a fake
compositor, vividness, the bar widget, the plugin folder installed on its own, the fade on lock and sleep against a fake system bus, the 5%
brightness floor, the plugin
helper (including parallel saves and damaged files), theme resolution from a
fixture color scheme, and child-mode start/stop/status. Everything is sandboxed: the
real daemon, config and presets are never touched. Needs `python3`, PySide6
(with WebEngine) and `lupa`.

## (e) Requirements

- `python3` — daemon, control window and plugin helper.
- PySide6 (with WebEngine) + `lupa` — control window and tests (bundled inside the AppImage).
- For Ambient mode: a Wayland compositor with `ext-image-copy-capture-v1`, which
  is captured directly with little CPU, or `grim`, used for several monitors,
  rotated screens and other compositors.
- numpy — optional; the sampler falls back to the standard library.
- Noctalia 5.4 or newer (plugin API 43) — only for the plugin.
- The one-time udev rule above (**sudo**) — every run mode needs it.

## License

MIT — see [LICENSE](LICENSE).
