// Color palettes, picked in Settings, General and kept per browser. Runs in <head> so the page paints in the
// saved palette from the start. The first one is the default: it lives in ui-tokens.css and needs no attribute.
// Every other palette is a set of blocks in palettes.css under :root[data-palette="<id>"] (docs/palettes.md).
var LEOBOT_PALETTES = [
  ["harbor", "Harbor (navy and sand)"],
  ["graphite", "Graphite (graphite and indigo)"],
  ["grove", "Grove (moss and cream)"],
  ["clay", "Clay (terracotta and stone)"],
  ["glass", "Glass (frosted, black and white)"],
];

function leobotPalette() {
  try {
    var saved = localStorage.getItem("leobot-palette");
    for (var i = 1; i < LEOBOT_PALETTES.length; i++) if (LEOBOT_PALETTES[i][0] === saved) return saved;
  } catch (e) { /* storage blocked: the default palette */ }
  return LEOBOT_PALETTES[0][0];
}

function leobotApplyPalette(id, save) {
  var root = document.documentElement, isDefault = id === LEOBOT_PALETTES[0][0];
  if (isDefault) delete root.dataset.palette; else root.dataset.palette = id;
  if (!save) return;
  try {
    if (isDefault) localStorage.removeItem("leobot-palette"); else localStorage.setItem("leobot-palette", id);
  } catch (e) { /* storage blocked: applies for this visit only */ }
}

leobotApplyPalette(leobotPalette(), false);
