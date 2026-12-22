--!nonstrict
-- Arena 7 Lighting panel: the control surface mirroring arena-7-lighting/gui.py.
-- Every action goes through lib/helper.luau (arena_helper.py); the daemon
-- (ambient.py) renders. State is fetched on open and after every write; a light
-- status poll (3 s, gui.py's cadence) keeps the "daemon:" label fresh while open.
-- Sliders commit on onDragEnd, not onChange (Umbriel ui/controls.luau pattern):
-- the host also fires onChange as an echo when a render moves a slider.

local helper = require("./lib/helper.luau")

-- gui.py: STYLES / ZONES / STATUS_POLL_MS / slider ranges / labels.
local STYLES = { "ambient", "static", "cycle", "breath", "off" }
local STYLE_LABELS = { "Ambient", "Static color", "Color cycle", "Breathing", "Off" }
local ZONES = { "Left base", "Left rear", "Right base", "Right rear" }
local STATUS_POLL_MS = 3000
local GLOBAL_SLIDERS = {
  { key = "brightness", label = "Brightness", min = 0, max = 100 },
  { key = "fps", label = "Update rate (CPU)", min = 1, max = 30 },
  { key = "smoothness", label = "Smoothness", min = 0, max = 100 },
}

local S = {
  loaded = false,
  config = nil,         -- latest v2 config from the helper
  service = "unknown",  -- daemon: running | stopped | unknown
  presets = {},         -- sorted preset names
  presetIndex = 0,      -- 0-based selection, like gui.py's QComboBox
  presetName = "",      -- seeds the uncontrolled name input
  presetNameSeq = 0,    -- bump to recreate the input (clears it after a save)
  draft = {},           -- slider values mid-drag, keyed like the slider keys
  -- expandedZone: index of the zone whose picker is open; nil = all collapsed.
  -- One value, not per-zone flags: opening a zone collapses the previous (accordion).
  error = "",
  pollMs = 0,
}

-- gui.py style keys -> select index (0-based).
local function styleIndex(style)
  for i, s in ipairs(STYLES) do
    if s == style then return i - 1 end
  end
  return 0
end

local function hexChannel(n)
  return string.format("%02X", math.floor(tonumber(n) or 0))
end

local function toHex(rgb)
  if type(rgb) ~= "table" then return "#000000" end
  return "#" .. hexChannel(rgb[1]) .. hexChannel(rgb[2]) .. hexChannel(rgb[3])
end

local function fromHex(hex)
  local r, g, b = string.match(hex or "", "#(%x%x)(%x%x)(%x%x)")
  if not r then return nil end
  return { tonumber(r, 16), tonumber(g, 16), tonumber(b, 16) }
end

local function setError(err)
  S.error = (type(err) == "table" and err.error) or "The helper call failed."
end

-- The helper's response carries the authoritative config; a draft can never
-- survive it (drag ends before the response is read).
local function applyConfig(cfg)
  if type(cfg) == "table" and cfg.zones and cfg.global then
    S.config = cfg
    S.draft = {}
  end
end

local render -- assigned after the builders; events only fire after load.

-- gui.py._poll_status: failures stay silent ("unknown"), never an error label.
local function refreshServiceStatus()
  helper.call("service", { action = "status" }, function(err, data)
    if err then return end
    local state = data.state or "unknown"
    if state ~= S.service then
      S.service = state
      render()
    end
  end)
end

local function writeGlobal(key, value)
  local request = {}
  request[key] = value
  helper.call("set-global", request, function(err, data)
    if err then
      setError(err)
    else
      applyConfig(data.config)
      S.error = ""
    end
    render()
  end)
end

local function writeZone(zone, fields)
  local request = { zone = zone }
  for k, v in pairs(fields) do request[k] = v end
  helper.call("set-zone", request, function(err, data)
    if err then
      setError(err)
    else
      applyConfig(data.config)
      S.error = ""
    end
    render()
  end)
end

local function quickAll(style)
  helper.call("quick-all", { style = style }, function(err, data)
    if err then
      setError(err)
    else
      applyConfig(data.config)
      S.error = ""
    end
    render()
  end)
end

local function runService(action)
  helper.call("service", { action = action }, function(err, data)
    if err then
      setError(err)
    elseif data.success == false then
      -- gui.py._run_service: "<action> failed: <message>"
      S.error = ("%s failed: %s"):format(action,
        tostring(data.message or ("exit " .. tostring(data.exit_code))))
    else
      S.error = ""
      refreshServiceStatus()
    end
    render()
  end)
end

local function refreshPresets()
  helper.call("preset-list", {}, function(err, data)
    if err then
      setError(err)
      render()
      return
    end
    S.presets = data.names or {}
    if S.presetIndex > #S.presets then S.presetIndex = 0 end
    render()
  end)
end

local function applyPreset()
  local name = S.presets[S.presetIndex + 1]
  if not name then
    S.error = "no preset selected"
    render()
    return
  end
  helper.call("preset-apply", { name = name }, function(err, data)
    if err then
      setError(err)
    else
      applyConfig(data.config)
      S.error = ""
    end
    render()
  end)
end

local function savePreset()
  local name = noctalia.string.trim(S.presetName or "")
  if name == "" then
    S.error = "preset needs a name"
    render()
    return
  end
  helper.call("preset-save", { name = name }, function(err, data)
    if err then
      setError(err)
      render()
      return
    end
    S.presets = data.names or {}
    S.presetIndex = 0
    for i, n in ipairs(S.presets) do
      if n == name then S.presetIndex = i - 1 break end
    end
    S.presetName = ""
    -- The input is uncontrolled: a fresh key recreates it, seeding the cleared name.
    S.presetNameSeq = S.presetNameSeq + 1
    S.error = ""
    render()
  end)
end

local function deletePreset()
  local name = S.presets[S.presetIndex + 1]
  if not name then
    S.error = "no preset selected"
    render()
    return
  end
  helper.call("preset-delete", { name = name }, function(err, data)
    if err then
      setError(err)
      render()
      return
    end
    S.presets = data.names or {}
    if S.presetIndex > #S.presets then S.presetIndex = 0 end
    S.error = ""
    render()
  end)
end

-- gui.py card: QFrame #card (surface_container, radius 10), margins ~12.
local function card(children)
  return ui.column({ gap = 8, padding = 12, fill = "surface_container", radius = 10 }, children)
end

local function cardTitle(text)
  return ui.label({ text = text, fontSize = 14, fontWeight = "semibold" })
end

local function muted(text, width, align)
  return ui.label({ text = text, width = width, color = "on_surface_variant",
                    fontSize = 12, textAlign = align })
end

local function quickRow()
  return ui.row({ gap = 8 }, {
    ui.button({ text = "All Ambient", variant = "primary", flexGrow = 1,
                onClick = function() quickAll("ambient") end }),
    ui.button({ text = "All Cycle", variant = "primary", flexGrow = 1,
                onClick = function() quickAll("cycle") end }),
    ui.button({ text = "All Off", variant = "primary", flexGrow = 1,
                onClick = function() quickAll("off") end }),
  })
end

local function zoneCard(index)
  local z = S.config.zones[index + 1]
  if type(z) ~= "table" then z = {} end
  local style = STYLES[styleIndex(z.style) + 1] or "ambient"
  -- gui.py._update_zone_controls: color matters for static/breath, hue for cycle.
  local colorOn = style == "static" or style == "breath"
  local hueOn = style == "cycle"
  local hueKey = "hue:" .. index
  local hue = tonumber(z.hue_offset) or 0
  local shownHue = S.draft[hueKey] or hue
  local styleSelect = ui.select({ key = "style:" .. index, options = STYLE_LABELS,
                                  selectedIndex = styleIndex(style),
                                  onChange = function(idx)
                                    local picked = STYLES[(tonumber(idx) or 0) + 1]
                                    if picked then writeZone(index, { style = picked }) else render() end
                                  end })
  local rows = {
    ui.label({ text = ZONES[index + 1], fontWeight = "semibold" }),
    -- The swatch row stays in both states: its swatch toggles this zone's picker.
    ui.row({ gap = 8, align = "center" }, {
      styleSelect,
      ui.box({ key = "swatch:" .. index, fill = toHex(z.color), width = 24, height = 24, radius = 6,
              tooltip = "Show/hide color picker",
              onClick = function()
                if S.expandedZone == index then S.expandedZone = nil else S.expandedZone = index end
                render()
              end }),
    }),
  }
  if S.expandedZone == index then
    -- No width prop -> the picker fills the card width (5.8.0 ignores it anyway).
    table.insert(rows, ui.colorPicker({ key = "color:" .. index, value = toHex(z.color), enabled = colorOn,
                                        onChangeEnd = function(hex)
                                          local rgb = fromHex(hex)
                                          if rgb then writeZone(index, { color = rgb }) else render() end
                                        end }))
  end
  table.insert(rows, ui.row({ gap = 8, align = "center" }, {
    muted("Hue offset", 120),
    ui.slider({ key = "slider:" .. hueKey, min = 0, max = 359, step = 1, value = shownHue,
                enabled = hueOn, flexGrow = 1,
                onChange = function(text)
                  local n = tonumber(text)
                  if n then S.draft[hueKey] = n end
                  render()
                end,
                onDragEnd = function()
                  local v = S.draft[hueKey]
                  S.draft[hueKey] = nil
                  if v then writeZone(index, { hue_offset = v }) else render() end
                end }),
    muted(("%d°"):format(shownHue), 40, "end"),
  }))
  return card(rows)
end

local function globalCard()
  local g = S.config.global
  local rows = { cardTitle("Global") }
  for _, spec in ipairs(GLOBAL_SLIDERS) do
    local key = spec.key
    local shown = S.draft[key] or tonumber(g[key]) or spec.min
    table.insert(rows, ui.row({ gap = 8, align = "center" }, {
      muted(spec.label, 120),
      ui.slider({ key = "slider:" .. key, min = spec.min, max = spec.max, step = 1,
                  value = shown, flexGrow = 1,
                  onChange = function(text)
                    local n = tonumber(text)
                    if n then S.draft[key] = n end
                    render()
                  end,
                  onDragEnd = function()
                    local v = S.draft[key]
                    S.draft[key] = nil
                    if v then writeGlobal(key, v) else render() end
                  end }),
      muted(("%d"):format(shown), 36, "end"),
    }))
  end
  -- gui.py also runs systemctl enable/disable here; the helper's set-global
  -- persists the flag only (Step 3 scope: autostart -> set-global).
  table.insert(rows, ui.row({ gap = 8, align = "center" }, {
    ui.toggle({ key = "autostart", checked = g.autostart == true,
                onChange = function(v) writeGlobal("autostart", v == "true") end }),
    ui.label({ text = "Start on login (autostart)", flexGrow = 1 }),
  }))
  table.insert(rows, ui.row({ gap = 8, align = "center" }, {
    ui.button({ text = "Start", onClick = function() runService("start") end }),
    ui.button({ text = "Stop", onClick = function() runService("stop") end }),
    ui.label({ text = "daemon: " .. S.service, flexGrow = 1, textAlign = "end",
               color = "on_surface_variant", fontSize = 12 }),
  }))
  if S.error ~= "" then
    table.insert(rows, ui.label({ text = S.error, color = "error", fontSize = 12, maxLines = 3 }))
  end
  return card(rows)
end

local function presetsCard()
  local has = #S.presets > 0
  return card({
    cardTitle("Presets"),
    ui.row({ gap = 8, align = "center" }, {
      ui.select({ key = "preset", options = S.presets, selectedIndex = S.presetIndex,
                  enabled = has, flexGrow = 1,
                  onChange = function(idx)
                    S.presetIndex = tonumber(idx) or 0
                    render()
                  end }),
      ui.button({ text = "Load", enabled = has, onClick = applyPreset }),
    }),
    ui.row({ gap = 8, align = "center" }, {
      ui.input({ key = "preset-name:" .. S.presetNameSeq, value = S.presetName,
                 placeholder = "Preset name", flexGrow = 1,
                 onChange = function(text) S.presetName = text end,
                 onSubmit = function() savePreset() end }),
      ui.button({ text = "Save", onClick = savePreset }),
      ui.button({ text = "Delete", enabled = has, onClick = deletePreset }),
    }),
  })
end

render = function()
  local body
  if not S.loaded or not S.config then
    body = { muted("Loading…") }
  else
    body = { quickRow() }
    for i = 0, 3 do table.insert(body, zoneCard(i)) end
    table.insert(body, globalCard())
    table.insert(body, presetsCard())
  end
  panel.render(ui.column({ flexGrow = 1, gap = 12 }, {
    ui.label({ text = "Arena 7 Lighting", fontSize = 16, fontWeight = "bold" }),
    ui.scroll({ flexGrow = 1, gap = 12 }, body),
  }))
end

function onOpen(_context)
  S.loaded = false
  S.error = ""
  S.draft = {}
  S.expandedZone = nil
  S.pollMs = 0
  render()
  panel.setNeedsFrameTick(true)
  helper.call("state", {}, function(err, data)
    if err then
      setError(err)
    else
      applyConfig(data.config)
      S.service = (type(data.service) == "table" and data.service.state) or "unknown"
    end
    S.loaded = true
    render()
  end)
  refreshPresets()
end

function onClose()
  panel.setNeedsFrameTick(false)
  -- Drop callbacks of this session (helper.generation is captured per call).
  helper.generation = helper.generation + 1
end

function onExit()
  helper.generation = helper.generation + 1
end

function onFrameTick(deltaMs)
  S.pollMs = S.pollMs + (tonumber(deltaMs) or 0)
  if S.pollMs < STATUS_POLL_MS or not S.loaded then return end
  S.pollMs = 0
  refreshServiceStatus()
end
