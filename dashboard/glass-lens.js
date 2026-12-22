/* Glass palette only: a lens that really bends light over the picked option of one-choice groups
   (segmented toggles and filter chip rows).

   How: every group gets an aria-hidden copy of itself with every option drawn as picked. An SVG
   filter, referenced from CSS `filter`, shows that copy only inside a rounded lens resting on the
   real picked option, bent at the rim by a displacement map and lit along its edge. The real
   buttons stay underneath and keep clicks, focus and screen readers. When the pick changes the
   lens springs to the new option and bends the labels it crosses.

   Rules that keep every engine drawing (see docs/palettes.md):
   - primitives in objectBoundingBox units (WebKit draws the element blank otherwise)
   - sRGB filter colors (in linearRGB, 128 no longer means "no bend")
   - per-engine displacement scale, plus a squeeze of the map in WebKit
   - a new filter id after every change, and maps decoded before use (WebKit caches by id)
*/
(function () {
  "use strict";

  const NEUTRAL = 128;

  // ── pure helpers (also run under node by the tests) ────────────────────────────────────────

  // Lens bend across the curved rim, from the rim (s = 0) to where the flat top starts (s = 1):
  // surface height h(s) = (1 - (1-s)^k)^(1/k); a vertical ray through a surface tilted by θ
  // leaves sideways by tan(θ - asin(sin θ / ior)). Normalized to a peak of 1.
  const profileCache = new Map();
  function rimProfile(curvature, ior) {
    const key = curvature + ":" + ior;
    if (profileCache.has(key)) return profileCache.get(key);
    const N = 256, k = curvature, out = new Float32Array(N);
    const height = (s) => Math.pow(1 - Math.pow(1 - s, k), 1 / k);
    let peak = 0;
    for (let i = 0; i < N; i++) {
      const s = (i + 0.5) / N, ds = 0.5 / N;
      const slope = (height(Math.min(1, s + ds)) - height(Math.max(0, s - ds))) / (2 * ds);
      const tilt = Math.atan(slope);
      const bent = Math.asin(Math.sin(tilt) / ior);
      out[i] = Math.tan(tilt - bent);
      peak = Math.max(peak, out[i]);
    }
    for (let i = 0; i < N; i++) out[i] = peak ? out[i] / peak : 0;
    profileCache.set(key, out);
    return out;
  }

  // The map for one lens shape, as RGBA bytes: R/G = horizontal/vertical bend around 128,
  // B = rim light around 128, A = how much of the pixel lies inside the lens.
  function lensMap(o, scale) {
    const width = o.width, height = o.height;
    const radius = Math.max(0, Math.min(o.radius, width / 2, height / 2));
    const bezel = o.bezel == null ? 0.6 : o.bezel;
    const curvature = o.curvature || 3;
    const ior = o.ior || 1.5;
    const specular = o.specular == null ? 0.6 : o.specular;
    const specularWidth = o.specularWidth || 1.5;
    const light = ((o.lightAngle == null ? -120 : o.lightAngle) * Math.PI) / 180;
    const lx = Math.cos(light), ly = Math.sin(light);
    const w = Math.max(1, Math.round(width * scale)), h = Math.max(1, Math.round(height * scale));
    const data = new Uint8ClampedArray(w * h * 4);
    const profile = rimProfile(curvature, ior);
    const band = Math.max(0.5, (bezel * Math.min(width, height)) / 2);
    const hx = width / 2 - radius, hy = height / 2 - radius;
    for (let j = 0; j < h; j++) {
      for (let i = 0; i < w; i++) {
        // Signed distance to the rounded rectangle, in CSS px (negative inside), and the outward normal.
        const px = (i + 0.5) / scale - width / 2, py = (j + 0.5) / scale - height / 2;
        const qx = Math.abs(px) - hx, qy = Math.abs(py) - hy;
        let d, nx, ny;
        if (qx > 0 && qy > 0) {
          const len = Math.hypot(qx, qy);
          d = len - radius;
          nx = qx / len; ny = qy / len;
        } else if (qx > qy) {
          d = qx - radius; nx = 1; ny = 0;
        } else {
          d = qy - radius; nx = 0; ny = 1;
        }
        nx *= px < 0 ? -1 : 1;
        ny *= py < 0 ? -1 : 1;
        const at = (j * w + i) * 4;
        const cover = Math.max(0, Math.min(1, 0.5 - d * scale));
        if (cover <= 0) {
          data[at] = data[at + 1] = data[at + 2] = NEUTRAL;
          data[at + 3] = 0;
          continue;
        }
        const s = -d / band;
        const m = s >= 1 ? 0 : profile[Math.min(255, Math.max(0, Math.floor(Math.max(0, s) * 256)))];
        // A convex lens samples from further inside near its rim: bend along the inward normal.
        data[at] = Math.round(NEUTRAL + 127 * m * -nx);
        data[at + 1] = Math.round(NEUTRAL + 127 * m * -ny);
        const inside = Math.max(0, -d);
        const crisp = Math.max(0, 1 - inside / specularWidth);
        const glow = Math.max(0, 1 - inside / (5 * specularWidth));
        const facing = nx * lx + ny * ly;
        const shade = 0.12 + 0.88 * (facing > 0 ? facing : 0.4 * -facing);
        const lit = Math.min(1, specular * (crisp * crisp + 0.3 * glow * glow) * shade);
        data[at + 2] = Math.round(NEUTRAL + 127 * lit);
        data[at + 3] = Math.round(255 * cover);
      }
    }
    return { w, h, data };
  }

  // feDisplacementMap's scale in bounding-box units, so the rim bends `px` CSS px on both axes.
  function bendScale(engine, width, height, px) {
    if (engine === "webkit") {
      const short = Math.min(width, height);
      return { scale: (2 * px) / short, kx: short / width, ky: short / height };
    }
    if (engine === "gecko") return { scale: (2 * px) / Math.sqrt((width * width + height * height) / 2) };
    return { scale: (2 * px) / width };
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { lensMap, bendScale, rimProfile };
  }
  if (typeof document === "undefined") return;

  // ── browser part ───────────────────────────────────────────────────────────────────────────

  const SVG = "http://www.w3.org/2000/svg";
  const GROUPS = ".seg, .filters, .cal-filters";
  const OPTICS = { refraction: 5, bezel: 0.45, curvature: 3, specular: 0.65, specularWidth: 1.5 };
  const INFLATE = 0;  // the lens matches the option: past it, the bend drags a dark fill outward

  const engine = (() => {
    const ua = navigator.userAgent;
    const brands = (navigator.userAgentData && navigator.userAgentData.brands) || [];
    if (brands.some((b) => /Chromium/.test(b.brand))) return "blink";
    if (/Firefox\//.test(ua)) return "gecko";
    if (/AppleWebKit\//.test(ua) && !/Chrome\//.test(ua)) return "webkit";
    return "blink";
  })();
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const reduceTransparency = matchMedia("(prefers-reduced-transparency: reduce)");
  const mapScale = Math.min(2, window.devicePixelRatio || 1);

  let holder = null;
  function svgHolder() {
    if (holder && holder.isConnected) return holder;
    // Zero-size, not hidden: filters inside a hidden <svg> stop working.
    holder = document.createElementNS(SVG, "svg");
    holder.setAttribute("width", "0");
    holder.setAttribute("height", "0");
    holder.setAttribute("aria-hidden", "true");
    holder.style.cssText = "position:absolute;width:0;height:0;overflow:hidden";
    document.body.appendChild(holder);
    return holder;
  }

  function node(tag, attrs, parent) {
    const el = document.createElementNS(SVG, tag);
    for (const k in attrs) el.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(el);
    return el;
  }

  // Maps by shape, decoded once: a lens moving between two options keeps hitting the cache.
  const maps = new Map();
  function mapUrl(w, h, r) {
    const key = `${w}x${h}r${r}`;
    if (maps.has(key)) return maps.get(key);
    const m = lensMap({ width: w, height: h, radius: r, ...OPTICS }, mapScale);
    const canvas = document.createElement("canvas");
    canvas.width = m.w;
    canvas.height = m.h;
    canvas.getContext("2d").putImageData(new ImageData(m.data, m.w, m.h), 0, 0);
    const url = canvas.toDataURL("image/png");
    const img = new Image();
    img.src = url;
    const ready = img.decode().then(() => url, () => url);
    if (maps.size > 48) maps.delete(maps.keys().next().value);
    maps.set(key, ready);
    return ready;
  }

  let filterSeq = 0;
  function lensFilter() {
    const base = `gl-lens-${++filterSeq}`;
    const f = node("filter", { id: base, x: "0", y: "0", width: "1", height: "1" }, svgHolder());
    f.setAttribute("filterUnits", "objectBoundingBox");
    f.setAttribute("primitiveUnits", "objectBoundingBox");
    f.setAttribute("color-interpolation-filters", "sRGB");
    const neutral = node("feFlood", { "flood-color": "rgb(128,128,128)", result: "neutral" }, f);
    const shape = node("feImage", { preserveAspectRatio: "none", result: "shape" }, f);
    const map = node("feComposite", { in: "shape", in2: "neutral", operator: "over", result: "map" }, f);
    const squeeze = node("feColorMatrix", { in: "map", type: "matrix", result: "bend",
      values: "1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 1 0" }, f);
    const bend = node("feDisplacementMap", { in: "SourceGraphic", in2: "bend", scale: "0",
      xChannelSelector: "R", yChannelSelector: "G", result: "bent" }, f);
    // Rim light: white, as opaque as the map's blue channel is above 128.
    const rim = node("feColorMatrix", { in: "map", type: "matrix", result: "rim",
      values: "0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 2 0 -1.00392" }, f);
    const lit = node("feComposite", { in: "rim", in2: "bent", operator: "arithmetic",
      k1: "0", k2: "1", k3: "1", k4: "0", result: "lit" }, f);
    const clip = node("feComposite", { in: "lit", in2: "shape", operator: "in" }, f);
    const regions = [neutral, shape, map, squeeze, bend, rim, lit, clip];
    let version = 0;
    return {
      el: f,
      // Rename the filter and point the element at the new name in the same frame: WebKit keeps
      // drawing an old result for as long as the name stays the same.
      reissue(target) {
        const id = `${base}-v${++version}`;
        f.setAttribute("id", id);
        target.style.filter = `url(#${id})`;
      },
      place(target, box, lens, url) {
        const fx = (n) => String(n / box.w), fy = (n) => String(n / box.h);
        for (const p of regions) {
          p.setAttribute("x", fx(lens.x));
          p.setAttribute("y", fy(lens.y));
          p.setAttribute("width", fx(lens.w));
          p.setAttribute("height", fy(lens.h));
        }
        if (url) shape.setAttribute("href", url);
        const b = bendScale(engine, box.w, box.h, OPTICS.refraction);
        bend.setAttribute("scale", String(b.scale));
        if (b.kx) {
          squeeze.setAttribute("values",
            `${b.kx} 0 0 0 ${(1 - b.kx) / 2}  0 ${b.ky} 0 0 ${(1 - b.ky) / 2}  0 0 1 0 0  0 0 0 1 0`);
        }
        this.reissue(target);
      },
      remove() { f.remove(); },
    };
  }

  // A spring from 0 to 1 in fixed sub-steps, so slow frames do not slow it down.
  function spring(onFrame, onDone) {
    let x = 0, v = 0, last = 0, raf = 0;
    const stiffness = 420, damping = 32, step = 1 / 120;
    function tick(now) {
      let dt = Math.min(0.1, last ? (now - last) / 1000 : step);
      last = now;
      while (dt > 0) {
        const h = Math.min(step, dt);
        v += (stiffness * (1 - x) - damping * v) * h;
        x += v * h;
        dt -= h;
      }
      if (Math.abs(1 - x) < 0.001 && Math.abs(v) < 0.01) {
        onFrame(1, 0);
        onDone();
        return;
      }
      onFrame(x, v);
      raf = requestAnimationFrame(tick);
    }
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }

  // Where each kind of group last had its lens, so a redrawn group springs from there.
  const lastLens = new Map();
  const groups = new Map();

  function groupKey(group) {
    const first = group.querySelector("button");
    const attr = first ? Array.from(first.attributes).find((a) => a.name.startsWith("data-")) : null;
    return `${group.className}|${attr ? attr.name : ""}|${group.querySelectorAll("button").length}`;
  }

  function attach(group) {
    const buttons = Array.from(group.children).filter((c) => c.tagName === "BUTTON");
    if (buttons.length < 2) return;
    group.classList.add("gl-host");
    const copy = group.cloneNode(true);
    copy.querySelectorAll("[id]").forEach((el) => el.removeAttribute("id"));
    copy.removeAttribute("id");
    copy.removeAttribute("style");
    copy.classList.add("gl-copy");
    copy.setAttribute("aria-hidden", "true");
    copy.inert = true;
    copy.querySelectorAll("button").forEach((b) => {
      for (const a of Array.from(b.attributes)) {
        if (a.name.startsWith("data-") || a.name.startsWith("aria-")) b.removeAttribute(a.name);
      }
      b.tabIndex = -1;
      b.classList.add("on");
    });
    group.appendChild(copy);
    const filter = lensFilter();
    const key = groupKey(group);
    let shown = null, stop = null, ready = false, wanted = 0, shownTicket = 0;

    function target() {
      const on = buttons.find((b) => b.classList.contains("on"));
      if (!on || !on.offsetWidth) return null;
      const w = copy.offsetWidth, h = copy.offsetHeight;
      const x = Math.max(0, on.offsetLeft - INFLATE), y = Math.max(0, on.offsetTop - INFLATE);
      const r = parseFloat(getComputedStyle(on).borderTopLeftRadius) || 0;
      return {
        on,
        x, y,
        w: Math.min(w - x, on.offsetWidth + 2 * INFLATE),
        h: Math.min(h - y, on.offsetHeight + 2 * INFLATE),
        r: Math.min(r + INFLATE, (on.offsetHeight + 2 * INFLATE) / 2),
      };
    }

    function draw(lens) {
      const box = { w: copy.offsetWidth, h: copy.offsetHeight };
      if (!box.w || !box.h) return;
      const w = Math.round(lens.w), h = Math.round(lens.h), r = Math.round(lens.r);
      const ticket = ++wanted;
      mapUrl(w, h, r).then((url) => {
        // Show the newest map that has decoded; a frame or two of lag beats a missing lens.
        if (ticket < shownTicket || !copy.isConnected) return;
        shownTicket = ticket;
        filter.place(copy, box, lens, url);
        if (!ready) {
          ready = true;
          copy.classList.add("gl-ready");
          // WebKit loads its own copy of a fresh map without repainting: ask again shortly after.
          setTimeout(() => copy.isConnected && filter.reissue(copy), 60);
          setTimeout(() => copy.isConnected && filter.reissue(copy), 250);
        }
      });
    }

    function refresh() {
      copy.style.width = `${group.clientWidth}px`;
      copy.style.height = `${group.clientHeight}px`;
      const t = target();
      if (!t) return;
      buttons.forEach((b) => b.classList.toggle("gl-under", b === t.on));
      const from = shown || lastLens.get(key);
      const same = from && Math.abs(from.x - t.x) < 0.5 && Math.abs(from.y - t.y) < 0.5 && Math.abs(from.w - t.w) < 0.5;
      if (stop) { stop(); stop = null; }
      if (!from || same || reduceMotion.matches || Math.abs(from.y - t.y) > 2) {
        shown = t;
        lastLens.set(key, t);
        draw(t);
        return;
      }
      stop = spring((p, v) => {
        const lerp = (a, b) => a + (b - a) * p;
        const stretch = Math.min(8, Math.abs(v) * 0.4);  // a moving drop stretches
        const lens = { x: lerp(from.x, t.x) - stretch / 2, y: lerp(from.y, t.y) + stretch * 0.1,
                       w: lerp(from.w, t.w) + stretch, h: lerp(from.h, t.h) - stretch * 0.2, r: lerp(from.r, t.r) };
        lens.x = Math.max(0, Math.min(lens.x, copy.offsetWidth - lens.w));
        shown = lens;
        draw(lens);
      }, () => { stop = null; shown = t; lastLens.set(key, t); draw(t); });
    }

    const watch = new MutationObserver(refresh);
    buttons.forEach((b) => watch.observe(b, { attributes: true, attributeFilter: ["class"] }));
    const sizes = new ResizeObserver(refresh);
    sizes.observe(group);
    groups.set(group, {
      detach() {
        if (stop) stop();
        watch.disconnect();
        sizes.disconnect();
        filter.remove();
        copy.remove();
        group.classList.remove("gl-host");
        buttons.forEach((b) => b.classList.remove("gl-under"));
      },
    });
    refresh();
  }

  const active = () => document.documentElement.dataset.palette === "glass" && !reduceTransparency.matches;

  let pending = false;
  function scan() {
    pending = false;
    for (const [group, g] of groups) {
      if (!group.isConnected || !active()) { g.detach(); groups.delete(group); }
    }
    if (!active()) return;
    document.querySelectorAll(GROUPS).forEach((group) => {
      if (!groups.has(group) && !group.classList.contains("gl-copy")) attach(group);
    });
  }
  function schedule() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(scan);
  }

  function start() {
    new MutationObserver((records) => {
      // Ignore our own copies coming and going.
      if (records.every((r) => Array.from(r.addedNodes).concat(Array.from(r.removedNodes))
        .every((n) => n.nodeType === 1 && n.classList.contains("gl-copy")))) return;
      schedule();
    }).observe(document.body, { childList: true, subtree: true });
    new MutationObserver(schedule).observe(document.documentElement, { attributes: true, attributeFilter: ["data-palette"] });
    reduceTransparency.addEventListener("change", schedule);
    schedule();
  }
  if (document.body) start();
  else document.addEventListener("DOMContentLoaded", start);
})();
