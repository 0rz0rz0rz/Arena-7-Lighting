--!nonstrict
-- Arena 7 Lighting panel: the one UI of the Noctalia plugin and the standalone app (arena-7-lighting/host).
-- Every action goes through lib/helper.luau (arena_helper.py); the daemon (ambient.py) renders the lights.
-- Layout: status, "all zones" row, a 2x2 map of the speakers, an editor for the picked zone that only shows
-- the controls its style uses, then global settings and presets.
-- Sliders commit on onDragEnd, not onChange: the host also fires onChange as an echo when a render moves one.
-- Runs on Noctalia's Luau and the app's Lua 5.4: no Luau-only syntax here.

local helper = require("./lib/helper.luau")

local STYLES = { "ambient", "static", "cycle", "breath", "off" }
local STYLE_LABELS = { "Ambient", "Static color", "Color cycle", "Breathing", "Off" }
local STYLE_HINTS = {
  ambient = "Follows the colors on this side of the screen.",
  static = "Stays on one color.",
  cycle = "Runs through all colors in 10 seconds.",
  breath = "Fades one color in and out.",
  off = "This zone stays dark.",
}
local ZONES = { "Left base", "Left rear", "Right base", "Right rear" }  -- the config's zone order
local QUICK = { { "ambient", "Ambient" }, { "cycle", "Cycle" }, { "off", "Off" } }
local STATUS_POLL_MS = 3000
local GLOBAL_SLIDERS = {
  { key = "brightness", label = "Brightness", min = 0, max = 100, unit = "%" },
  { key = "fps", label = "Update rate", min = 1, max = 30, unit = " fps",
    tooltip = "Screen captures per second in Ambient. Lower uses less CPU." },
  -- The config calls it "smoothness", but higher has always meant faster changes.
  { key = "smoothness", label = "Color speed", min = 0, max = 100, unit = "%",
    tooltip = "How fast Ambient follows the screen. Lower is calmer." },
}

local S = {
  loaded = false,
  config = nil,         -- latest v2 config from the helper
  service = "unknown",  -- daemon: running | stopped | unknown
  serviceBusy = false,  -- a start/stop is on its way
  childMode = false,    -- AppImage: the app runs the daemon itself, nothing starts at login
  autostart = false,    -- what systemd does at login
  device = true,        -- speaker connected (assumed until the helper answers)
  zone = 0,             -- picked zone, 0-based like the config
  writes = 0,           -- saves without an answer yet
  changes = 0,          -- counts edits, to tell answers from before the last one
  presets = {},         -- sorted preset names
  presetIndex = 0,      -- 0-based selection
  presetName = "",      -- seeds the uncontrolled name input
  confirm = "",         -- preset action waiting for its second click: "delete" | "replace" | ""
  presetNameSeq = 0,    -- bump to recreate the input (clears it after a save)
  draft = {},           -- slider values mid-drag, keyed like the slider keys
  error = "",
  pollMs = 0,
}

local render -- assigned after the builders; events only fire after load.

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

local function whole(n)
  return math.floor((tonumber(n) or 0) + 0.5)
end

local function setError(err)
  S.error = (type(err) == "table" and err.error) or "The helper call failed."
end

local function isConfig(cfg)
  return type(cfg) == "table" and type(cfg.zones) == "table" and type(cfg.global) == "table"
end

local function sameConfig(a, b)
  if type(a) ~= "table" or type(b) ~= "table" then return a == b end
  for k, v in pairs(a) do
    if not sameConfig(v, b[k]) then return false end
  end
  for k in pairs(b) do
    if a[k] == nil then return false end
  end
  return true
end

local function applyService(service)
  if type(service) ~= "table" then return end
  S.service = service.state or "unknown"
  if service.mode ~= nil then S.childMode = service.mode == "child" end
  if service.autostart ~= nil then S.autostart = service.autostart == true end
end

local function applyDevice(device)
  if type(device) == "table" then S.device = device.present == true end
end

local function loadState(keepError)
  helper.call("state", {}, function(err, data)
    if err then
      setError(err)
    else
      if isConfig(data.config) then
        if S.writes == 0 or not S.config then S.config = data.config end
        S.autostart = data.config.global.autostart == true
      end
      applyService(data.service)
      applyDevice(data.device)
      if not keepError then S.error = "" end
      if type(data.warning) == "string" then S.error = data.warning end
    end
    S.loaded = true
    render()
  end)
end

