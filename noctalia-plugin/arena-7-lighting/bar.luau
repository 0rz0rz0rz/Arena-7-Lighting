--!nonstrict
-- Arena 7 Lighting bar widget: a stateless glyph for now (Step 3 may add live state via noctalia.state).
-- API: barWidget.render(tree), barWidget.setTooltip(text), noctalia.togglePanel(id).

local function refresh()
  barWidget.setTooltip("Open Arena 7 Lighting")
  barWidget.render(ui.row({ gap = 6, align = "center" }, { ui.glyph({ name = "lightbulb" }) }))
end

function update()
  refresh()
end

function onClick()
  noctalia.togglePanel("0rz0rz0rz/arena-7-lighting:main")
end

function onExit()
end

refresh()