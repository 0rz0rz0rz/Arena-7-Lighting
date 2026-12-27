--!nonstrict
-- Draws the two speakers as SVG files, lit like the real ones: a glow behind the body (rear zone) and a light
-- strip in the foot (base zone). The lights are holes in the picture: the color of the container behind it shines
-- through, so a color can change many times a second without a new file. Only gradients are drawn into the file.
-- Each speaker is two pictures that meet without a gap, so each zone is its own click target.
-- Runs on Noctalia's Luau and the app's Lua 5.4: no Luau-only syntax here.
local M = {}

-- Drawing units; the pictures are shown at SCALE.
local LEFT, WIDTH, SPLIT, HEIGHT = -15, 220, 205, 260
local SCALE = 0.8
M.width, M.rearHeight, M.baseHeight = WIDTH * SCALE, SPLIT * SCALE, (HEIGHT - SPLIT) * SCALE
-- The pictures are drawn for this background, in light themes too.
M.stage = "#12161b"

local BODY = "M29 104 C29 60 58 30 95 30 C132 30 161 60 161 104 L161 130 C161 176 132 206 95 206 "
  .. "C58 206 29 176 29 130 Z"
local HALO = "M27 124 L27 104 C27 58 57 28 95 28 C133 28 163 58 163 104 L163 124"
-- Ambient's colors depend on the screen; this pair only stands for "several, soft ones".
local AMBIENT = { "#2fa39a", "#4a6fd0" }

local DEFS = [[
<radialGradient id="body" cx=".38" cy=".25" r=".9"><stop offset="0" stop-color="#4b5057"/>
<stop offset=".45" stop-color="#2b2f34"/><stop offset="1" stop-color="#131518"/></radialGradient>
<linearGradient id="ring" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6b7178"/>
<stop offset=".5" stop-color="#3a3e43"/><stop offset="1" stop-color="#54595f"/></linearGradient>
<radialGradient id="cone" cx=".5" cy=".42" r=".6"><stop offset="0" stop-color="#17191c"/>
<stop offset=".7" stop-color="#2d3035"/><stop offset="1" stop-color="#0c0d0f"/></radialGradient>
<radialGradient id="cap" cx=".36" cy=".3" r=".8"><stop offset="0" stop-color="#666c73"/>
<stop offset=".5" stop-color="#2c2f33"/><stop offset="1" stop-color="#111315"/></radialGradient>
<linearGradient id="metal" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#17191c"/>
<stop offset=".4" stop-color="#565b62"/><stop offset="1" stop-color="#17191c"/></linearGradient>
<filter id="wide" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="9"/></filter>
<filter id="soft" x="-50%" y="-300%" width="200%" height="700%"><feGaussianBlur stdDeviation="4"/></filter>
]]

local REAR = [[
<path d="%s" fill="url(#body)" stroke="#5c6269" stroke-opacity=".55"/>
<path d="M67 62 C70 44 120 44 123 62 L128 100 L62 100 Z" fill="#0b0c0e"/>
<circle cx="95" cy="76" r="15" fill="#1d2023"/><circle cx="95" cy="76" r="12" fill="url(#cap)"/>
<circle cx="95" cy="142" r="51" fill="url(#ring)"/><circle cx="95" cy="142" r="44" fill="#0d0e10"/>
<circle cx="95" cy="142" r="40" fill="url(#cone)" stroke="#3d4146"/>
<circle cx="95" cy="142" r="17" fill="url(#cap)" stroke="#0a0b0c"/>
]]

local NECK = '<rect x="82" y="203" width="26" height="24" fill="url(#metal)"/>'
local KNOB = '<rect x="127" y="213" width="17" height="13" rx="2.5" fill="url(#metal)" stroke="#6b7178" stroke-width=".7"/>'
local FOOT = '<rect x="33" y="225" width="124" height="17" rx="6" fill="#1b1e22" stroke="#4a4f55" stroke-width=".8"/>'

local function outline(shape, picked)
  return string.format('<%s fill="none" stroke="#fff" stroke-width="%s" stroke-dasharray="4 3.5" stroke-opacity="%s"/>',
    shape, picked and "1.6" or "1.1", picked and ".95" or ".2")
end

-- The background with holes where the light comes through (black = open).
local function backdrop(holes, art)
  return string.format('<mask id="holes" maskUnits="userSpaceOnUse" x="%d" y="0" width="%d" height="%d">'
    .. '<rect x="%d" width="%d" height="%d" fill="#fff"/>%s</mask><g mask="url(#holes)">'
    .. '<rect x="%d" width="%d" height="%d" fill="%s"/>%s</g>',
    LEFT, WIDTH, HEIGHT, LEFT, WIDTH, HEIGHT, holes, LEFT, WIDTH, HEIGHT, M.stage, art)
end

