# Arena 7 Lighting

## What this is

This makes your SteelSeries Arena 7 speakers mirror your screen: the
weighted median color of the left half of your display lights the two left
zones (weight peaks 10% in from the edge and falls again at the edge), and
the right half lights the two right zones. A dim non-black scene is lifted
to a minimum glow; even pure black keeps lit zones glowing dim neutral grey
(only zones set to Off stay dark).

Each of the four zones (left base, left rear, right base, right rear) gets
its own style and color: **Ambient** (screen mirror), **Static color**,
**Color cycle**, **Breathing**, or **Off**. The control window (GUI) also
holds the global brightness, the capture-rate and smoothness sliders, saved
presets, the autostart switch, and the start/stop buttons. After the
one-time setup below, everything runs as your normal user; no sudo needed
day to day.

Two other ways to run the same lighting: a Noctalia panel + bar widget
([plugin README](../noctalia-plugin/arena-7-lighting/README.md)) and a
standalone AppImage ([root README](../README.md)).

## One-time setup

Run these once, in order. The paths contain spaces, so keep the quotes exactly
as shown.

### (a) Let your user talk to the speakers (needs sudo)

Copy-paste this whole line **from the project folder**, then unplug the speakers' USB cable and plug it
back in:

```
sudo cp arena-7-lighting/99-arena-rgb.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=usb
```

### (b) Install the autostart service

```
mkdir -p ~/.config/systemd/user && sed "s|__ARENA_DIR__|$PWD/arena-7-lighting|" arena-7-lighting/arena-7-lighting.service > ~/.config/systemd/user/arena-7-lighting.service && systemctl --user daemon-reload && systemctl --user enable arena-7-lighting.service
```

After this, the lights start automatically at every login. To start them
right now, press **Start** in the GUI (step c).

### (c) Open the control window

Run:

```
python3 arena-7-lighting/main.py
```

The window is a PySide6 WebEngine view of the same shared Luau UI the Noctalia
plugin uses (quick row, zone cards, global sliders, presets, Start/Stop), in
the Umbriel-Settings look, themed by Noctalia when available (user palette →
KDE color scheme → Qt palette fallback). It reads and writes the same config
file as the plugin and controls the daemon through the systemd user service.
Tests for the window, the helper and the daemon: `python3 tests/run.py` from the repo root
([root README](../README.md)).

## Daily use

Open the control window from step (c). What it does:

- **Quick buttons** — All Ambient, All Cycle, All Off set every zone at once.
- **Zone cards** (left base, left rear, right base, right rear) — pick the
  style for each zone: Ambient (mirror the screen), Static color (the color
  you choose with the color button), Color cycle (a hue that rotates, with a
  hue-offset slider), Breathing, or Off.
- **Brightness** — one slider for all zones.
- **Update rate (CPU)** — how often the screen is captured; lower = less
  CPU. The lights themselves refresh at 60 Hz with colors interpolated
  between captures, so they stay smooth even at a low update rate.
- **Smoothness** — low = slow, gentle color changes, high = fast.
- **Start on login (autostart)** — checkbox; turns the service on/off for
  every login.
- **Start** / **Stop** — start or stop the background daemon right now.
- The bottom line shows whether the daemon is running.
- **Presets** — type a name and press **Save** to store the whole setup;
  pick a name and press **Load** to restore it; **Delete** removes it.

Every change reaches the lights within about a second — no restart needed.

## Where your settings live

- Settings: `~/.config/arena-7-lighting/config.json` (version 2). An old-format
  file migrates automatically the next time the lights run or the GUI saves a
  change; your old setup is kept as `config.json.v1.bak`.
- Presets: `~/.config/arena-7-lighting/presets.json` — only the GUI reads and
  writes it; the daemon ignores it.

## Troubleshooting

- **"permission denied on /dev/hidraw..."** — the rule from setup step (a) is
  missing. Run the step (a) command again, then unplug and replug the USB.
- **"device not found"** — run `lsusb` and look for a line containing
  `1038:1a00`. If it is not there, unplug and replug the speakers' USB cable.
- **The service won't start** — check its state with
  `systemctl --user status arena-7-lighting.service` and the last log lines with
  `journalctl --user -u arena-7-lighting.service -n 20`.
- **The settings look different after the update** — they migrated
  automatically; `config.json.v1.bak` is your old setup.
- **The control window says the daemon is stopped** — press **Start**, or run
  `systemctl --user start arena-7-lighting.service`.
