# Arena 7 Lighting

Lighting for SteelSeries Arena 7 speakers on Linux. The speakers follow the colors of your screen, each side its own
half, or every zone runs its own style.

<p align="center">
  <img src="docs/screenshots/panel.gif" alt="The Noctalia panel over a slowly changing picture: each speaker's lights take the color of their half of the screen" width="400">
</p>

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

- **Four zones**: each speaker has a glow behind it (rear) and a light in its foot (base). Each zone has its own
  style: Ambient (follows the screen), Static color,
  Color cycle, Breathing or Off.
- **Live drawing** of the speakers in the colors they have right now. Click a zone to edit it, or let it blink on the
  real speaker with **Identify**.
- **Fades out** while the screen is locked or the computer sleeps. This can be switched off.
- **Vividness** makes Ambient more colorful on dark or grey desktops.
- **Presets**, and favorite and recent colors.
- **Private**: Ambient reduces each picture to two colors in memory. Nothing is saved or sent.

## Setup

You need SteelSeries **Arena 7** speakers connected by USB, a Linux desktop, and your admin password for step 1.

### Step 1: Allow access to the speakers

Linux blocks programs from controlling the speakers until you allow it. You do this once, whichever way you choose in
step 2.

1. Open a terminal, paste both lines and press Enter. Type your password when asked; nothing shows while you type.

   ```sh
   echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1a00", GROUP="input", MODE="0660", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-arena-7-lighting.rules
   sudo udevadm control --reload
   ```

   The terminal prints the long line once more. That is normal.
2. **Unplug the speakers' USB cable and plug it back in.** The permission only works after that.

### Step 2: Choose how to run it

| Choose | If you | Lights come on by themselves |
| --- | --- | --- |
| [**A: AppImage**](#a-appimage) | want one file to download and open. **Not sure? Take this one.** | No, you press **Start** |
| [**B: Noctalia plugin**](#b-noctalia-plugin) | use the Noctalia shell | Yes, if you switch it on |
| [**C: Source code**](#c-source-code) | want to run or change the code | Yes, with an extra step |

You only need one of them.

#### A: AppImage

1. Open the [latest release](https://github.com/0rz0rz0rz/Arena-7-Lighting/releases/latest) and download the file that
   ends in `.AppImage`, under **Assets**.
2. Allow the file to run: right click it, open **Properties** and switch on **Executable** (some file managers call it
   "Allow running as a program").
3. Double click the file. A window opens.
4. Press **Start**. The window now says **Lights running** and the speakers light up.

You can close the window; the lights stay on. Open it again to change something or to press **Stop**.

Prefer the terminal? In the folder with the download, using the name of your file:

```sh
chmod +x Arena-7-Lighting-0.4.2-x86_64.AppImage
./Arena-7-Lighting-0.4.2-x86_64.AppImage
```

**To update**, download the new file, open it, and press **Stop** and then **Start** once.

#### B: Noctalia plugin

You need Noctalia 5.4 or newer, `git`, and `python3` 3.11 or newer.

1. Paste these three lines into a terminal:

   ```sh
   git clone https://github.com/0rz0rz0rz/Arena-7-Lighting.git ~/Arena-7-Lighting
   noctalia msg plugins source add arena-7-lighting path ~/Arena-7-Lighting/noctalia-plugin
   noctalia msg plugins enable 0rz0rz0rz/arena-7-lighting
   ```

   Keep the folder: the plugin runs from there. If you choose another one, its path must not contain spaces.
2. Open Noctalia's **Settings → Bar** and add the **Arena 7 Lighting** widget. A light bulb appears in the bar.
3. Click the light bulb and press **Start**. The panel now says **Lights running** and the speakers light up.
4. To have the lights come on every time, scroll down in the panel and switch on **Start with Noctalia**.

On the light bulb, scrolling changes the brightness and a right click switches the lights off and on. More about the
plugin is in its [README](noctalia-plugin/arena-7-lighting/README.md).

**To update:**

```sh
git -C ~/Arena-7-Lighting pull
noctalia msg plugins disable 0rz0rz0rz/arena-7-lighting
noctalia msg plugins enable 0rz0rz0rz/arena-7-lighting
```

#### C: Source code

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
   python3 arena-7-lighting/main.py
   ```

3. Press **Start**. The window now says **Lights running** and the speakers light up.
4. Optional: to have the lights come on at every login, follow
   [step 4 in the app README](arena-7-lighting/README.md#step-4-optional-start-the-lights-at-login).

**To update**, run `git -C ~/Arena-7-Lighting pull`, open the window, and press **Stop** and then **Start** once.

### Something does not work?

| What you see | What to do |
| --- | --- |
| **No access to the speakers** | Repeat step 1, and do not forget to unplug the USB cable and plug it back in. |
| **Speakers not connected** | Check the USB cable. `lsusb` must list `1038:1a00`; if it does not, try another USB port. |
| **Ambient** only glows dim grey, other styles work | Your desktop does not let programs read the screen, see below. |
| The AppImage does not open | Start it from a terminal to see the reason. If it mentions `fuse`, install your distribution's `fuse3` package, or add `--appimage-extract-and-run` after the file name. |
| The speakers stay lit after **Stop** | They keep their last color. To make them dark, set **All zones** to **Off** instead of pressing **Stop**. |
| The colors jump between two looks | Two lighting programs are running, for example the AppImage and the login service of the app from source. `pgrep -af ambient.py` lists them. Use only one. |

**Which desktops can use Ambient?** It is tested on Umbriel. Other Wayland desktops work if they offer
`ext-image-copy-capture-v1` or work with the tool `grim`, as Sway, Hyprland and Niri should. To check yours, install
`grim` and run `grim test.png`: if that makes a picture of your screen, Ambient works. `grim` is also needed if you have
several monitors or a rotated one. The other styles do not need any of this.

### Good to know

- All three use the same settings, in `~/.config/arena-7-lighting/`. You can switch between them and keep your presets.
- The AppImage and the plugin control the same lights: **Stop** in one also stops the other's.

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
QT_QPA_PLATFORM=offscreen ./dist/Arena-7-Lighting-0.4.2-x86_64.AppImage --selftest
```

The tests need PySide6 with WebEngine and `lupa`. They use temporary folders and stand-ins for the speakers, the
compositor and the system bus, so your lights, settings and presets are never touched.

## License

The code in this repository is MIT, see [LICENSE](LICENSE).

The AppImage also contains Qt and PySide6 under the LGPLv3, Python and other open source software.
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) lists all of it, with the licenses and where to get the source.
