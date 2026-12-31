--!nonstrict
-- Arena 7 Lighting panel: the one UI of the Noctalia plugin and the standalone app (arena-7-lighting-app/host).
-- Every action goes through lib/helper.luau (arena_helper.py); the daemon (ambient.py) renders the lights.
-- Layout: status, "all zones" row, a drawing of the speakers to pick a zone on, an editor for that zone
-- that only shows the controls its style uses, then global settings and presets.
-- Sliders commit on onDragEnd, not onChange: the host also fires onChange as an echo when a render moves one.
-- Runs on Noctalia's Luau and the app's Lua 5.4: no Luau-only syntax here.

local isApp = type(APP) == "table" and APP.isApp == true  -- a global only the app defines (host/runtime.py)
local helper = require("./lib/helper.luau")
local speakers = require("./lib/speakers.luau")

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
local LIVE_POLL_MS = 100
local GLOBAL_SLIDERS = {
  { key = "brightness", label = "Brightness", min = 0, max = 100, unit = "%" },
  { key = "fps", label = "Update rate", min = 1, max = 30, unit = " fps",
    tooltip = "Screen captures per second in Ambient. Lower uses less CPU." },
  -- The config calls it "smoothness", but higher has always meant faster changes.
  { key = "smoothness", label = "Color speed", min = 0, max = 100, unit = "%",
    tooltip = "How fast Ambient follows the screen. Lower is calmer." },
  { key = "vividness", label = "Vividness", min = 0, max = 100, unit = "%",
    tooltip = "Makes Ambient more colorful and gives small colorful areas more say. 0 shows the plain screen color." },
}

local S = {
  loaded = false,
  config = nil,         -- latest v2 config from the helper
  service = "unknown",  -- daemon: running | stopped | unknown
  serviceBusy = false,  -- a start/stop is on its way
  childMode = false,    -- no systemd service: the app or service.luau runs the daemon
  autostart = false,    -- what systemd does at login
  problem = nil,        -- helper.deviceProblem: "missing" | "permission" | nil
  zone = 0,             -- picked zone, 0-based like the config
  writes = 0,           -- saves without an answer yet
  changes = 0,          -- counts edits, to tell answers from before the last one
  presets = {},         -- sorted preset names
  presetIndex = 0,      -- 0-based selection
  presetName = "",      -- seeds the uncontrolled name input
  confirm = "",         -- preset action waiting for its second click: "delete" | "replace" | ""
  presetNameSeq = 0,    -- bump to recreate the input (clears it after a save)
  favorites = {},       -- "#RRGGBB" list, colors the user keeps
  recent = {},          -- the same, colors used last
  livePath = nil,       -- file with the colors on the speakers right now
  liveText = "",        -- its content, "" while the lights are not running
  live = {},            -- the colors in it, one per zone
  liveMs = 0,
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
  if type(device) == "table" then S.problem = helper.deviceProblem(device) end
end

local function applyColors(colors)
  if type(colors) ~= "table" then return end
  S.favorites, S.recent = colors.favorites or {}, colors.recent or {}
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
      applyColors(data.colors)
      S.livePath = type(data.live) == "string" and data.live or nil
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
    local before, problem = S.service, S.problem
    applyService(data)
    applyDevice(data.device)
    -- Changed elsewhere (the other window, an editor), and nothing is being edited here.
    local moved = changes == S.changes and S.writes == 0 and next(S.draft) == nil
      and isConfig(data.config) and not sameConfig(data.config, S.config)
    if moved then S.config = data.config end
    if moved or S.service ~= before or S.problem ~= problem then render() end
  end)
end

-- Reads what is on the speakers now; true when that changed.
local function refreshLive()
  local text = S.livePath and S.service == "running" and noctalia.readFile(S.livePath) or ""
  if text == S.liveText then return false end
  local live = {}
  for hex in string.gmatch(text, "#%x%x%x%x%x%x") do table.insert(live, hex) end
  S.liveText, S.live = text, #live == #ZONES and live or {}
  return true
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
      applyColors(data.colors)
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

-- For actions that do not change the config.
local function act(command, request)
  helper.call(command, request, function(err, data)
    if err then
      setError(err)
    else
      S.error = ""
      applyColors(data.colors)
    end
    render()
  end)
end

local function setAutostart(on)
  S.autostart = on
  save("set-global", { autostart = on })
end

