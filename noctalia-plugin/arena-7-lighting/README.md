# Arena 7 Lighting

Control the lights of SteelSeries Arena 7 speakers from Noctalia. The speakers follow the colors of your screen, each
side its own half, or run a style per zone: a static color, a color cycle, breathing or off.

![The panel: a drawing of the speakers in their live colors, with an editor for the picked zone](screenshot.webp)

## Plugin

| Field | Value |
| --- | --- |
| ID | `0rz0rz0rz/arena-7-lighting` |
| Entries | Bar widget: `bar`; panel: `main`; service: `lights` |
| Version | `0.4.1` |
| Needs Noctalia | `5.4.0` or newer (plugin API 43) |

## Requirements

- **SteelSeries Arena 7** speakers, connected by USB (`1038:1a00` in `lsusb`). Other models do not work.
- `python3` 3.11 or newer. No packages are needed; numpy is used when it is installed.
- **Permission to use the speakers**, once, with sudo. Without it the panel offers this command for the installed copy
  of the rule (**Copy command**). Or create the same rule by hand, then reconnect the USB cable:

  ```sh
  echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1a00", GROUP="input", MODE="0660", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-arena-7-lighting.rules
  sudo udevadm control --reload
  ```

- For the **Ambient** style, a Wayland compositor that offers `ext-image-copy-capture-v1`, or `grim`. With several
  monitors or a rotated one the plugin always uses `grim`. The other styles need neither.
- Optional: `systemctl`, only if you installed the systemd service of the
  [standalone app](https://github.com/0rz0rz0rz/Arena-7-Lighting). The plugin then controls that service.

## Usage

Add the **Arena 7 Lighting** widget (`bar`) to a bar in Noctalia's Settings → Bar:

- **Click** opens or closes the panel.
- **Scroll** changes the brightness in steps of 10%.
- **Right click** fades the lights out and back in; every zone keeps its style. If the lights are not running, it starts
  them.

The panel also opens from a terminal or a keybind:

```sh
noctalia msg panel-toggle 0rz0rz0rz/arena-7-lighting:main
```

Press **Start** in the panel, then:

- **All zones** sets every zone to Ambient, Cycle or Off.
- **The drawing** shows the colors on the speakers right now. Click a light to edit it: the glow behind a speaker is its
  rear zone, the foot its base zone. **Identify** blinks it on the real speaker.
- **Style**: Ambient, Static color, Color cycle (with a hue offset), Breathing or Off. **Keep** adds a color to your
  favorites.
- **Global**: brightness, update rate (screen captures per second; lower uses less CPU), color speed, vividness, **Fade
  out when locked or asleep** and **Start with Noctalia**, which is off until you switch it on.
- **Presets** store the whole look under a name.

| One zone's color | Global settings |
| --- | --- |
| ![The editor of a zone with a static color, favorites and recent colors](screenshot-color.webp) | ![Sliders for brightness, update rate, color speed and vividness, and two switches](screenshot-global.webp) |

## Notes

- **Your screen's content stays on your computer.** Ambient reduces each picture to two colors in memory; nothing is
  saved or sent. The plugin makes no network connections.
- **Processes**: `python3 arena_helper.py <command>` for each change; while the lights run, `python3 ambient.py`, a
  background process that ends when you press **Stop**, disable the plugin or quit Noctalia. It runs `grim` where direct
  capture is not possible. With the standalone app's systemd service installed, `systemctl --user` with `is-active`,
  `is-enabled`, `start`, `stop`, `enable` or `disable` for `arena-7-lighting.service` replaces the background process.
- **Files written**: `~/.config/arena-7-lighting/` holds `config.json`, `presets.json`, `colors.json`, `daemon.pid`, a
  lock file and, for old or damaged files, a copy with the ending `.v1.bak` or `.damaged`. Two small files in
  `$XDG_RUNTIME_DIR` carry the live colors and the Identify request. Requests to the helper and Python's cache are in
  the plugin's data directory.
- **Devices and system services**: it writes to the speakers' `/dev/hidraw*` device and nothing else in `/dev`. It
  listens to systemd-logind on the system bus for locking and sleep, and delays sleep until the lights have faded out,
  2 seconds at most.
- **After Stop** the speakers keep their last color. To darken them, right click the widget or choose **Off** first.
- **After uninstalling**, `~/.config/arena-7-lighting/` and the udev rule stay. Remove them by hand if you like.
- **Something does not work?** Messages from the lights are in `~/.cache/noctalia/noctalia.log`, marked `lights:`.

`arena_core/` is the lighting program shared with the standalone app, included so that the plugin works alone. MIT
License, see `LICENSE`.
