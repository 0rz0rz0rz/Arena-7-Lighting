# Arena 7 Lighting — app and daemon

<img src="../docs/screenshots/app.webp" alt="Control window with every zone on Ambient" width="260"> <img src="../docs/screenshots/app-color.webp" alt="Control window editing a static color" width="260"> <img src="../docs/screenshots/app-settings.webp" alt="Control window with the global settings and presets" width="260">

## What this is

This makes your SteelSeries Arena 7 speakers mirror your screen: the
weighted median color of the left half of your display lights the two left
zones (weight peaks 10% in from the edge and falls again at the edge), and
the right half lights the two right zones. Dim scenes are brightened so they
still light the room, very dark ones fade evenly down to a dim neutral grey
glow, and only zones set to Off go dark.

Each of the four zones (left base, left rear, right base, right rear) gets
its own style and color: **Ambient** (screen mirror), **Static color**,
**Color cycle**, **Breathing**, or **Off**. The control window (GUI) also
holds the brightness, update-rate, color-speed and vividness sliders, saved
presets, and the start/stop button. After the
one-time setup below, everything runs as your normal user; no sudo needed
day to day.

Two other ways to run the same lighting: a Noctalia panel + bar widget
([plugin README](../noctalia-plugin/arena-7-lighting/README.md)) and a
standalone AppImage ([root README](../README.md#appimage)).

## One-time setup

Run these from the project folder. Your path may contain spaces, so keep the
quotes exactly as shown.

### (a) Let your user talk to the speakers (needs sudo)

Copy-paste this whole line, then unplug the speakers' USB cable and plug it
back in:

```
sudo cp arena-7-lighting/70-arena-7-lighting.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=usb
```

### (b) Optional: start the lights at login

This installs a systemd user service. Skip it if the AppImage or the Noctalia
plugin should run the lights, or if you want to start them yourself.

```
mkdir -p ~/.config/systemd/user && sed "s|__ARENA_DIR__|$PWD/arena-7-lighting|" arena-7-lighting/arena-7-lighting.service > ~/.config/systemd/user/arena-7-lighting.service && systemctl --user daemon-reload && systemctl --user enable arena-7-lighting.service
```

After this, the lights start automatically at every login. To start them
right now, press **Start** in the control window (step c).

Without the service, **Start** runs the daemon directly. It keeps running after
you close the window, until you press **Stop**.

To remove the service again:

```
systemctl --user disable --now arena-7-lighting.service; rm ~/.config/systemd/user/arena-7-lighting.service; systemctl --user daemon-reload
```

### (c) Open the control window

Run:

```
python3 arena-7-lighting/main.py
```

The window is a PySide6 WebEngine view of the same shared Luau UI the Noctalia
plugin uses (speaker drawing, zone editor, global sliders, presets, Start/Stop), in
the Umbriel-Settings look, themed by Noctalia when available (user palette →
KDE color scheme → Qt palette fallback). It reads and writes the same config
file as the plugin. Start and Stop control the systemd service if it is
installed, otherwise the daemon directly.
Tests for the window, the helper and the daemon: `python3 tests/run.py` from the repo root
([root README](../README.md)).

## Daily use

Open the control window from step (c). What it does:

- **Status line** — whether the lights are running and the speakers are
  connected, with one **Start** / **Stop** button for the background daemon.
  After **Stop** the speakers keep the last color they got; to darken them,
  set all zones to **Off** instead. If Linux does not allow access to the
  speakers yet, the window says so here.
- **All zones** — Ambient, Cycle or Off for every zone at once.
- **Speakers** — a drawing that glows in the colors the speakers show right
  now. Click the glow behind a speaker (rear zone) or its foot (base zone) to
  edit that light below; **Identify** blinks it on the real speaker. Pick its
  style: Ambient (mirror the screen), Static color or Breathing (with a color
  picker), Color cycle (with a hue-offset slider), or Off. Only the controls that style uses are shown. The dots under
  the color picker are your favorites (**Keep** adds the current color, up to
  8) followed by the last colors you used.
- **Brightness** — one slider for all zones.
- **Update rate** — how often the screen is captured; lower = less
  CPU. The lights themselves refresh at 60 Hz with colors interpolated
  between captures, so they stay smooth even at a low update rate. With one
  unrotated monitor the compositor hands over changed frames directly;
  otherwise `grim` takes each picture, which needs about three times the CPU.
- **Color speed** — low = slow, gentle color changes, high = fast (saved as
  `smoothness` in the config file).
- **Vividness** — makes Ambient more colorful and gives small colorful areas
  more say, useful on a dark or grey desktop. 0 shows the plain screen color.
- **Fade out when locked or asleep** — the lights fade out when the screen
  locks or the computer goes to sleep, and come back afterwards. Works with
  lock screens that report to systemd-logind, as Noctalia's does.
- **Start on login** — turns the systemd service on/off for every login. Only
  shown when the service is installed.
- **Presets** — type a name and press **Save** to store the whole setup;
  pick a name and press **Load** to restore it; the trash button removes it.
  Loading a preset never changes **Start on login**, the fade setting or
  whether the lights are switched off. Deleting a preset, or
  saving under a name that exists, asks for a second click.

Every change reaches the lights within about a second — no restart needed.

## Where your settings live

- Settings: `~/.config/arena-7-lighting/config.json` (version 2). An old-format
  file migrates automatically the next time the lights run or the GUI saves a
  change; your old setup is kept as `config.json.v1.bak`.
- If the settings file is damaged (say, a typo from editing it by hand), the
  window says so, shows the defaults and keeps your file as
  `config.json.damaged`.
- Presets: `~/.config/arena-7-lighting/presets.json`, favorite and recent
  colors: `colors.json` beside it — only the GUI reads and writes them; the
  daemon ignores them.
- `daemon.pid` in the same folder tells the next window which daemon runs when
  there is no systemd service; `.lock` keeps two changes apart.

## Troubleshooting

- **"No access to the speakers"** or **"permission denied on /dev/hidraw..."** — the rule from setup step (a) is
  missing. Run the step (a) command again, then unplug and replug the USB.
- **"Speakers not connected"** — run `lsusb` and look for a line containing
  `1038:1a00`. If it is not there, unplug and replug the speakers' USB cable.
- **The service won't start** — check its state with
  `systemctl --user status arena-7-lighting.service` and the last log lines with
  `journalctl --user -u arena-7-lighting.service -n 20`.
- **The settings look different after the update** — they migrated
  automatically; `config.json.v1.bak` is your old setup.
- **The colors flicker between two looks** — two daemons may be running, for
  example the systemd service and one started by the AppImage. Check with
  `pgrep -af ambient.py` and use only one of them.
