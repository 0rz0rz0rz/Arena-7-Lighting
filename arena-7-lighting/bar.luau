--!nonstrict
-- Arena 7 Lighting bar widget. Click: panel. Scroll: brightness. Right click: lights off and on again.
-- Once a second it reads two small files (the config, and the live colors that exist while the daemon runs);
-- a helper process only starts for a change.

local helper = require("./lib/helper.luau")

local PANEL = "0rz0rz0rz/arena-7-lighting:main"
local BRIGHTNESS_STEP = 10  -- the speakers know ten levels
local RETRY_TICKS = 10

local S = {
  configPath = nil,
  livePath = nil,
  configText = "",
  global = nil,     -- the config's global settings
  childMode = false, -- no systemd service: service.luau runs the daemon
  problem = nil,    -- helper.deviceProblem, as of the last answer
  running = false,
  lit = false,      -- some light is not black
  brightness = nil, -- wanted, not saved yet
  sending = false,
  busy = false,     -- an on/off change is on its way
  error = "",
  ticks = 0,
}

local shown = ""

local function refresh()
  local status
  if S.error ~= "" then
    status = S.error
  elseif not S.global then
    status = "Arena 7 Lighting"
  elseif not S.running and S.problem then
    status = S.problem == "missing" and "Speakers not connected" or "One setup step is missing: open the panel"
  elseif not S.running then
    status = "Lights not running"
  elseif S.global.lights_on == false then
    status = "Lights switched off"
  else
    status = "Brightness " .. tostring(S.brightness or S.global.brightness) .. "%"
  end
  local on = S.running and S.lit
  local look = status .. tostring(on)
  if look == shown then return end
  shown = look
  barWidget.setTooltip(status .. "\nClick: settings, scroll: brightness, right click: on/off")
  local glyph = on and "bulb" or "bulb-off"
  barWidget.render(ui.row({ gap = 6, align = "center" }, { ui.glyph({ name = glyph }) }))
end

local function readFiles()
  if not S.configPath then return end
  local text = noctalia.readFile(S.configPath) or ""
  if text ~= S.configText then
    local config = noctalia.json.decode(text)
    if type(config) == "table" and type(config.global) == "table" then
      S.configText, S.global = text, config.global
    end
  end
  local live = S.livePath and noctalia.fileExists(S.livePath) and noctalia.readFile(S.livePath) or ""
  S.running = live ~= ""
  S.lit = string.find(live, "[1-9A-F]") ~= nil
end

local function done(err)
  S.error = err and tostring(err.error or "The helper call failed.") or ""
  readFiles()
  refresh()
end

local function load()
  helper.call("state", {}, function(err, data)
    if not err then
      S.configPath = data.config_path
      S.livePath = type(data.live) == "string" and data.live or nil
      S.childMode = data.service.mode == "child"
      S.problem = helper.deviceProblem(data.device)
    end
    done(err)
  end)
end

function update()
  S.ticks = S.ticks + 1
  if not S.configPath and S.ticks % RETRY_TICKS == 0 then load() end
  readFiles()
  refresh()
end

-- One save at a time; what was scrolled meanwhile goes out with the next one.
local function sendBrightness()
  local value = S.brightness
  S.sending = true
  helper.call("set-global", { brightness = value }, function(err)
    S.sending = false
    if not err and S.brightness ~= value then return sendBrightness() end
    S.brightness = nil
    done(err)
  end)
end

function onScroll(axis, steps)
  if axis ~= "vertical" or not S.running or not S.global or S.global.lights_on == false then return end
  local before = S.brightness or tonumber(S.global.brightness) or 0
  -- Up is negative. Not down to 0: that is what the right click is for.
  local level = math.floor(before / BRIGHTNESS_STEP + 0.5) - math.floor(tonumber(steps) or 0)
  local value = math.max(BRIGHTNESS_STEP, math.min(100, level * BRIGHTNESS_STEP))
  if value == before then return end
  S.brightness = value
  refresh()
  if not S.sending then sendBrightness() end
end

function onRightClick()
  if S.busy or not S.global then return end
  S.busy = true
  local running = S.running
  helper.call("set-global", { lights_on = not running or S.global.lights_on == false }, function(err)
    if err or running then
      S.busy = false
      return done(err)
    end
    helper.startLights(S.childMode, false, function(startErr, data)
      S.busy = false
      S.problem = not startErr and helper.deviceProblem(data.device) or nil
      if not startErr and data.success == false then
        startErr = { error = "The lights did not start: " .. tostring(data.message) }
      end
      done(startErr)
    end)
  end)
end

function onClick()
  noctalia.togglePanel(PANEL)
end

function onExit()
  helper.generation = helper.generation + 1
end

refresh()
load()