-- colors: nil to let the container's color through, or a list for a gradient of its own.
function M.svg(part, right, colors, picked)
  local top, height, body = 0, SPLIT, nil
  if part == "rear" then
    body = backdrop(string.format('<g fill="none" stroke="#000" stroke-linecap="round">'
      .. '<path d="%s" stroke-width="30" filter="url(#wide)"/><path d="%s" stroke-width="9" filter="url(#soft)"/></g>',
      HALO, HALO), "") .. string.format(REAR, BODY) .. outline('path d="M7 126 A88 118 0 0 1 183 126 Z"', picked)
  else
    top, height = SPLIT, HEIGHT - SPLIT
    body = backdrop('<rect x="35" y="228" width="120" height="13" rx="6" filter="url(#soft)"/>'
      .. '<rect x="41" y="233" width="108" height="3.4" rx="1.7"/>', NECK .. (right and KNOB or "") .. FOOT)
      .. outline('rect x="22" y="209" width="146" height="44" rx="3"', picked)
  end
  local light, stops = "", {}
  if colors then
    for i, color in ipairs(colors) do
      table.insert(stops, string.format('<stop offset="%.2f" stop-color="%s"/>', (i - 1) / (#colors - 1), color))
    end
    light = '<linearGradient id="light" gradientUnits="userSpaceOnUse" x1="25" y1="0" x2="165" y2="0">'
      .. table.concat(stops) .. string.format('</linearGradient><rect x="%d" width="%d" height="%d" fill="url(#light)"/>',
      LEFT, WIDTH, HEIGHT)
  end
  -- Twice the shown size, so it stays sharp on scaled screens.
  return string.format('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="%d %s %d %s"><defs>%s</defs>%s%s</svg>',
    WIDTH * SCALE * 2, height * SCALE * 2, LEFT, tostring(top), WIDTH, tostring(height), DEFS, light, body)
end

local function channels(hex)
  local r, g, b = string.match(hex, "#(%x%x)(%x%x)(%x%x)")
  return { tonumber(r, 16), tonumber(g, 16), tonumber(b, 16) }
end

-- The color to put behind a picture: `hex` as light on the dark stage. A dim light is a weaker glow, not a darker
-- paint, and is shown brighter than its numbers: a lamp at 5 % is easy to see, a pixel at 5 % is not.
function M.light(hex, brightness)
  local color, stage = channels(hex), channels(M.stage)
  local top = math.max(color[1], color[2], color[3])
  if top == 0 or brightness <= 0 then return M.stage end
  local alpha = (top / 255) ^ 0.6 * (0.4 + 0.6 * brightness / 100)
  local mixed = {}
  for i = 1, 3 do
    mixed[i] = math.floor(stage[i] + (color[i] * 255 / top - stage[i]) * alpha + 0.5)
  end
  return string.format("#%02x%02x%02x", mixed[1], mixed[2], mixed[3])
end

local function hueColor(hue)
  local function channel(shift)
    local k = (shift + hue / 60) % 6
    return math.floor(255 * (1 - 0.85 * math.max(0, math.min(k, 4 - k, 1))) + 0.5)
  end
  return string.format("#%02x%02x%02x", channel(5), channel(3), channel(1))
end

-- Gradient for the styles that have no single color, dimmed to the brightness; nil for the others.
function M.gradient(style, hueOffset, brightness)
  local colors = {}
  if style == "ambient" then
    for _, color in ipairs(AMBIENT) do table.insert(colors, M.light(color, brightness)) end
  elseif style == "cycle" then
    for i = 0, 5 do table.insert(colors, M.light(hueColor((hueOffset + i * 60) % 360), brightness)) end
  else
    return nil
  end
  return colors
end

local shown = {}  -- zone -> { path, the one before }
local listed = false

-- The files of the last session are named in a list, so they do not pile up.
local function clearOld(dir)
  local old = noctalia.fileExists(dir .. "/speakers.txt") and noctalia.readFile(dir .. "/speakers.txt") or ""
  for name in string.gmatch(old, "[^\n]+") do
    if string.match(name, "^speaker[%w-]+%.svg$") and noctalia.fileExists(dir .. "/" .. name) then
      noctalia.removeFile(dir .. "/" .. name)
    end
  end
end

local function writeList(dir)
  local names = {}
  for _, paths in pairs(shown) do
    for _, path in pairs(paths) do table.insert(names, string.match(path, "[^/]+$")) end
  end
  noctalia.writeFile(dir .. "/speakers.txt", table.concat(names, "\n"))
end

-- Path of the picture of zone 0..3 (left base, left rear, right base, right rear), or nil when it cannot be written.
function M.picture(zone, colors, picked)
  local dataDir = noctalia.pluginDataDir()
  if not dataDir then return nil end
  local dir = dataDir .. "/run"
  -- The look is in the name: a changed picture must be a new path to be loaded again.
  local look = colors and string.gsub(table.concat(colors, ""), "#", "") or "open"
  local path = string.format("%s/speaker2-%d-%s%s.svg", dir, zone, look, picked and "-picked" or "")
  local last = shown[zone]
  if last and last[1] == path then return path end
  if not noctalia.mkdirAll(dir) then return nil end
  if not listed then clearOld(dir) listed = true end
  if not noctalia.writeFile(path, M.svg(zone % 2 == 1 and "rear" or "base", zone >= 2, colors, picked)) then return nil end
  -- Keep the previous picture for a moment, it may still be on screen; the one before it can go.
  if last and last[2] and last[2] ~= path then noctalia.removeFile(last[2]) end
  shown[zone] = { path, last and last[1] or nil }
  writeList(dir)
  return path
end

return M
