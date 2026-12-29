# Arena 7 Lighting — app from source

<img src="../docs/screenshots/app.webp" alt="App window with every zone on Ambient" width="260"> <img src="../docs/screenshots/app-color.webp" alt="App window editing a static color" width="260"> <img src="../docs/screenshots/app-settings.webp" alt="App window with the global settings and presets" width="260">

Lighting for SteelSeries Arena 7 speakers on Linux. The speakers follow the colors of your screen, each side its own
half, or every zone runs its own style. This page is about running the app from its source code.

There are two easier ways: the **AppImage**, one file to download and open ([how](../README.md#a-appimage)), and the
**plugin** for the Noctalia shell ([how](../README.md#b-noctalia-plugin)).

## Setup

### Step 1: Allow access to the speakers

Linux blocks programs from controlling the speakers until you allow it. You do this once. If you already did it for the
AppImage or the plugin, go to step 2.

1. Open a terminal, paste both lines and press Enter. Type your password when asked; nothing shows while you type.

   ```sh
   echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1a00", GROUP="input", MODE="0660", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-arena-7-lighting.rules
   sudo udevadm control --reload
   ```

   The terminal prints the long line once more. That is normal.
2. **Unplug the speakers' USB cable and plug it back in.** The permission only works after that.

### Step 2: Install what the app needs

On Arch Linux and its relatives:

```sh
sudo pacman -S --needed git python pyside6 qt6-webengine python-lupa
```

Elsewhere, install `git`, Python 3.11 or newer, PySide6 with WebEngine, and `lupa`. Also install `grim` if you have
several monitors or a rotated one.

### Step 3: Download and start it

```sh
git clone https://github.com/0rz0rz0rz/Arena-7-Lighting.git ~/Arena-7-Lighting
cd ~/Arena-7-Lighting
python3 arena-7-lighting/main.py
```

A window opens. Press **Start**: it now says **Lights running** and the speakers light up.

You can close the window; the lights stay on. To open it again, run the last two lines once more.

### Step 4 (optional): Start the lights at login

This sets up a small login service (a systemd user service), so the lights come on when you log in. Skip it if you use
the Noctalia plugin,
which can start the lights itself.

1. In the window, press **Stop** if the lights are running.
2. In a terminal, go to the project folder and paste these lines:

   ```sh
   cd ~/Arena-7-Lighting
   mkdir -p ~/.config/systemd/user
   sed "s|__ARENA_DIR__|$PWD/arena-7-lighting|" arena-7-lighting/arena-7-lighting.service > ~/.config/systemd/user/arena-7-lighting.service
   systemctl --user daemon-reload
   systemctl --user enable --now arena-7-lighting.service
   ```

3. The speakers light up now and at every login. Open the window again: it has a new switch, **Start on login**, to turn
   this off and on.

If you move the project folder later, do step 4 again.

To remove the service:

```sh
systemctl --user disable --now arena-7-lighting.service
rm ~/.config/systemd/user/arena-7-lighting.service
systemctl --user daemon-reload
```

### Updating

```sh
git -C ~/Arena-7-Lighting pull
```

Then open the window and press **Stop** and then **Start** once.

## Using the window

- **At the top** you see whether the lights are running and the speakers are connected, with **Start** or **Stop**.
  After
  **Stop** the speakers keep their last color. To make them dark, set **All zones** to **Off** instead of pressing
  **Stop**.
- **All zones** sets every zone to Ambient, Cycle or Off.
- **The drawing** shows the colors on the speakers right now. Click a zone to edit it: the glow behind a speaker is its
  rear zone, the foot its base zone. **Identify** blinks it on the real speaker.
- **Style** of the picked zone:

  | Style | What it does |
  | --- | --- |
  | Ambient | Follows the colors on that side of the screen |
  | Static color | Stays on one color |
  | Color cycle | Runs through all colors; **Hue offset** shifts this zone's colors against the others |
  | Breathing | Fades one color in and out |
  | Off | Stays dark |

  The dots under the color picker are your favorites, then the last colors you used. **Keep** adds the current color to
  the favorites, up to 8.
- **Global** has the settings for all zones:

  | Setting | What it does |
  | --- | --- |
  | Brightness | For all zones together |
  | Update rate | How often the screen is read. Lower uses less CPU; the lights stay smooth either way |
  | Color speed | How fast Ambient follows the screen. Lower is calmer |
  | Vividness | Makes Ambient more colorful, useful on dark or grey desktops. 0 shows the plain screen color |
  | Fade out when locked or asleep | The lights go out while the screen is locked or the computer sleeps |
  | Start on login | Only there with the login service from step 4 |

- **Presets**: type a name and press **Save** to store the whole look, pick one and press **Load** to get it back. The
  trash button deletes it. Deleting and replacing ask for a second click. A preset never changes the two switches under
  Global.

Every change reaches the lights within about a second.

## Something does not work?

| What you see | What to do |
| --- | --- |
| **No access to the speakers** | Repeat step 1, and do not forget to unplug the USB cable and plug it back in. |
| **Speakers not connected** | Check the USB cable. `lsusb` must list `1038:1a00`; if it does not, try another USB port. |
| **Ambient** only glows dim grey, other styles work | Your desktop does not let programs read the screen. [How to check](../README.md#something-does-not-work) |
| The lights do not go out on the lock screen | Your lock screen must report to systemd-logind, as Noctalia's does. |
| The speakers stay lit after **Stop** | They keep their last color. To make them dark, set **All zones** to **Off** instead of pressing **Stop**. |
| The colors jump between two looks | Two lighting programs are running, for example the AppImage and the login service of the app from source. `pgrep -af ambient.py` lists them. Use only one. |
| The login service does not start | See why with `journalctl --user -u arena-7-lighting.service -n 20`. |
| Your settings look different after an update | Very old settings were converted. The old file is `config.json.v1.bak`, see below. |

## Where your settings live

Everything is in `~/.config/arena-7-lighting/`:

| File | What it holds |
| --- | --- |
| `config.json` | Your settings |
| `presets.json` | Your presets |
| `colors.json` | Favorite and recent colors |
| `config.json.v1.bak` | Your settings from before they were converted, if they came from a very old version |
| `config.json.damaged` | A copy of a settings file that could not be read, for example after a typo. The window then says so and shows the defaults |
| `daemon.pid`, `.lock` | Used by the app itself |

## How it works

- The window (`main.py`) shows the same panel as the Noctalia plugin and takes its colors from Noctalia, KDE or Qt,
  whichever it finds. It changes the settings; `ambient.py`, the daemon, reads
  them and controls the lights.
- **Start** and **Stop** control the login service if it is installed, otherwise the daemon directly.
- With one unrotated monitor the compositor hands over changed pictures directly. Otherwise `grim` takes each picture,
  which needs about three times the CPU.
- The lights are refreshed 60 times a second, with colors blended between two pictures.
- How Ambient picks its colors, and how to run the tests: [main README](../README.md#how-ambient-picks-its-colors).
