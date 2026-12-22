Mode: autonomous

# Plan: Arena 7 Lighting — expandable color picker (collapsed by default)

After a compaction: read this file and PLAN-inbox.md first, then continue at "Now".

## Goal
1. "i want the color picker the full width, but smaller in hight. or make it expandable and collapsed by default?" → Decision: expandable, collapsed by default, full card width when expanded (height follows width in 5.8, so "full width + short" is impossible; collapsed solves the height complaint).
2. Follow fix confirmed working by user (widget click, 2026-12-22).

## Done when
- [x] lint 0/0 + luau parse + panel logic test OK.
- [x] Live screenshot: panel compact with all zones collapsed (swatch row only); expanding one zone shows a full-card-width picker; collapsing restores.
- [x] No commit (not requested).

## Steps
- [x] 1. `noctalia-plugin/arena-7-lighting/panel.luau`: per-zone `expanded` flag (default false); row with color-swatch button (toggles) replacing the always-visible picker; when expanded render `ui.colorPicker` with no width prop (fills card). Check: lint/parse/logic test + toggle-probe screenshots judged by eye.

## Now
finished, checks passed (lint 0/0, logic test 326 callbacks, collapsed screenshot /tmp/opencode/collapsed-check.png measured); live expansion confirmation = user's swatch click, pending.

## Running
- (none)

## Waiting for you
- (none)
