<!-- noctalia-pr-template:v1 -->

## Plugin

- **Id:** `0rz0rz0rz/arena-7-lighting`
- [x] New plugin
- [ ] Update to an existing plugin (version bumped in `plugin.toml`)

## What it does

Controls the lights of SteelSeries Arena 7 speakers, which have no Linux software from the vendor. The speakers follow
the colors of the screen, each side its own half, or run a style per zone (static color, color cycle, breathing, off).

- Panel with a drawing of the speakers in their live colors, an editor for the picked zone, global settings and presets.
- Bar widget: click for the panel, scroll for the brightness, right click for lights off and on.
- The service entry runs the lighting program and starts it with Noctalia if the user switches that on (off by default).

## External dependencies

- `python3` (3.11+, standard library only): the helper and the lighting program.
- `grim` (optional): screen colors where `ext-image-copy-capture-v1` is not available or several monitors are used.
- `systemctl` (optional): only for users of the standalone app who installed its systemd user service.
- A udev rule for the speakers, which the user installs once with sudo. The panel copies the command; the plugin never
  runs sudo itself.

**Processes:** `python3 arena_helper.py <command>` for each change. While the lights run, `python3 ambient.py` as a
`noctalia.runStream()` of the service entry; it ends on Stop, on disable or uninstall, and by itself when Noctalia is gone.
`grim` from there. `systemctl --user is-active|is-enabled|start|stop|enable|disable arena-7-lighting.service` only if that
unit is installed.

**Files written:** `~/.config/arena-7-lighting/` (`config.json`, `presets.json`, `colors.json`, `daemon.pid`, `.lock`, and
`.v1.bak`/`.damaged` copies of old or damaged files), two small files in `$XDG_RUNTIME_DIR` (live colors, Identify
request), request files and Python's cache in the plugin data directory, and the speakers' `/dev/hidraw*` device.

**Network:** none. **Screen capture:** each picture is reduced to two colors in memory, never saved or sent.
**System bus:** listens to logind for lock and sleep, with a delay inhibitor of 2 seconds at most for the fade.

`arena_core/` is the lighting program from https://github.com/0rz0rz0rz/Arena-7-Lighting, readable source, included so the
plugin works alone.

## Testing

- [ ] Tested on Niri
- [ ] Tested on Hyprland
- [ ] Tested on Sway
- [x] Tested on another compositor: Umbriel 1.1.0
- **Noctalia version tested against:** 5.8.0
- **Plugin API level:** 43

With the speakers: every style, presets, Identify, widget click/scroll/right click, fade on lock. In a fresh profile
without the speakers: first start, missing permission, speakers plugged in later, disable/enable, start with Noctalia,
Noctalia quitting and being killed (no process stays behind). Automated tests are in the app's repository.

## Screenshots / Videos

<!-- After pushing: screenshot.webp and thumbnail.webp by raw URL of the pushed commit. -->

## Checklist
**Ready-for-review requirement:** Every box in this section must be checked. If any statement is not true, keep the
pull request as Draft. An explanation does not replace a required check.

Manifest descriptions and all README prose must be English; no translated sections or localized README copies.

- [ ] The directory name matches the part of `id` after the `/` in `plugin.toml` exactly.
- [ ] It ships `plugin.toml`, `README.md`, `thumbnail.webp`, and `translations/en.json`.
- [ ] `README.md` follows the
      [README template](https://github.com/noctalia-dev/community-plugins/blob/main/README_TEMPLATE.md), documents
      every entry id and dependency, and includes exact panel IPC commands and launcher prefixes where applicable.
- [ ] `thumbnail.webp` is present and relevant; for a new plugin I created it with the [thumbnail generator](https://assets.noctalia.dev/plugins/thumbnail-generator.html), and for an update I regenerated it with the generator if the visual identity or user-facing appearance changed.
- [ ] `version` follows semver and is bumped in this PR; `plugin_api` is the oldest API level this plugin requires.
- [ ] Every non-English translation in this PR uses a locale supported by Noctalia core, and I can read, write, and
      understand that language well enough to review and maintain it (no unreviewed machine/LLM translations).
- [ ] I did not edit `catalog.toml`; CI generates it.
- [ ] This PR touches exactly one plugin directory.

## Code review attestation

Plugins run as trusted, unsandboxed Luau in the user's session. Confirm:
**Ready-for-review requirement:** Every attestation below must be checked.

- [ ] The code is readable and not obfuscated, minified, or generated.
- [ ] Code identifiers and code comments are in English.
- [ ] It does not download and execute remote code.
- [ ] Every network call, filesystem write, and spawned process is something the description above accounts for.
- [ ] I have the right to publish this code under the `license` declared in `plugin.toml`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
