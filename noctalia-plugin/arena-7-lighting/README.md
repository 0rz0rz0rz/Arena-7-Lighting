# Arena 7 Lighting — Noctalia plugin

<img src="../../docs/screenshots/plugin-panel.png" alt="The panel in Noctalia" width="360">

Noctalia panel + bar widget for the Arena 7 speaker lighting: all-zones row
(Ambient / Cycle / Off), a speaker map with an editor for the picked zone
(style, color, hue offset), global brightness / update rate / color speed /
start on login, presets, and service status + start/stop. It is a control surface only —
the daemon in the core app renders the lights.

| Field | Value |
| --- | --- |
| ID | `0rz0rz0rz/arena-7-lighting` |
| Entries | Bar widget: `bar`; panel: `main` |
| Version | `0.2.0` |
| Needs Noctalia | `5.4.0` or newer (plugin API 43) |

## Requirements

- Noctalia 5.4.0 or newer (plugin API 43).
- `python3` and `systemctl` on PATH (declared in `plugin.toml`).
- A checkout of this repo: the helper walks up from the plugin directory to
  find the `arena-7-lighting/` core modules; set `ARENA_CORE_DIR` to point
  somewhere else.
- The one-time udev rule from the core app (`99-arena-rgb.rules`,
  **sudo**): the daemon needs hidraw access. The helper itself never opens
  `/dev` — it only reads/writes the config and talks to the service.

## Install

```
noctalia plugins lint noctalia-plugin/arena-7-lighting
noctalia msg plugins source add arena-7-lighting path /path/to/this/repo/noctalia-plugin
noctalia msg plugins enable 0rz0rz0rz/arena-7-lighting
```

Then add the **Arena 7 Lighting** widget to a bar (Noctalia Settings →
Bar). Clicking it toggles the panel; from a terminal or a keybind:

```
noctalia msg panel-toggle 0rz0rz0rz/arena-7-lighting:main
```

## Shared state with the core app

The plugin writes the same `~/.config/arena-7-lighting/config.json` and
controls the same `arena-7-lighting.service` user unit as the core GUI, and
presets live in the same `presets.json` beside the config. The daemon
hot-reloads the config on change, so edits from either surface reach the
lights within about a second. "Start on login" runs
`systemctl --user enable/disable` on that unit and shows its real state.

## Helper contract (`arena_helper.py`)

The Luau side (`lib/helper.luau`) runs
`python3 arena_helper.py <command> --request REQ.json --response RES.json`
and reads the payload from the response file; a small status JSON goes to
stdout. Commands:

| Command | Purpose |
| --- | --- |
| `state` | current config + service status + device info |
| `set-zone` | one zone (0–3): style, color, hue offset |
| `set-global` | brightness / fps / smoothness / autostart (enables/disables the unit) |
| `quick-all` | every zone at once: `ambient`, `cycle` or `off` |
| `preset-list`, `preset-save`, `preset-delete`, `preset-apply` | presets |
| `service` | `action`: `status`, `start`, `stop` (via `systemctl --user`) |
| `probe` | device info + dry-run flag |

Config and preset paths can be overridden with `ARENA_CONFIG_PATH` /
`ARENA_PRESETS_PATH`; `dry_run: true` is accepted and echoed.

## Development

- Lint: `noctalia plugins lint noctalia-plugin/arena-7-lighting`
  (0 errors, 0 warnings).
- Tests: `python3 noctalia-plugin/arena-7-lighting/tests/test_arena_helper.py`
  (temp config only, no real writes).