-- A failed poll keeps the last known state; it is not worth an error message.
local function refreshStatus()
  local changes = S.changes
  helper.call("service", { action = "status" }, function(err, data)
    if err or S.serviceBusy then return end
    local before, hadDevice = S.service, S.device
    applyService(data)
    applyDevice(data.device)
    -- Changed elsewhere (the other window, an editor), and nothing is being edited here.
    local moved = changes == S.changes and S.writes == 0 and next(S.draft) == nil
      and isConfig(data.config) and not sameConfig(data.config, S.config)
    if moved then S.config = data.config end
    if moved or S.service ~= before or S.device ~= hadDevice then render() end
  end)
end

-- Saves show at once (the callers change S.config first). Only the answer to the last open save is taken: an
-- earlier one does not know the later changes yet and would make controls jump back.
local function save(command, request)
  S.writes = S.writes + 1
  S.changes = S.changes + 1
  helper.call(command, request, function(err, data)
    S.writes = math.max(0, S.writes - 1)
    if err then
      setError(err)
      loadState(true)  -- show what is really saved
    else
      if S.writes == 0 and isConfig(data.config) then S.config = data.config end
      S.error = ""
    end
    render()
  end)
  render()
end

local function writeGlobal(key, value)
  S.config.global[key] = value
  save("set-global", { [key] = value })
end

local function writeZone(zone, key, value)
  S.config.zones[zone + 1][key] = value
  save("set-zone", { zone = zone, [key] = value })
end

local function quickAll(style)
  for _, z in ipairs(S.config.zones) do z.style = style end
  save("quick-all", { style = style })
end

local function setAutostart(on)
  S.autostart = on
  save("set-global", { autostart = on })
end

local function runService(action)
  S.serviceBusy = true
  render()
  helper.call("service", { action = action }, function(err, data)
    S.serviceBusy = false
    if err then
      setError(err)
    elseif data.success == false then
      S.error = ("Could not %s the lights: %s"):format(action,
        tostring(data.message or ("exit " .. tostring(data.exit_code))))
    else
      S.error = ""
    end
    refreshStatus()
    render()
  end)
end

local function setPresets(names, selected)
  S.presets = names or {}
  for i, n in ipairs(S.presets) do
    if n == selected then S.presetIndex = i - 1 end
  end
  if S.presetIndex >= #S.presets then S.presetIndex = math.max(0, #S.presets - 1) end
end

local function presetCall(command, name, done)
  S.confirm = ""
  helper.call(command, name and { name = name } or {}, function(err, data)
    if err then
      setError(err)
    else
      if name then S.error = "" end
      done(data)
    end
    render()
  end)
end

local function refreshPresets()
  presetCall("preset-list", nil, function(data) setPresets(data.names) end)
end

local function applyPreset()
  local name = S.presets[S.presetIndex + 1]
  if name then save("preset-apply", { name = name }) end
end

local function savePreset()
  local name = noctalia.string.trim(S.presetName or "")
  if name == "" then
    S.error = "Type a name for the preset first."
    render()
    return
  end
  for _, n in ipairs(S.presets) do
    if n == name and S.confirm ~= "replace" then
      S.confirm = "replace"
      render()
      return
    end
  end
  presetCall("preset-save", name, function(data)
    setPresets(data.names, name)
    S.presetName = ""
    -- The input is uncontrolled: a fresh key recreates it, seeding the cleared name.
    S.presetNameSeq = S.presetNameSeq + 1
  end)
end

local function deletePreset()
  local name = S.presets[S.presetIndex + 1]
  if S.confirm ~= "delete" then
    S.confirm = "delete"
    render()
    return
  end
  if name then presetCall("preset-delete", name, function(data) setPresets(data.names) end) end
end

-- ---------------------------------------------------------------- building blocks

local function card(title, rows)
  local children = { ui.label({ text = title, fontSize = 14, fontWeight = "bold" }) }
  for _, row in ipairs(rows) do table.insert(children, row) end
  return ui.column({ gap = 10, padding = 14, fill = "surface_container", radius = 12 }, children)
end

local function muted(text, props)
  props = props or {}
  props.text, props.color, props.fontSize = text, "on_surface_variant", 12
  return ui.label(props)
end

-- Noctalia ignores a label's own width; a column around it keeps the sliders aligned.
local function fixed(width, align, text)
  return ui.column({ width = width, align = align }, { muted(text) })
end

