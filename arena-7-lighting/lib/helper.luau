--!nonstrict
-- Runs arena_helper.py with JSON request/response files (helper output and argv are size-limited).
-- Contract (Step 1): the .res.json file is ALWAYS written, even on error ({"ok": false, "error": ...}),
-- and the exit code is 1 on error. Stdout carries only {"ok", "command"} — never the message — so the
-- reply is read from the file regardless of exit code. A missing file means the helper never ran
-- (timeout, no python3, crash before writing); then the stderr tail is the best error we have.
local M = {}

local counter = 0
M.generation = 0

local function fail(cb, message, code)
  cb({ error = message, code = code or "error" }, nil)
end

local function cleanup(...)
  for _, path in ipairs({ ... }) do
    if path and noctalia.fileExists(path) then noctalia.removeFile(path) end
  end
end

-- Calls cb(err, data); err is { error = text, code = text } or nil. data is the decoded response
-- (with ok/command stripped of nothing — data.ok is true on success). Callbacks from a previous panel
-- session are dropped unless opts.always is set (used to report saves that finish after closing).
local WRITE_COMMANDS = { ["set-zone"] = true, ["set-global"] = true, ["quick-all"] = true,
                         ["preset-save"] = true, ["preset-delete"] = true, ["preset-apply"] = true,
                         ["favorite-color"] = true,
                         service = true }
local WRITE_TIMEOUT = 60000
local READ_TIMEOUT = 20000
-- Request files carry the start time too: after a script reload the counter starts again while a helper of the
-- previous run may still be using its files.
local runId = string.format("%d", math.floor(noctalia.nowMs and noctalia.nowMs() or os.time()))

function M.call(command, request, cb, opts)
  opts = opts or {}
  if opts.timeout == nil then
    opts.timeout = WRITE_COMMANDS[command] and WRITE_TIMEOUT or READ_TIMEOUT
  end
  local pluginDir = noctalia.pluginDir()
  local dataDir, dirError = noctalia.pluginDataDir()
  if not pluginDir or not dataDir then
    fail(cb, "Could not locate the plugin directories: " .. tostring(dirError or "unknown error"))
    return false
  end
  local runDir = dataDir .. "/run"
  local made, mkdirError = noctalia.mkdirAll(runDir)
  if not made then
    fail(cb, "Could not create " .. runDir .. ": " .. tostring(mkdirError))
    return false
  end
  counter = counter + 1
  local base = runDir .. "/" .. command .. "-" .. runId .. "-" .. tostring(counter)
  local requestPath, responsePath = base .. ".req.json", base .. ".res.json"
  local encoded, encodeError = noctalia.json.encode(request or {})
  if not encoded then
    fail(cb, "Could not encode the request: " .. tostring(encodeError))
    return false
  end
  local written, writeError = noctalia.writeFile(requestPath, encoded)
  if not written then
    fail(cb, "Could not write the request: " .. tostring(writeError))
    return false
  end
  local generation = M.generation
  -- Bytecode goes to the data dir (not the plugin folder), saving the recompile on every call.
  local argv = { "python3", "-Xpycache_prefix=" .. dataDir .. "/pycache", pluginDir .. "/arena_helper.py", command,
                 "--request", requestPath, "--response", responsePath }
  -- Noctalia limits running commands to 8; a refusal from runAsync means that limit was hit.
  local accepted = noctalia.runAsync(argv, function(result)
    local stale = generation ~= M.generation and not opts.always
    local function finish(err, data)
      cleanup(requestPath, responsePath)
      if not stale then cb(err, data) end
    end
    if result.timedOut then
      finish({ error = "The helper timed out.", code = "timeout" })
      return
    end
    local queued = noctalia.readFileAsync(responsePath, function(contents, readError)
      if not contents then
        -- The file is missing: the helper died before writing (a traceback is long; its last line names the error).
        local stderr = result.stderr or ""
        local detail = string.match(stderr, "([^\n]+)%s*$") or ("exit status " .. tostring(result.exitCode))
        if result.exitCode == 127 or string.find(stderr, "No such file", 1, true) then
          finish({ error = "python3 was not found. Install Python 3.", code = "missing_python" })
        else
          finish({ error = "The helper did not reply: " .. detail, code = "no_response" })
        end
        return
      end
      local data, decodeError = noctalia.json.decode(contents)
      if data == nil then
        finish({ error = "The helper's reply is not valid JSON: " .. tostring(decodeError) })
        return
      end
      if data.ok == false then
        finish({ error = tostring(data.error or "Unknown helper error"), code = data.code or "error" }, nil)
        return
      end
      finish(nil, data)
    end)
    if not queued then finish({ error = "Too many files are being read; try again." }) end
  end, opts.timeout)
  if not accepted then
    cleanup(requestPath)
    fail(cb, "Noctalia did not start the helper (too many requests running); try again in a moment.")
    return false
  end
  return true
end

-- Starts the lights and calls cb(err, data) once they run. childMode: no systemd service, so in Noctalia
-- service.luau runs the daemon (the app does that itself).
function M.startLights(childMode, isApp, cb)
  if isApp or not childMode then return M.call("service", { action = "start" }, cb) end
  noctalia.state.set("wanted", (noctalia.state.get("wanted") or 0) + 1)
  return M.call("service", { action = "started" }, cb)
end

function M.stopLights(childMode, isApp, cb)
  if childMode and not isApp then noctalia.state.set("wanted", false) end
  return M.call("service", { action = "stop" }, cb)
end

-- What keeps the speakers from being used, or nil.
function M.deviceProblem(device)
  if type(device) ~= "table" then return nil end
  if device.present == false then return "missing" end
  if device.writable == false then return "permission" end
  return nil
end

return M