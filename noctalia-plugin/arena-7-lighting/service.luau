--!nonstrict
-- Runs the lighting daemon for people who did not install its systemd service: as a stream, which Noctalia ends
-- when the plugin is disabled, updated or removed. When Noctalia itself ends, the daemon notices and stops too.
-- With the systemd service installed this entry does nothing.
-- The panel and the bar ask for a start through the state key "wanted" (helper.startLights).

local helper = require("./lib/helper.luau")

local function quote(text)
  return "'" .. string.gsub(text, "'", "'\\''") .. "'"
end

local function start()
  local dataDir = noctalia.pluginDataDir()
  local cache = dataDir and " -X" .. quote("pycache_prefix=" .. dataDir .. "/pycache") or ""
  local command = "exec python3" .. cache .. " " .. quote(noctalia.pluginDir() .. "/arena_helper.py") .. " daemon 2>&1"
  if not noctalia.runStream(command, function(line) noctalia.log("lights: " .. line) end) then
    noctalia.log("lights: Noctalia did not start the daemon")
  end
end

noctalia.state.watch("wanted", function(wanted)
  if wanted then start() end
end)

-- "wanted" outlives a reload of this script: what the user chose last wins over the setting.
local wanted = noctalia.state.get("wanted")
if wanted then
  start()
elseif wanted == nil then
  helper.call("state", {}, function(err, data)
    if err then
      noctalia.log("lights: " .. tostring(err.error))
    elseif data.service.mode == "child" and data.config.global.autostart == true
      and noctalia.state.get("wanted") == nil then
      start()
    end
  end)
end

function onExit()
  helper.generation = helper.generation + 1
end