-- `key` names the draft; commit(value) runs once, when the drag ends.
local function sliderRow(key, spec, value, commit)
  local shown = whole(S.draft[key] or value)
  return ui.row({ gap = 10, align = "center", tooltip = spec.tooltip }, {
    fixed(92, "start", spec.label),
    ui.slider({ key = "slider:" .. key, min = spec.min, max = spec.max, step = 1, value = shown, flexGrow = 1,
                tooltip = spec.label,
                onChange = function(text)
                  local n = tonumber(text)
                  if n then S.draft[key] = n end
                  render()
                end,
                onDragEnd = function()
                  local v = S.draft[key]
                  S.draft[key] = nil
                  if v then commit(whole(v)) else render() end
                end }),
    fixed(52, "end", shown .. spec.unit),
  })
end

-- ---------------------------------------------------------------- sections

local function header()
  -- A stopped daemon leaves the speakers on the last colors they got.
  local text, tint = "Stopped, lights keep their last color", "on_surface_variant"
  if not S.device then
    text, tint = "Speakers not connected", "error"
  elseif S.service == "running" then
    text, tint = "Lights running", "primary"
  elseif S.service == "unknown" then
    text = "Status unknown"
  end
  local running = S.service == "running"
  return ui.row({ gap = 10, align = "center" }, {
    ui.column({ gap = 4, flexGrow = 1 }, {
      ui.label({ text = "Arena 7 Lighting", fontSize = 18, fontWeight = "bold" }),
      ui.row({ gap = 7, align = "center" }, {
        ui.box({ width = 8, height = 8, radius = 4, fill = tint }),
        muted(text),
      }),
    }),
    ui.button({ key = "service", text = running and "Stop" or "Start", controlSize = "sm",
                glyph = running and "player-stop" or "player-play",
                variant = running and "outline" or "primary",
                enabled = S.loaded and not S.serviceBusy,
                onClick = function() runService(running and "stop" or "start") end }),
  })
end

local function errorBanner()
  return ui.row({ key = "error", gap = 10, align = "center", padding = 10, radius = 10,
                  fill = "error/0.15", border = "error", borderWidth = 1 }, {
    ui.label({ text = S.error, fontSize = 12, maxLines = 4, flexGrow = 1 }),
    ui.button({ glyph = "x", variant = "ghost", controlSize = "sm", tooltip = "Dismiss",
                onClick = function() S.error = "" render() end }),
  })
end

local function quickRow()
  local shared = S.config.zones[1].style
  for _, z in ipairs(S.config.zones) do
    if z.style ~= shared then shared = nil break end
  end
  local children = { fixed(68, "start", "All zones") }
  for _, item in ipairs(QUICK) do
    local style, label = item[1], item[2]
    table.insert(children, ui.button({ key = "all:" .. style, text = label, controlSize = "sm", flexGrow = 1,
                                       variant = shared == style and "primary" or "outline",
                                       onClick = function() quickAll(style) end }))
  end
  return ui.row({ gap = 8, align = "center" }, children)
end

-- What the zone shows, as a small sign: its color where it has one, else an icon for the style.
local function zoneBadge(z)
  if z.style == "static" or z.style == "breath" then
    return ui.box({ width = 28, height = 28, radius = 8, fill = toHex(z.color),
                    border = "outline_variant", borderWidth = 1 })
  end
  local glyph = ({ ambient = "device-desktop", cycle = "refresh" })[z.style] or "power"
  return ui.row({ width = 28, height = 28, radius = 8, fill = "surface_container_highest",
                  align = "center", justify = "center" }, {
    ui.glyph({ name = glyph, size = 16, color = z.style == "off" and "on_surface_variant" or "primary" }),
  })
end

local function zoneTile(index)
  local z = S.config.zones[index + 1]
  local picked = S.zone == index
  return ui.row({ key = "zone:" .. index, gap = 10, align = "center", padding = 12, radius = 12, flexGrow = 1,
                  fill = picked and "surface_container_high" or "surface_container",
                  border = picked and "primary" or "outline_variant", borderWidth = 1,
                  tooltip = "Edit " .. ZONES[index + 1],
                  onClick = function() S.zone = index render() end }, {
    zoneBadge(z),
    ui.column({ gap = 2, flexGrow = 1 }, {
      ui.label({ text = ZONES[index + 1], fontWeight = "bold" }),
      muted(STYLE_LABELS[styleIndex(z.style) + 1]),
    }),
  })
end

-- Left speaker on the left, right speaker on the right; rear zones above the bases, as seen from the desk.
local function speakerMap()
  return ui.column({ gap = 8 }, {
    ui.row({ gap = 8 }, { zoneTile(1), zoneTile(3) }),
    ui.row({ gap = 8 }, { zoneTile(0), zoneTile(2) }),
  })
end

