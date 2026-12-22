# Arena 7 Lighting

SteelSeries Arena 7 speaker lighting for Linux. The speakers mirror your
screen — each side samples the matching third of the display — or run
per-zone styles (Static color, Color cycle, Breathing, Off) on the four
zones: left base, left rear, right base, right rear. Everything is driven
by one config file (`~/.config/arena-7-lighting/config.json`); the daemon
hot-reloads it, so changes from any control surface below reach the lights
within about a second.

Four ways to use it:

## (a) Core daemon + GUI

The daemon (`arena-7-lighting/ambient.py`) renders the lights; the PySide6
GUI (`arena-7-lighting/gui.py`) edits the config and controls the daemon
through a systemd user service. Full details:
[arena-7-lighting/README.md](arena-7-lighting/README.md).

One-time setup — run these from a checkout of this repo:

Let your user talk to the speakers (**needs sudo**), then unplug and replug
the USB cable:

```
sudo cp arena-7-lighting/99-arena-rgb.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=usb
```

Install the autostart service (the unit's `__ARENA_DIR__` placeholder is
substituted with this checkout's path):

```
mkdir -p ~/.config/systemd/user && sed "s|__ARENA_DIR__|$PWD/arena-7-lighting|" arena-7-lighting/arena-7-lighting.service > ~/.config/systemd/user/arena-7-lighting.service && systemctl --user daemon-reload && systemctl --user enable arena-7-lighting.service
```

Open the control window:

```
python3 arena-7-lighting/gui.py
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
bundles the GUI and the daemon. Rebuild it with:

```
bash appimage/build-appimage.sh
```

It needs the same one-time udev rule from (a) for hidraw access. Inside the
AppImage there is no systemd unit: with `$APPIMAGE` set, the GUI runs
`ambient.py` as a child process — Start/Stop manage that child, and the
autostart toggle only saves the config flag (no `systemctl enable`).

## (d) Requirements

- `python3` — daemon, GUI and plugin helper.
- PySide6 — GUI only (bundled inside the AppImage).
- `grim` — screen capture for Ambient mode.
- numpy — optional; the sampler falls back to the standard library.
- Noctalia 5.4 or newer (plugin API 43) — only for the plugin.
- The one-time udev rule above (**sudo**) — every run mode needs it.

## License

MIT — see [LICENSE](LICENSE).
