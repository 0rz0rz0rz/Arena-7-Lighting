# Arena 7 Lighting

Lighting for SteelSeries Arena 7 speakers on Linux. The speakers follow the colors of your screen, each side its own
half, or run a style per zone.

<table>
  <tr>
    <td valign="top"><img src="docs/screenshots/app.webp" alt="App window with every zone on Ambient" width="210"></td>
    <td valign="top"><img src="docs/screenshots/app-color.webp" alt="App window editing a static color" width="210"></td>
    <td valign="top"><img src="docs/screenshots/app-settings.webp" alt="App window with the global settings and presets" width="210"></td>
    <td valign="top"><img src="noctalia-plugin/arena-7-lighting/screenshot.webp" alt="Panel of the Noctalia plugin" width="210"></td>
  </tr>
  <tr>
    <td align="center">App window</td>
    <td align="center">One zone's color</td>
    <td align="center">Settings and presets</td>
    <td align="center">Noctalia plugin</td>
  </tr>
</table>

- **Four zones**, left and right, base and rear, each with its own style: Ambient (follows the screen), Static color,
  Color cycle, Breathing or Off.
- **Live drawing** of the speakers in the colors they have right now. Click a light to edit it, or let it blink on the
  real speaker with **Identify**.
- **Fades out** while the screen is locked or the computer sleeps. This can be switched off.
- **Vividness** makes Ambient more colorful on dark or grey desktops.
- **Presets**, and favorite and recent colors.
- **Private**: Ambient reduces each picture to two colors in memory. Nothing is saved or sent.

## Setup

**1. Allow access to the speakers.** Every way to run this needs this udev rule once, with **sudo**. Afterwards unplug
the speakers' USB cable and plug it back in.

```sh
echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1a00", GROUP="input", MODE="0660", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-arena-7-lighting.rules
sudo udevadm control --reload
```

If you installed the older `99-arena-rgb.rules` and it works for you, you can keep it.

**2. Pick one way to run it:**

| | For | Lights start by themselves |
| --- | --- | --- |
| [AppImage](#appimage) | Any desktop, nothing to install | No, press **Start** |
| [Noctalia plugin](#noctalia-plugin) | Noctalia users: panel and bar icon | With Noctalia, if you switch it on |
| [From a checkout](#from-a-checkout) | Running from source, with an optional systemd service | At login, with the service |

All of them use the same settings in `~/.config/arena-7-lighting/`, and a change reaches the lights within about a
second.

### AppImage

Download the newest `Arena-7-Lighting-…-x86_64.AppImage` from the
[releases page](https://github.com/0rz0rz0rz/Arena-7-Lighting/releases), make it executable and run it.

- The lights stay on after you close the window; the next window finds them again.
- After an update, press **Stop** and then **Start** once, so that the new version takes over.
- It controls the same lights as the Noctalia plugin: **Stop** in one also stops the other's.
- Do not use it together with the systemd service below. Both would write to the speakers at the same time.

### Noctalia plugin

Needs Noctalia 5.4 or newer (plugin API 43) and `python3` 3.11 or newer. The path to your checkout must not contain
spaces here, because `noctalia msg` splits it there:

```sh
git clone https://github.com/0rz0rz0rz/Arena-7-Lighting.git ~/Arena-7-Lighting
noctalia msg plugins source add arena-7-lighting path ~/Arena-7-Lighting/noctalia-plugin
noctalia msg plugins enable 0rz0rz0rz/arena-7-lighting
```

Then add the **Arena 7 Lighting** widget to a bar (Noctalia Settings → Bar). Click it for the panel, scroll for the
brightness, right click to switch the lights off and on.

The plugin runs the lights itself, and they end with Noctalia. If the systemd service below is installed, it controls
that instead. Usage, and everything it runs, reads and writes:
[plugin README](noctalia-plugin/arena-7-lighting/README.md).

### From a checkout

Needs `python3`, PySide6 with WebEngine, and `lupa`:

```sh
python3 arena-7-lighting/main.py
```

The [app README](arena-7-lighting/README.md) explains the controls, the optional systemd service that starts the lights
at login, the settings files and what to do when something does not work.

## Requirements

- SteelSeries Arena 7 speakers, connected by USB (`1038:1a00` in `lsusb`).
- For Ambient: a Wayland compositor with `ext-image-copy-capture-v1`, which needs little CPU, or `grim`. With several
  monitors or a rotated one, `grim` is always used.
- Optional: numpy. Without it the standard library does the same work.

## How Ambient picks its colors

Each side gets the weighted median color of its half of the screen. The weight rises from the center of the screen to a
peak 10% in from the edge and falls again at the edge. Black bars are not recognized. Dim scenes are brightened so they
still light the room, and very dark ones fade evenly to a dim grey glow. Only zones set to Off go dark.

## Development

| Path | What it is |
| --- | --- |
| `arena-7-lighting/ambient.py` | The daemon: reads the config, captures the screen, writes to the speakers |
| `arena-7-lighting/main.py`, `host/` | The app window, which runs the plugin's Luau panel |
| `noctalia-plugin/arena-7-lighting/` | The plugin: panel, bar widget, service entry and helper |
| `tools/sync_plugin_core.py` | Copies the daemon, the udev rule and the license into the plugin |
| `appimage/` | Builds the AppImage into `dist/` |

```sh
python3 tests/run.py                                        # all tests
python3 tools/sync_plugin_core.py                           # after changing the daemon
noctalia plugins lint noctalia-plugin/arena-7-lighting      # after changing the plugin
bash appimage/build-appimage.sh                             # needs network access
QT_QPA_PLATFORM=offscreen ./dist/Arena-7-Lighting-0.4.1-x86_64.AppImage --selftest
```

The tests need PySide6 with WebEngine and `lupa`. They use temporary folders and stand-ins for the speakers, the
compositor and the system bus, so your lights, settings and presets are never touched.

## License

MIT, see [LICENSE](LICENSE).
