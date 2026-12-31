# Arena 7 Lighting

Lighting for SteelSeries Arena 7 speakers on Linux. The speakers follow the colors of your screen, each side its own
half, or every zone runs its own style.

It runs as a **Noctalia plugin**, as an **AppImage** on any Linux desktop or from **source**. All use the same interface.

<p align="center">
  <img src="docs/screenshots/panel.gif" alt="The Noctalia panel over a slowly changing picture: each speaker's lights take the color of their half of the screen" width="400">
</p>

<table>
  <tr>
    <td valign="top"><img src="docs/screenshots/app.webp" alt="App window with every zone on Ambient" width="210"></td>
    <td valign="top"><img src="docs/screenshots/app-color.webp" alt="App window editing a static color" width="210"></td>
    <td valign="top"><img src="docs/screenshots/app-settings.webp" alt="App window with the global settings and presets" width="210"></td>
    <td valign="top"><img src="arena-7-lighting/screenshot.webp" alt="Panel of the Noctalia plugin" width="210"></td>
  </tr>
  <tr>
    <td align="center">App window</td>
    <td align="center">One zone's color</td>
    <td align="center">Settings and presets</td>
    <td align="center">Noctalia plugin</td>
  </tr>
</table>

- **Four zones**: each speaker has a glow behind it (rear) and a light in its foot (base). Each zone has its own
  style: Ambient (follows the screen), Static color, Color cycle, Breathing or Off.
- **Live drawing** of the speakers in the colors they have right now. Click a zone to edit it, or let it blink on the
  real speaker with **Identify**.
- **Fades out** while the screen is locked or the computer sleeps. This can be switched off.
- **Vividness** makes Ambient more colorful on dark or grey desktops.
- **Presets**, and favorite and recent colors.
- **Private**: Ambient reduces each picture to two colors in memory. Nothing is saved or sent.

## Setup

