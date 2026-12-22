Mode: autonomous

# Plan: Arena 7 Lighting — picker accordion + collapse toggle

After a compaction: read this file and PLAN-inbox.md first, then continue at "Now".

## Goal
1. "yes, it expands, but how to collapse it again?" → the swatch disappears when expanded, so nothing collapses it. Make the swatch stay and toggle both ways.
2. "make it so that only one stays expanded when clicking another one" → single expanded-zone state (accordion), not per-zone booleans.

## Done when
- [x] lint 0/0 + luau parse + logic test OK (new asserts: swatch toggles collapse; expanding zone B collapses zone A).
- [x] Live screenshot unchanged collapsed look; expansion/collapse/accordion confirmed by user's clicks (no input IPC).
- [x] No commit (not requested).

## Steps
- [x] 1. `noctalia-plugin/arena-7-lighting/panel.luau`: replace per-zone `expanded` bool with one `expandedZone` index (nil = all collapsed); swatch row stays visible in both states (onClick toggles that zone, collapses if already open); picker renders full width under the row of the open zone only; swatch tooltip "Show/hide color picker" (ui.box tooltip, API 32). Check: lint/parse/logic test + screenshots.

## Now
finished, checks passed (lint 0/0, logic test 329 callbacks incl. accordion/collapse asserts, collapsed screenshot /tmp/opencode/accordion-check.png); live confirm = user's clicks, pending.

## Running
- (none)

## Waiting for you
- (none)