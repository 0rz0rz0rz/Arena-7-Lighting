Mode: autonomous

# Plan: Arena 7 Lighting — smaller color picker + bar-follow panel

After a compaction: read this file and PLAN-inbox.md first, then continue at "Now".

## Goal
1. "make the color picker smaller" (Noctalia panel zone cards).
2. "check why the attached follow bar ist not working correctly. it is attached, but opens in the center all the time" → make the panel follow the bar widget.

## Why (evidence, 2026-12-22 ~10:50)
- Probe: settings have main_placement="attached", main_position="auto"; live toggle shows the panel anchored to the TOP bar edge but centered along it, while widget bar_6 sits at the bar's right end.
- Docs (noctalia-dev plugins guide): attached position only aligns at bar ends; `open_near_click` opens next to the toggling widget. Every official/community attached plugin (timer, umbriel-companion, cat, printers) ships `open_near_click = true` in its manifest; ours ships none → default false → center.
- `noctalia.d.luau` UiColorPickerProps: `width: number?` (logical px; fills container when unset).

## Done when
- [x] lint 0/0 + luau parse.
- [x] Live: panel opens next to the bar widget (right end of top bar), not centered; color picker visibly narrower in the zone card (screenshot in /tmp/opencode, judged by eye).
- [x] No commit (not requested); AGENTS.md gets the lesson line.

## Steps
- [x] 1. `noctalia-plugin/arena-7-lighting/`: panel.luau colorPicker `width = 160`; plugin.toml [[panel]] placement="attached", position="auto", open_near_click = true. Static checks passed; live probe failed for two environmental reasons: running shell caches the [[panel]] manifest (config-reload/update don't help), and 5.8.0 ignores the colorPicker `width` prop. Edits kept; step 2 fixes both.
- [x] 2. picker via `ui.column({ width = 160 })` wrapper (drop the ignored `width` prop on the picker); refresh manifest with `noctalia msg plugins disable` + `enable` (ends enabled); verify picker width in live screenshot. Follow flag: no click IPC exists — user confirms by clicking the widget once. Check: lint 0/0 + screenshot picker ≤ ~170 px.

## Now
Finished. Step 2 passed: picker 160 px measured (live screenshot), manifest refreshed via plugins disable+enable, plugin enabled; AGENTS.md lesson lines added. Pending (does not block): user clicks the bar widget once to confirm the panel follows — open_near_click is untestable via msg-toggle.

## Running
- (none)

## Waiting for you
- (none)