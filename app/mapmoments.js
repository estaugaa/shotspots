/* Conditions and moments on the map (roadmap 6.3). The map already colours every spot by its score for the window
   picked in the planner (the conditions layer). This adds:
   - low cloud right now over the lower 48 from the GOES-18/19 grid (feed/goes_grid.json: tenths of each 0.25 degree
     cell with cloud topping below 4 km), MEASURED, only while the scan is under 90 min old. Drawn once per scan into a
     small canvas (260 columns), its rows placed for the map's Web Mercator projection, then one image overlay.
   - the week's moments as markers on their spots, MODELED, with the day, time and confidence in the tooltip: the
     pipeline's moments (moments.js pipelineMoments) and the app's own (weekMoments), only for kinds the moments feed
     has checked and shows (grades.json show: 15+ graded, 50%+ seen; Dec 7 that is alignments, 55%).
   On a phone the map draws only when opened; on desktop it draws beside Now, so both parts are cheap: the canvas is
   reused until the next scan, and the moments come from rankings the planner has already done.
   Checked with tools/momprobe.py (markers, grid, legend at 4 places). */
"use strict";
const MOM_ICON = { rainbow: "🌈", fogabove: "🌫️", snow: "❄️", moon: "🌙", aurora: "🌌" };
const MAP_GRADE = { aurora: "aurora" };   // the app's own moment kinds that the moments feed grades
let SATGRID = { obs: null, url: null }, SATGRID_LAYER = null, MOM_LAYER = null;
function satGridUrl(g) {
  if (SATGRID.obs === g.obs) return SATGRID.url;
  const merc = lat => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360)), yN = merc(g.n), yS = merc(g.s);
  const W = g.nx, H = Math.round(g.ny * 1.4), cv = document.createElement("canvas"); cv.width = W; cv.height = H;
  const cx = cv.getContext("2d"), img = cx.createImageData(W, H);
  for (let r = 0; r < H; r++) {
    const y = yN - (r + 0.5) / H * (yN - yS), lat = (2 * Math.atan(Math.exp(y)) - Math.PI / 2) * 180 / Math.PI;
    const gy = Math.min(g.ny - 1, Math.max(0, Math.floor((g.n - lat) / g.d)));
    for (let c = 0; c < W; c++) { const v = +g.d9[gy * g.nx + c] || 0; if (!v) continue;
      const i = (r * W + c) * 4; img.data[i] = img.data[i + 1] = img.data[i + 2] = 255; img.data[i + 3] = Math.round(25 + v * 18); }
  }
  cx.putImageData(img, 0, 0);
  SATGRID = { obs: g.obs, url: cv.toDataURL("image/png") };
  return SATGRID.url;
}
function mapSatGrid() {
  if (SATGRID_LAYER) { SATGRID_LAYER.remove(); SATGRID_LAYER = null; }
  const g = fd("goes_grid"); if (!g || !g.d9 || g.d9.length < g.nx * g.ny) return "";
  const age = (Date.now() - new Date(g.obs)) / 6e4; if (!(age < 90)) return "";
  SATGRID_LAYER = L.imageOverlay(satGridUrl(g), [[g.s, g.w], [g.n, g.e]], { opacity: 0.8, interactive: false, className: "satgrid" }).addTo(MAP);
  SATGRID_LAYER.bringToBack();
  return `<br>Light grey: low cloud now, tops below 4 km (${esc(g.sats || "GOES")}, ${fmtT(new Date(g.obs))}) <span class="prov p-measured">measured</span>`;
}
function mapMoments() {
  if (MOM_LAYER) { MOM_LAYER.remove(); MOM_LAYER = null; }
  if (typeof weekMoments !== "function" || typeof pmShown !== "function") return "";
  const { list, pending } = weekMoments(allWindows(LOC, PLAN_HOURS)), by = new Map(), add = (s, icon, line) => {
    if (!by.has(s.id)) by.set(s.id, { s, icons: new Set(), lines: [] }); const b = by.get(s.id); b.icons.add(icon); b.lines.push(line); };
  // only kinds the moments feed grades well (grades.json kinds[k].show: 15+ graded, 50%+ seen); the app's own rainbow,
  // fog, snow and moon moments aren't graded yet, so they stay in the list under Now and off the map
  for (const m of list) if (MAP_GRADE[m.kind] && pmShown(MAP_GRADE[m.kind]))
    add(m.x.s, MOM_ICON[m.kind] || "★", `${esc(m.label)}: ${esc(dayTab(m.day))} ${esc(wTitle(m.w).toLowerCase())} ${fmtT(m.w.peak)}, ${m.conf} confidence`);
  for (const x of pipelineMoments()) if (x.s)
    add(x.s, PM_ICON[x.m.kind] || "★", `${esc(x.m.title)}: ${esc(dayTab(x.day))} ${fmtT(x.at)}, ${esc(x.m.conf || "")} confidence`);
  MOM_LAYER = L.layerGroup().addTo(MAP);
  for (const [id, b] of by)
    L.marker([b.s.lat, b.s.lon], { icon: L.divIcon({ className: "mommark", html: `<span>${[...b.icons].join("")}</span>`, iconSize: null, iconAnchor: [-6, 22] }), keyboard: false, zIndexOffset: 500 })
      .addTo(MOM_LAYER).bindTooltip(`<b>${esc(b.s.name)}</b><br>${b.lines.join("<br>")}`).on("click", () => openSpot(id));
  const g = PM.grades && PM.grades.kinds, nm = { align: "⛰ alignments", aurora: "🌌 aurora", meteors: "☄ meteor peaks", milkyway: "✨ Milky Way" };
  const kinds = g ? Object.entries(g).filter(([k]) => pmShown(k)).map(([k, v]) => `${nm[k] || k} (${v.hit_pct}% seen, ${v.graded} checked)`) : [];
  if (!by.size) return pending ? "<br>Moments this week: still checking…" : kinds.length ? "" : "<br>Moments: none on the map until a kind has a good checked record";
  return `<br>Moments this week (${[...by.values()].reduce((a, b) => a + b.lines.length, 0)}), tap for the spot <span class="prov p-modeled">modeled</span>: only kinds that checked out, ${kinds.join(", ")}`;
}
const _renderMapMom = renderMap;
renderMap = function () {
  _renderMapMom(); if (!window.L || !MAP) return;
  let h = "";
  try { h += mapSatGrid(); } catch (e) { noteErr("map satellite grid", e); }
  try { h += mapMoments(); } catch (e) { noteErr("map moments", e); }
  if (h) $("#mapLegend").insertAdjacentHTML("beforeend", h);
};
