// Color palette picked in Settings, General, kept per browser. Runs in <head> so the page paints in it
// from the start. Harbor is the default and needs no attribute; Graphite sets data-palette="graphite".
(function () {
  try {
    if (localStorage.getItem("leobot-palette") === "graphite") document.documentElement.dataset.palette = "graphite";
  } catch (e) { /* storage blocked: the default palette stays */ }
})();
