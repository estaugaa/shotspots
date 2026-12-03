/* Conditions and moments on the map (roadmap 6.3). The map already colours every spot by its score for the window
   picked in the planner (the conditions layer). This adds:
   - low cloud right now over the lower 48 from the GOES-18/19 grid (feed/goes_grid.json: tenths of each 0.25 degree
     cell with cloud topping below 4 km), MEASURED, only while the scan is under 90 min old. Drawn once per scan into a
     small canvas (260 columns), its rows placed for the map's Web Mercator projection, then one image overlay.
   - the week's moments (moments.js weekMoments: the 7-day list under Now) as markers on their spots, MODELED, with the
     day, time and confidence in the tooltip.
   On a phone the map draws only when opened; on desktop it draws beside Now, so both parts are cheap: the canvas is
   reused until the next scan, and the moments come from rankings the planner has already done.
   Checked with tools/momprobe.py (markers, grid, legend at 4 places). */
"use strict";
const MOM_ICON = { rainbow: "🌈", fogabove: "🌫️", snow: "❄️", moon: "🌙", aurora: "🌌" };
const MAP_SKIP = new Set(["aurora"]);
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
  if (typeof weekMoments !== "function") return "";
  const { list, pending } = weekMoments(allWindows(LOC, PLAN_HOURS)), by = new Map();
  // no aurora markers until aurora moments verify (0 of 354 graded aurora moments came true, Dec 3; being fixed)
  for (const m of list) { if (MAP_SKIP.has(m.kind)) continue; if (!by.has(m.x.s.id)) by.set(m.x.s.id, []); by.get(m.x.s.id).push(m); }
  MOM_LAYER = L.layerGroup().addTo(MAP);
  for (const [id, ms] of by) { const s = ms[0].x.s;
    const icons = [...new Set(ms.map(m => MOM_ICON[m.kind] || "★"))].join("");
    const tip = ms.map(m => `${esc(m.label)}: ${esc(dayTab(m.day))} ${esc(wTitle(m.w).toLowerCase())} ${fmtT(m.w.peak)}, ${m.conf} confidence`).join("<br>");
    L.marker([s.lat, s.lon], { icon: L.divIcon({ className: "mommark", html: `<span>${icons}</span>`, iconSize: null, iconAnchor: [-6, 22] }), keyboard: false, zIndexOffset: 500 })
      .addTo(MOM_LAYER).bindTooltip(`<b>${esc(s.name)}</b><br>${tip}`).on("click", () => openSpot(id));
  }
  const shown = [...by.values()].reduce((a, x) => a + x.length, 0);
  if (!shown) return pending ? "<br>Moments this week: still checking…" : "";
  return `<br>${MOM_ICON.rainbow}${MOM_ICON.snow}… moments this week (${shown}): tap for the spot <span class="prov p-modeled">modeled</span>`;
}
const _renderMapMom = renderMap;
renderMap = function () {
  _renderMapMom(); if (!window.L || !MAP) return;
  let h = "";
  try { h += mapSatGrid(); } catch (e) { noteErr("map satellite grid", e); }
  try { h += mapMoments(); } catch (e) { noteErr("map moments", e); }
  if (h) $("#mapLegend").insertAdjacentHTML("beforeend", h);
};