You need SteelSeries **Arena 7** speakers connected by USB, a Linux desktop, and once your admin password.
[Allow access to the speakers](#first-allow-access-to-the-speakers) first, then choose how to run it:

| Choose | If you |
| --- | --- |
| [**A: Noctalia plugin**](#a-noctalia-plugin) | use the Noctalia shell. It can also switch the lights on by itself. |
| [**B: AppImage**](#b-appimage) | want one file to download and open, on any desktop. **Not sure? Take this one.** |
| [**C: Source code**](#c-source-code) | want to run or change the code |

### First: allow access to the speakers

Linux blocks programs from controlling the speakers until you allow it. You do this once, whichever way you choose.

1. Open a terminal, paste both lines and press Enter. Type your password when asked; nothing shows while you type.

   ```sh
   echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1a00", GROUP="input", MODE="0660", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-arena-7-lighting.rules
   sudo udevadm control --reload
   ```

   The terminal prints the long line once more. That is normal.
2. **Unplug the speakers' USB cable and plug it back in.** The permission only works after that.

### A: Noctalia plugin

You need Noctalia 5.4 or newer, `git`, and `python3` 3.11 or newer.

1. Paste these lines into a terminal:

   ```sh
   noctalia msg plugins source add arena-7-lighting git https://github.com/0rz0rz0rz/Arena-7-Lighting
   noctalia msg plugins enable 0rz0rz0rz/arena-7-lighting
   ```
2. Open Noctalia's settings, click your bar (for example **Bar: default**) and add the **Arena 7 Lighting** widget in
   the tab **Widget List**. A light bulb appears in the bar.
3. Click the light bulb and press **Start**. The panel now says **Lights running** and the speakers light up.
4. To have the lights come on every time, scroll down in the panel and switch on **Start with Noctalia**.

On the light bulb, scrolling changes the brightness and a right click switches the lights off and on.

To open it with a key instead, bind this command in your compositor:

```sh
noctalia msg panel-toggle 0rz0rz0rz/arena-7-lighting:main
```

**To update**, run `noctalia msg plugins update arena-7-lighting`, then press **Stop** and **Start** once in the panel: running
lights keep the old version until then. Noctalia also looks for new versions by itself, unless you switched that off.

**To remove it**, take the widget off your bar and run:

```sh
noctalia msg plugins disable 0rz0rz0rz/arena-7-lighting
noctalia msg plugins source remove arena-7-lighting
```

**Installed with `git clone` before?** That keeps working, and you update it as before. To change to the link, run
`noctalia msg plugins source remove arena-7-lighting` and then step 1. Your widget and your settings stay.

More about the plugin is in its [README](arena-7-lighting/README.md).

### B: AppImage

1. Open the [latest release](https://github.com/0rz0rz0rz/Arena-7-Lighting/releases/latest) and download the file that ends in
   `.AppImage`, under **Assets**.
2. Allow the file to run: right click it, open **Properties** and switch on **Executable** (some file managers call it
   "Allow running as a program").
3. Double click the file. A window opens.
4. Press **Start**. The window now says **Lights running** and the speakers light up.

Or in a terminal, in the folder with the download:

```sh
chmod +x Arena-7-Lighting-0.4.4-x86_64.AppImage
./Arena-7-Lighting-0.4.4-x86_64.AppImage
```

You can close the window; the lights stay on. Open it again to change something or to press **Stop**.

To add it to the menu, [install it](#install).

**To update**, download the new file and use it instead of the old one. Then open it, and press **Stop** and **Start**
once.

### C: Source code

1. Install what it needs. On Arch Linux and its relatives:

   ```sh
   sudo pacman -S --needed git python pyside6 qt6-webengine python-lupa
   ```

   Elsewhere, install `git`, Python 3.11 or newer, PySide6 with WebEngine, and `lupa`. Also install `grim` if you have
   several monitors or a rotated one.
2. Download the code and open the window:

   ```sh
   git clone https://github.com/0rz0rz0rz/Arena-7-Lighting.git ~/Arena-7-Lighting
   cd ~/Arena-7-Lighting
   python3 arena-7-lighting-app/main.py
   ```

3. Press **Start**. The window now says **Lights running** and the speakers light up.
4. Optional: to have the lights come on at every login, follow
   [step 4 in the app README](arena-7-lighting-app/README.md#step-4-optional-start-the-lights-at-login).

To add it to the menu, [install it](#install).

**To update**, run `git -C ~/Arena-7-Lighting pull`, open the window, and press **Stop** and then **Start** once.

### Install

`tools/install.sh` from the source code adds the app to the menu, for your user only. It needs `git`, but no admin
password. It works for both B and C.

Get the source code, unless you have it already:

```sh
git clone https://github.com/0rz0rz0rz/Arena-7-Lighting.git ~/Arena-7-Lighting
```

Then run this line for the source code:

```sh
~/Arena-7-Lighting/tools/install.sh
```

Or this one for the AppImage, with the place where you keep it:

```sh
~/Arena-7-Lighting/tools/install.sh ~/Downloads/Arena-7-Lighting-0.4.4-x86_64.AppImage
```

Keep the folder or the AppImage where it is: the app runs from there. **After an update**, run the same line again; an
AppImage has a new name each time. The script does not [allow access to the
speakers](#first-allow-access-to-the-speakers); it tells you if that is still missing.

### Uninstall

Press **Stop** in the window first, or the lights keep running. If you set up the login service, [remove
it](arena-7-lighting-app/README.md#step-4-optional-start-the-lights-at-login) too.

```sh
~/Arena-7-Lighting/tools/install.sh --remove
```

This takes the app out of the menu again. Then delete the folder `~/Arena-7-Lighting` and the AppImage. Your settings
and presets stay in `~/.config/arena-7-lighting/`; delete that folder too if you don't want to keep them and don't use
the plugin, which shares them.

To take back the access to the speakers, run `sudo rm /etc/udev/rules.d/70-arena-7-lighting.rules`. The plugin needs it
too.

The plugin is separate: [remove it in Noctalia](#a-noctalia-plugin).

### Good to know

- All three use the same settings, in `~/.config/arena-7-lighting/`. You can switch between them and keep your presets.
- The AppImage and the plugin control the same lights: **Stop** in one also stops the other's.

## How Ambient picks its colors

Each side gets the weighted median color of its half of the screen. The weight rises from the center of the screen to a
peak 10% in from the edge and falls again at the edge. Black bars are not recognized. Dim scenes are brightened so they
still light the room, and very dark ones fade evenly to a dim grey glow. Only zones set to Off go dark.

## Problems

| Problem | Solution |
| --- | --- |
| **No access to the speakers** | [Allow access](#first-allow-access-to-the-speakers) again, and do not forget to unplug the USB cable and plug it back in. |
| **Speakers not connected** | Check the USB cable. `lsusb` must list `1038:1a00`; if it does not, try another USB port. |
| **Ambient** only glows dim grey, other styles work | Your desktop does not let programs read the screen, see below. |
| The AppImage does not open | Start it in a terminal to see the reason. If it mentions `fuse`, install your distribution's `fuse3` package, or add `--appimage-extract-and-run` after the file name. |
| The speakers stay lit after **Stop** | They keep their last color. To make them dark, set **All zones** to **Off** instead of pressing **Stop**. |
| The colors jump between two looks | Two lighting programs are running, for example the AppImage and the login service of the app from source. `pgrep -af ambient.py` lists them. Use only one. |

**Which desktops can use Ambient?** It is tested on Umbriel. Other Wayland desktops work if they offer
`ext-image-copy-capture-v1` or work with the tool `grim`, as Sway, Hyprland and Niri should. To check yours, install
`grim` and run `grim test.png`: if that makes a picture of your screen, Ambient works. `grim` is also needed if you have
several monitors or a rotated one. The other styles do not need any of this.

## Development

| Path | Content |
| --- | --- |
| [`arena-7-lighting/`](arena-7-lighting/README.md) | The plugin: panel, bar widget, service entry and helper |
| [`arena-7-lighting-app/`](arena-7-lighting-app/README.md) | The daemon `ambient.py`, which captures the screen and writes to the speakers, and the app window, which runs the plugin's panel |
| `appimage/` | The AppImage build |
| `tests/` | Tests. They need PySide6 with WebEngine and `lupa`. |
| `catalog.toml` | What Noctalia reads to install the plugin by its link |
| `noctalia-plugin/` | A link to the plugin, for installs from before it moved |
| `tools/` | `install.sh`, `sync_plugin_core.py` (copies the daemon, the udev rule and the license into the plugin), `catalog.py` (writes `catalog.toml`) |

```sh
python3 tests/run.py                                        # all tests
python3 tools/sync_plugin_core.py                           # after changing the daemon
python3 tools/catalog.py                                    # after changing plugin.toml
noctalia plugins lint arena-7-lighting                      # after changing the plugin
bash appimage/build-appimage.sh                             # dist/Arena-7-Lighting-<version>-x86_64.AppImage
QT_QPA_PLATFORM=offscreen ./dist/Arena-7-Lighting-0.4.4-x86_64.AppImage --selftest
```

The tests use temporary folders and stand-ins for the speakers, the
compositor and the system bus, so your lights, settings and presets are never touched.

## License

The code is under the [MIT License](LICENSE). The app window is based on
[Umbriel-Settings](https://github.com/0rz0rz0rz/Umbriel-Settings) (MIT). The icons are
[Tabler Icons](https://tabler.io/icons) (MIT).

The AppImage also contains software by others under their own licenses, above all **Qt, Qt WebEngine and PySide6 under the LGPL 3**.
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) lists every part with its license and source code.