local function zoneEditor()
  local index = S.zone
  local z = S.config.zones[index + 1]
  local rows = {
    ui.select({ key = "style:" .. index, options = STYLE_LABELS, selectedIndex = styleIndex(z.style),
                tooltip = "Style",
                onChange = function(idx)
                  local style = STYLES[(tonumber(idx) or 0) + 1]
                  if style and style ~= z.style then writeZone(index, "style", style) end
                end }),
    muted(STYLE_HINTS[z.style] or ""),
  }
  if z.style == "static" or z.style == "breath" then
    table.insert(rows, ui.colorPicker({ key = "color:" .. index, value = toHex(z.color),
                                        onChangeEnd = function(hex)
                                          local rgb = fromHex(hex)
                                          if rgb then writeZone(index, "color", rgb) end
                                        end }))
  elseif z.style == "cycle" then
    table.insert(rows, sliderRow("hue:" .. index,
      { label = "Hue offset", min = 0, max = 359, unit = "°",
        tooltip = "Shifts this zone's colors against the other zones." },
      z.hue_offset, function(v) writeZone(index, "hue_offset", v) end))
  end
  return card(ZONES[index + 1], rows)
end

local function globalCard()
  local rows = {}
  for _, spec in ipairs(GLOBAL_SLIDERS) do
    table.insert(rows, sliderRow(spec.key, spec, S.config.global[spec.key],
                                 function(v) writeGlobal(spec.key, v) end))
  end
  if not S.childMode then
    table.insert(rows, ui.row({ gap = 10, align = "center" }, {
      ui.label({ text = "Start on login", flexGrow = 1 }),
      ui.toggle({ key = "autostart", checked = S.autostart, tooltip = "Start on login",
                  onChange = function(v) setAutostart(v == "true") end }),
    }))
  end
  return card("Global", rows)
end

local function presetsCard()
  local deleting, replacing = S.confirm == "delete", S.confirm == "replace"
  local rows = {}
  if #S.presets > 0 then
    table.insert(rows, ui.row({ key = "preset-row", gap = 8, align = "center" }, {
      ui.select({ key = "preset", options = S.presets, selectedIndex = S.presetIndex, flexGrow = 1,
                  tooltip = "Preset",
                  onChange = function(idx) S.presetIndex, S.confirm = tonumber(idx) or 0, "" render() end }),
      ui.button({ text = "Load", variant = "primary", onClick = applyPreset }),
      deleting and ui.button({ key = "preset-delete", text = "Delete?", variant = "destructive",
                               tooltip = "Click again to delete this preset", onClick = deletePreset })
        or ui.button({ key = "preset-delete", glyph = "trash", variant = "ghost",
                       tooltip = "Delete this preset", onClick = deletePreset }),
    }))
  end
  table.insert(rows, ui.row({ key = "preset-new", gap = 8, align = "center" }, {
    ui.input({ key = "preset-name:" .. S.presetNameSeq, value = S.presetName,
               placeholder = "Save the current look as…", flexGrow = 1,
               onChange = function(text)
                 S.presetName = text
                 if S.confirm ~= "" then S.confirm = "" render() end
               end,
               onSubmit = function() savePreset() end }),
    ui.button({ key = "preset-save", text = replacing and "Replace?" or "Save",
                variant = replacing and "destructive" or "outline",
                tooltip = replacing and "A preset with this name exists; click again to replace it" or nil,
                onClick = savePreset }),
  }))
  return card("Presets", rows)
end

render = function()
  local page = { header() }
  if S.error ~= "" then table.insert(page, errorBanner()) end
  if S.config then
    table.insert(page, ui.scroll({ key = "body", flexGrow = 1, gap = 12 }, {
      quickRow(), speakerMap(), zoneEditor(), globalCard(), presetsCard(),
    }))
  elseif S.loaded then
    table.insert(page, ui.row({ gap = 10, align = "center" }, {
      muted("The settings could not be loaded.", { flexGrow = 1 }),
      ui.button({ text = "Try again", variant = "primary", onClick = function() loadState() end }),
    }))
  else
    table.insert(page, muted("Loading…"))
  end
  panel.render(ui.column({ flexGrow = 1, gap = 12 }, page))
end

function onOpen(_context)
  S.loaded = false
  S.serviceBusy = false
  S.writes = 0
  S.error = ""
  S.confirm = ""
  S.draft = {}
  S.pollMs = 0
  render()
  panel.setNeedsFrameTick(true)
  -- keepError: the presets may already have reported a problem.
  loadState(true)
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
  if not S.serviceBusy then refreshStatus() end
end
