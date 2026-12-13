/* Chance of colour from the ECMWF ensemble (ROADMAP 2.1). 51 runs of the same model with slightly different starts:
   the share of runs with a clear gap toward the sun (cloud toward the sun <= 30% at 60 and 150 km) and, with that gap,
   15-75% mid/high cloud overhead to catch the light and under 60% low cloud overhead (the sky model's own rules,
   skyCalc). Read at the planning point and 60/150 km toward the sunrise and sunset; one request, cached an hour.
   MODELED. Display only: pipeline/ensemble.py grades the same chance at webcams every night, and it may enter the score
   only once it beats the app's own sky score there (feed/leadgrade.json ens.use). */
"use strict";
const ENS = { key: null, at: 0, busy: false, pts: null, h: null };
function ensDest(lat, lon, az, km) {
  const R = 6371, d = km / R, b = az * Math.PI / 180, la = lat * Math.PI / 180, lo = lon * Math.PI / 180;
  const la2 = Math.asin(Math.sin(la) * Math.cos(d) + Math.cos(la) * Math.sin(d) * Math.cos(b));
  const lo2 = lo + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(la), Math.cos(d) - Math.sin(la) * Math.sin(la2));
  return [la2 * 180 / Math.PI, lo2 * 180 / Math.PI];
}
async function loadEns() {
  if (typeof LOC === "undefined" || !LOC || ENS.busy) return;
  const k = LOC.lat.toFixed(2) + "," + LOC.lon.toFixed(2);
  if (ENS.key === k && Date.now() - ENS.at < 36e5) return;
  const ws = allWindows(LOC, PLAN_HOURS).filter(w => GOLDK.has(w.kind));
  const rise = ws.find(w => w.kind === "sunrise"), set = ws.find(w => w.kind === "sunset"); if (!rise && !set) return;
  const pts = { here: [LOC.lat, LOC.lon] };
  for (const w of [rise, set].filter(Boolean)) { const az = sunPos(w.peak, LOC.lat, LOC.lon).az; pts[w.kind + "60"] = ensDest(LOC.lat, LOC.lon, az, 60); pts[w.kind + "150"] = ensDest(LOC.lat, LOC.lon, az, 150); }
  const names = Object.keys(pts); ENS.busy = true;
  try {
    const r = await omFetch("https://ensemble-api.open-meteo.com/v1/ensemble?latitude=" + names.map(n => pts[n][0].toFixed(2)).join(",") + "&longitude=" + names.map(n => pts[n][1].toFixed(2)).join(",") +
      "&hourly=cloud_cover_low,cloud_cover_mid,cloud_cover_high&models=ecmwf_ifs025&forecast_days=4&timeformat=unixtime&timezone=GMT");
    let j = await r.json(); if (!Array.isArray(j)) j = [j];
    if (k !== LOC.lat.toFixed(2) + "," + LOC.lon.toFixed(2)) return;   // the place changed while this was asked
    ENS.h = Object.fromEntries(names.map((n, i) => [n, j[i] && j[i].hourly])); ENS.key = k; ENS.at = Date.now();
    if (typeof renderNow === "function" && UI.view === "now") renderNow();
  } catch (e) { noteErr("ensemble", e); } finally { ENS.busy = false; }
}
function ensMembers(h, v, i) { return Object.keys(h).filter(x => x === v || x.startsWith(v + "_member")).sort().map(x => h[x][i]); }
function ensAt(w) {
  if (!w || !GOLDK.has(w.kind) || !ENS.h || ENS.key !== locKey()) return null;
  const hs = [ENS.h.here, ENS.h[w.kind + "60"], ENS.h[w.kind + "150"]]; if (hs.some(h => !h || !h.time)) return null;
  const ts = Math.round(w.peak.getTime() / 36e5) * 3600, i = hs[0].time.indexOf(ts); if (i < 0) return null;
  const [c, n, f] = hs.map(h => ({ low: ensMembers(h, "cloud_cover_low", i), mid: ensMembers(h, "cloud_cover_mid", i), high: ensMembers(h, "cloud_cover_high", i) }));
  let k = 0, gap = 0, col = 0;
  for (let m = 0; m < c.low.length; m++) {
    const v = [c.low[m], c.mid[m], c.high[m], n.low[m], f.low[m], f.mid[m]]; if (v.some(x => x == null)) continue;
    const block = Math.max(v[3], v[4], 0.6 * v[5]), canvas = Math.max(v[1], 0.9 * v[2]);
    k++; if (block <= 30) { gap++; if (canvas >= 15 && canvas <= 75 && v[0] < 60) col++; }
  }
  return k >= 20 ? { n: k, gap: gap / k, colour: col / k } : null;
}
const _confHtmlE = confHtml;
confHtml = function (w) {
  const h = _confHtmlE(w), e = ensAt(w); if (!e) return h;
  const pc = x => Math.round(x * 100) + "%";
  const line = `<p class="conf ens" role="note">Chance of colour around here: <b>${pc(e.colour)}</b> (a gap toward the ${w.kind === "sunrise" ? "sunrise" : "sunset"} in ${pc(e.gap)} of ${e.n} ECMWF ensemble runs). MODELED; being checked against webcams before it counts in scores.</p>`;
  return (h || "") + line;
};
{ const _rE = renderNow; renderNow = function () { _rE.apply(this, arguments); loadEns(); }; }
