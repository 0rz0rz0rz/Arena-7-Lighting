# Noctalia plugin API 43 — UI facts

Reference for plugin authors targeting `plugin_api = 43` (verified against
Noctalia 5.8.0 and the official community repo, 2026-12-22):

- Available: `ui.column/row/scroll/label/glyph/button/select/slider/toggle/
  colorPicker` (API 41) `/input/box/separator/progress`; `panel.render`,
  `setNeedsFrameTick` (API 18), `onFrameTick(deltaMs)`; palette roles
  `on_surface_variant`, `surface_container`, `error`, `outline_variant`,
  `primary`.
- Not available (newer APIs): `ui.segmented` (60), `ui.fillLabel` (51),
  `label.shadow` (51).
- Handler arguments are strings: select `onChange` (index, text); slider
  `onChange` value, `onDragEnd` no args; toggle `"true"`/`"false"`; input is
  uncontrolled (value seeds once per stable key).
- Sliders must commit on `onDragEnd`, never `onChange`: the host fires
  `onChange` as an echo when a render moves a slider.
- `noctalia plugins lint` rejects duplicate entry ids across `[[widget]]`
  and `[[panel]]` in `plugin.toml`.
- CLI verbs confirmed via `noctalia msg plugins --help`: `list`, `enable`,
  `disable`, `source {list|add|remove}`, `update`; panels toggle via
  `noctalia msg panel-toggle <id>:<panel>`.