local function runService(action)
  S.serviceBusy = true
  render()
  local run = action == "start" and helper.startLights or helper.stopLights
  run(S.childMode, isApp, function(err, data)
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

local function card(title, rows, action)
  local heading = ui.label({ text = title, fontSize = 14, fontWeight = "bold", flexGrow = action and 1 or nil })
  local children = { action and ui.row({ gap = 8, align = "center" }, { heading, action }) or heading }
  for _, row in ipairs(rows) do table.insert(children, row) end
  return ui.column({ gap = 10, padding = 14, fill = "surface_container", radius = 12 }, children)
end

local function muted(text, props)
  props = props or {}
  props.text, props.color, props.fontSize = text, "on_surface_variant", 12
  return ui.label(props)
end

-- Name of a slider, select or toggle for the app's screen reader. Noctalia has no such prop there and logs a warning
-- on every redraw.
local function named(text)
  return isApp and text or nil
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
                tooltip = named(spec.label),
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

local function toggleRow(key, label, checked, onChange)
  return ui.row({ gap = 10, align = "center" }, {
    ui.label({ text = label, flexGrow = 1 }),
    ui.toggle({ key = key, checked = checked, tooltip = named(label), onChange = function(v) onChange(v == "true") end }),
  })
end

-- ---------------------------------------------------------------- sections

local function header()
  -- A stopped daemon leaves the speakers on the last colors they got.
  local text, tint = "Stopped, lights keep their last color", "on_surface_variant"
  if S.problem then
    text, tint = S.problem == "missing" and "Speakers not connected" or "No access to the speakers", "error"
  elseif S.service == "running" and S.config and S.config.global.lights_on == false then
    text = "Lights switched off"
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
    not isApp and ui.button({ key = "settings", glyph = "settings", variant = "ghost", controlSize = "sm", tooltip = "Plugin settings",
                              onClick = function() noctalia.openSettings() end }) or nil,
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

-- First run without the udev rule. In Noctalia the button copies the command that installs the plugin's copy.
local function permissionBanner()
  local children = {
    ui.label({ text = "Linux does not let you control the speakers yet. "
                 .. (isApp and "Install the udev rule from the README." or "Run the setup command in a terminal once."),
               fontSize = 12, maxLines = 3, flexGrow = 1 }),
  }
  if not isApp then
    local rule = "70-arena-7-lighting.rules"
    local source = "'" .. string.gsub(noctalia.pluginDir() .. "/" .. rule, "'", "'\\''") .. "'"
    table.insert(children, ui.button({ key = "copy-setup", text = "Copy command", variant = "primary", controlSize = "sm",
      onClick = function()
        noctalia.copyToClipboard("sudo install -m 644 " .. source .. " /etc/udev/rules.d/" .. rule
          .. " && sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw")
      end }))
  end
  return ui.row({ key = "permission", gap = 10, align = "center", padding = 10, radius = 10,
                  fill = "surface_container_high" }, children)
end

-- The bar icon's right click switches the lights off; without this nothing here would seem to work.
local function switchedOffBanner()
  return ui.row({ key = "switched-off", gap = 10, align = "center", padding = 10, radius = 10,
                  fill = "surface_container_high" }, {
    ui.label({ text = "The lights are switched off.", fontSize = 12, flexGrow = 1 }),
    ui.button({ key = "lights-on", text = "Turn on", variant = "primary", controlSize = "sm",
                onClick = function() writeGlobal("lights_on", true) end }),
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

-- One light of one speaker: its part of the drawing and, on the outer side, its name and style.
local function zonePart(index)
  local z = S.config.zones[index + 1]
  local rear = index % 2 == 1
  local brightness = whole(S.config.global.brightness)
  -- What the speaker shows right now; while the lights are not running, what this style looks like.
  local live = S.live[index + 1]
  local own = (z.style == "static" or z.style == "breath") and toHex(z.color) or "#000000"
  local picture = speakers.picture(index, not live and speakers.gradient(z.style, whole(z.hue_offset), brightness) or nil,
                                   S.zone == index)
  -- Fixed light text: the stage behind it is dark in every theme.
  local children = { ui.column({ gap = 1, align = "center" }, {
    ui.label({ text = ZONES[index + 1], fontWeight = "bold", color = S.zone == index and "#ffffff" or "#c3c9d0" }),
    ui.label({ text = STYLE_LABELS[styleIndex(z.style) + 1], fontSize = 12, color = "#929aa4" }),
  }) }
  if picture then
    local height = rear and speakers.rearHeight or speakers.baseHeight
    -- The border hides the light at the picture's soft outer edge (Noctalia; the app's CSS leaves it out).
    table.insert(children, rear and 2 or 1,
      ui.column({ key = "light:" .. index, gap = 0, width = speakers.width, height = height,
                  fill = speakers.light(live or own, brightness), border = speakers.stage, borderWidth = 1 }, {
        ui.image({ path = picture, fit = "contain", width = speakers.width, height = height }),
      }))
  end
  return ui.column({ key = "zone:" .. index, gap = 0, align = "center", tooltip = "Edit " .. ZONES[index + 1],
                     onClick = function() S.zone = index render() end }, children)
end

-- Left speaker on the left, right speaker on the right, as seen from the desk.
local function speakerMap()
  return ui.row({ key = "speakers", gap = 8, padding = 12, radius = 12, justify = "center", fill = speakers.stage }, {
    ui.column({ gap = 0 }, { zonePart(1), zonePart(0) }),
    ui.column({ gap = 0 }, { zonePart(3), zonePart(2) }),
  })
end

local function zoneEditor()
  local index = S.zone
  local z = S.config.zones[index + 1]
  local rows = {
    ui.select({ key = "style:" .. index, options = STYLE_LABELS, selectedIndex = styleIndex(z.style),
                tooltip = named("Style"),
                onChange = function(idx)
                  local style = STYLES[(tonumber(idx) or 0) + 1]
                  if style and style ~= z.style then writeZone(index, "style", style) end
                end }),
    muted(STYLE_HINTS[z.style] or ""),
  }
  if z.style == "static" or z.style == "breath" then
    local current, swatches, favorite = toHex(z.color), {}, false
    for _, hex in ipairs(S.favorites) do
      table.insert(swatches, hex)
      if hex == current then favorite = true end
    end
    for _, hex in ipairs(S.recent) do
      local known = false
      for _, other in ipairs(S.favorites) do known = known or other == hex end
      if not known then table.insert(swatches, hex) end
    end
    table.insert(rows, ui.colorPicker({ key = "color:" .. index, value = current, swatches = swatches,
                                        onChangeEnd = function(hex)
                                          local rgb = fromHex(hex)
                                          if rgb then writeZone(index, "color", rgb) end
                                        end }))
    table.insert(rows, ui.row({ gap = 10, align = "center" }, {
      muted("Favorites first, then recent colors", { flexGrow = 1 }),
      ui.button({ key = "favorite", controlSize = "sm", variant = "outline",
                  glyph = favorite and "star-filled" or "star",
                  text = favorite and "Remove" or "Keep",
                  tooltip = favorite and "Remove this color from the favorites" or "Keep this color as a favorite",
                  onClick = function() act("favorite-color", { color = current, on = not favorite }) end }),
    }))
  elseif z.style == "cycle" then
    table.insert(rows, sliderRow("hue:" .. index,
      { label = "Hue offset", min = 0, max = 359, unit = "°",
        tooltip = "Shifts this zone's colors against the other zones." },
      z.hue_offset, function(v) writeZone(index, "hue_offset", v) end))
  end
  local running = S.service == "running"
  return card(ZONES[index + 1], rows,
    ui.button({ key = "identify", text = "Identify", controlSize = "sm", variant = "outline",
                glyph = "bulb",
                enabled = running and not S.problem,
                tooltip = running and "Blink this light on the speaker" or "Start the lights to use this",
                onClick = function() act("identify", { zone = index }) end }))
end

local function globalCard()
  local rows = {}
  for _, spec in ipairs(GLOBAL_SLIDERS) do
    table.insert(rows, sliderRow(spec.key, spec, S.config.global[spec.key],
                                 function(v) writeGlobal(spec.key, v) end))
  end
  table.insert(rows, toggleRow("fade_on_lock", "Fade out when locked or asleep", S.config.global.fade_on_lock ~= false,
                               function(on) writeGlobal("fade_on_lock", on) end))
  if not (S.childMode and isApp) then  -- nothing starts the AppImage at login
    table.insert(rows, toggleRow("autostart", S.childMode and "Start with Noctalia" or "Start on login",
                                 S.autostart, setAutostart))
  end
  return card("Global", rows)
end

local function presetsCard()
  local deleting, replacing = S.confirm == "delete", S.confirm == "replace"
  local rows = {}
  if #S.presets > 0 then
    table.insert(rows, ui.row({ key = "preset-row", gap = 8, align = "center" }, {
      ui.select({ key = "preset", options = S.presets, selectedIndex = S.presetIndex, flexGrow = 1,
                  tooltip = named("Preset"),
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
  refreshLive()
  local page = { header() }
  if S.error ~= "" then table.insert(page, errorBanner()) end
  if S.problem == "permission" then table.insert(page, permissionBanner()) end
  if S.config and S.config.global.lights_on == false then table.insert(page, switchedOffBanner()) end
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
  local ms = tonumber(deltaMs) or 0
  S.pollMs, S.liveMs = S.pollMs + ms, S.liveMs + ms
  if S.liveMs >= LIVE_POLL_MS then
    S.liveMs = 0
    if S.loaded and refreshLive() then render() end
  end
  if S.pollMs < STATUS_POLL_MS or not S.loaded then return end
  S.pollMs = 0
  if not S.serviceBusy then refreshStatus() end
end
