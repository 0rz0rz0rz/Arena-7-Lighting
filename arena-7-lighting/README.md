# Arena 7 Lighting

Control the lights of SteelSeries Arena 7 speakers from Noctalia. The speakers follow the colors of your screen, each
side its own half, or every zone runs its own style: a static color, a color cycle, breathing or off.

![The panel over a slowly changing picture: each speaker's lights take the color of their half of the screen](https://raw.githubusercontent.com/0rz0rz0rz/Arena-7-Lighting/main/docs/screenshots/panel.gif)

## Plugin

| Field | Value |
| --- | --- |
| ID | `0rz0rz0rz/arena-7-lighting` |
| Entries | Bar widget: `bar`; panel: `main`; service: `lights` |
| Version | `0.4.1` |
| Needs Noctalia | `5.4.0` or newer (plugin API 43) |

## Requirements

- **SteelSeries Arena 7** speakers, connected by USB. Other models do not work.
- `python3` 3.11 or newer. No Python packages are needed.
- Your admin password, once, to allow access to the speakers (step 3 below).
- For the **Ambient** style, a desktop that lets programs read the screen: a Wayland compositor that offers
  `ext-image-copy-capture-v1` or works with `grim`. With several monitors or a rotated one, `grim` must be installed.
  The other styles need neither.
- Optional: `systemctl`, only if you installed the login service of the
  [app from source](https://github.com/0rz0rz0rz/Arena-7-Lighting). The plugin then controls that service.

## Setup

1. Install the plugin: [how](https://github.com/0rz0rz0rz/Arena-7-Lighting#a-noctalia-plugin). If it is already in
   Noctalia's list, enable it in the settings under **Plugins**.
2. Open Noctalia's settings, click your bar (for example **Bar: default**) and add the **Arena 7 Lighting** widget
   (`bar`) in the tab **Widget List**. A light bulb appears in the bar.
3. Click the light bulb. If the panel says **No access to the speakers**, Linux still blocks them. You fix this once:
   1. Press **Copy command** in the panel.
   2. Paste it into a terminal and press Enter. Type your password when asked; nothing shows while you type.
   3. Unplug the speakers' USB cable and plug it back in.
4. Press **Start** in the panel. It now says **Lights running** and the speakers light up.
5. To have the lights come on every time, scroll down in the panel and switch on **Start with Noctalia**.

If you prefer to type the command from step 3 yourself:

```sh
echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1a00", GROUP="input", MODE="0660", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-arena-7-lighting.rules
sudo udevadm control --reload
```

## Usage

On the light bulb in the bar:

- **Click** opens or closes the panel.
- **Scroll** changes the brightness in steps of 10%.
- **Right click** fades the lights out and back in; every zone keeps its style. If the lights are not running, it starts
  them.

The gear in the panel opens the plugin's settings in Noctalia: where the panel appears.

The panel also opens from a terminal or a keybind:

```sh
noctalia msg panel-toggle 0rz0rz0rz/arena-7-lighting:main
```

In the panel:

- **All zones** sets every zone to Ambient, Cycle or Off.
- **The drawing** shows the colors on the speakers right now. Click a zone to edit it: the glow behind a speaker is its
  rear zone, the foot its base zone. **Identify** blinks it on the real speaker.
- **Style** of the picked zone: Ambient (follows the screen), Static color, Color cycle, Breathing or Off. **Keep** adds
  a color to your favorites.
- **Global** has the settings for all zones:
  - **Brightness**
  - **Update rate**: how often the screen is read. Lower uses less CPU.
  - **Color speed**: how fast Ambient follows the screen. Lower is calmer.
  - **Vividness**: makes Ambient more colorful. 0 shows the plain screen color.
  - **Fade out when locked or asleep** and **Start with Noctalia**
- **Presets** store the whole look under a name.

| One zone's color | Global settings |
| --- | --- |
| ![The editor of a zone with a static color, favorites and recent colors](screenshot-color.webp) | ![Sliders for brightness, update rate, color speed and vividness, and two switches](screenshot-global.webp) |

## Problems

| Problem | Solution |
| --- | --- |
| **No access to the speakers** | Do step 3 of the setup, and do not forget to unplug the USB cable and plug it back in. |
| **Speakers not connected** | Check the USB cable. `lsusb` must list `1038:1a00`; if it does not, try another USB port. |
| **Ambient** only glows dim grey, other styles work | Your desktop does not let programs read the screen. Install `grim` and run `grim test.png`: Ambient works if that makes a picture of your screen. |
| The speakers stay lit after **Stop** | They keep their last color. To make them dark, set **All zones** to **Off** instead of pressing **Stop**, or right click the light bulb while the lights are running. |
| The colors jump between two looks | Two lighting programs are running, for example the AppImage and the login service of the app from source. `pgrep -af ambient.py` lists them. Use only one. |
| Something else | Look into `~/.cache/noctalia/noctalia.log`; messages from the lights are marked `lights:`. |

## Notes

- **Your screen's content stays on your computer.** Ambient reduces each picture to two colors in memory; nothing is
  saved or sent. The plugin makes no network connections.
- **Processes**: `python3 arena_helper.py <command>` for each change; while the lights run, `python3 ambient.py`, a
  background process that ends when you press **Stop**, disable the plugin or quit Noctalia. It runs `grim` where direct
  capture is not possible. With the login service of the app from source installed, `systemctl --user` with `is-active`,
  `is-enabled`, `start`, `stop`, `enable` or `disable` for `arena-7-lighting.service` replaces the background process.
- **Files written**: `~/.config/arena-7-lighting/` holds `config.json`, `presets.json`, `colors.json`, `daemon.pid`, a
  lock file and, for old or damaged files, a copy with the ending `.v1.bak` or `.damaged`. Two small files in
  `$XDG_RUNTIME_DIR` carry the live colors and the Identify request. Requests to the helper and Python's cache are in
  the plugin's data directory.
- **Devices and system services**: it writes to the speakers' `/dev/hidraw*` device and nothing else in `/dev`. It
  listens to systemd-logind on the system bus for locking and sleep, and delays sleep until the lights have faded out,
  2 seconds at most.
- **After uninstalling**, `~/.config/arena-7-lighting/` and the udev rule stay. Remove them by hand if you like.
- `arena_core/` is the lighting program shared with the app, included so that the plugin works alone.
- The code is under the MIT License, see `LICENSE`.
