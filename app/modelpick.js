/* Forecast post-processing by region and lead day, all from the nightly grading (pipeline/leadgrade.py + mos.py,
   feed/leadgrade.json), each switched on there only where held-out days show it beats the default, and applied here only
   within the hours ahead its events were graded at (forecasts are saved ~02 UTC, so day 1 is ~3-23 h ahead; Dec 6 A/B:
   ECMWF 3 h ahead, untested, turned Acadia's sunset colour score 14 -> 61). In order:
     pick    another model's cloud layers replace the default's (`pick`: clearly lower low-cloud error on the same events)
     blend   low cloud = weighted blend of the models (default GFS/HRRR, ECMWF, later ICON and GEM), then median-bin
             calibrated (`mos[..].on.blend`; Dec 7: east day 1 error 18.5 -> 14.7, west 24.1 -> 19.1)
     cal     else median-bin calibration of the model in use (`cal`, low only: airports see only the lower half of the mid
             layer, which switched on Dec 6 by erasing real mid cloud)
     deck    chance of a low deck (broken/overcast below 6,500 ft) from GFS and ECMWF (`mos[..].on.deck`), as c.pDeck;
             the sky model (skyCalc) weighs its low-deck penalty by it and sure.js reports it
   Loaded before nowcast.js; nowcast's own calibration (feed/calib.json) and its HRRR swap skip what was handled here.
   Nothing switched on: nothing changes and nothing extra is fetched. */
let LEADPICK = null, PICKWX = null, LEADCAL = {}, LEADTESTS = {}, LEADMOS = {}, LEADENS = null;
fetch("feed/leadgrade.json").then(r => r.ok ? r.json() : null).then(j => {
  LEADPICK = (j && j.pick) || {}; LEADCAL = (j && j.cal) || {}; LEADTESTS = (j && j.tests) || {}; LEADMOS = (j && j.mos) || {}; LEADENS = (j && j.ens) || null;
  if (Object.values(LEADCAL).some(c => c.on) || Object.values(LEADMOS).some(m => m.on && (m.on.blend || m.on.deck))) {
    if (typeof __skyMemoAt !== "undefined") __skyMemoAt = -1; if (typeof lateRender === "function") lateRender(); }
  loadPicked(); })
  .catch(e => noteErr("leadgrade", e));
const leadKey = (lon, ahead) => `${lon < -100 ? "west" : "east"}|${Math.ceil(ahead / 24)}`;
const inHours = (h, ahead) => !!(h && ahead >= h[0] - 1 && ahead <= h[1] + 1);
function pickFor(lon, ahead) {
  if (!LEADPICK || ahead <= 0 || ahead > 72) return null;
  const k = leadKey(lon, ahead), m = LEADPICK[k];
  return m && inHours(LEADTESTS[k] && LEADTESTS[k].hours, ahead) ? m : null;
}
function mosFor(lon, ahead) {
  if (ahead <= 0 || ahead > 72) return null;
  const m = LEADMOS[leadKey(lon, ahead)];
  return m && m.on && (m.on.blend || m.on.deck) && m.models && inHours(m.hours, ahead) ? m : null;
}
async function loadPicked() {
  if (!LEADPICK || typeof wxVer !== "function" || !WX || !WX.pts || typeof LOC === "undefined" || !LOC) return;
  const reg = LOC.lon < -100 ? "west" : "east", want = new Set();
  for (const d of [1, 2, 3]) {
    const k = `${reg}|${d}`; if (LEADPICK[k]) want.add(LEADPICK[k]);
    const m = LEADMOS[k]; if (m && m.on && (m.on.blend || m.on.deck) && m.models) m.models.forEach(x => want.add(x));
  }
  want.delete("best_match");   // the default forecast is already loaded
  const models = [...want];
  if (!models.length || (PICKWX && PICKWX.key === wxVer())) return;
  const pts = WX.pts, v = wxVer(), by = {};
  try {
    if (typeof omEarlyGate === "function") await omEarlyGate();
    for (const m of models) {
      if (v !== wxVer()) return;   // a newer forecast point set arrived while this waited (calls are queued now): its own run asks
      const r = await omFetch("https://api.open-meteo.com/v1/forecast?latitude=" + pts.map(p => p.lat.toFixed(3)).join(",") + "&longitude=" + pts.map(p => p.lon.toFixed(3)).join(",") +
        `&hourly=cloud_cover_low,cloud_cover_mid,cloud_cover_high&models=${m}&forecast_days=4&timeformat=unixtime&timezone=GMT`);
      let j = await r.json(); if (!Array.isArray(j)) j = [j];
      by[m] = Object.fromEntries(j.map((x, i) => [pts[i].id, x.hourly]));
    }
    if (v !== wxVer()) return;
    PICKWX = { key: v, by };
    if (typeof __skyMemoAt !== "undefined") __skyMemoAt = -1;
    if (typeof lateRender === "function") lateRender();
  } catch (e) { noteErr("leadgrade model", e); }
}
const _loadWxP = loadWx;
loadWx = async function (f) { const r = await _loadWxP(f); loadPicked(); return r; };
function calAt(v, model, lon, ahead, layer) {
  if (v == null || ahead <= 0 || ahead > 72) return null;
  const k = leadKey(lon, ahead), c = LEADCAL[`${model || "best_match"}|${k}|${layer}`];
  if (!c || !c.on || !c.bins || !inHours(LEADTESTS[k] && LEADTESTS[k].hours, ahead)) return null;
  const pts = c.bins.filter(b => b[1] != null && b[2] >= 30).map(b => [b[0], b[1]]); if (pts.length < 3) return null;   // as skill.py's _apply
  if (v <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++) if (v <= pts[i][0]) { const [x0, y0] = pts[i - 1], [x1, y1] = pts[i]; return y0 + (y1 - y0) * (v - x0) / (x1 - x0); }
  return pts[pts.length - 1][1];
}
function modelAt(m, pt, t) {   // {low, mid, high} of a fetched model at the hour nearest t (within 45 min)
  const h = PICKWX && typeof wxVer === "function" && PICKWX.key === wxVer() && PICKWX.by[m] && PICKWX.by[m][pt.id];
  if (!h || !h.time) return null;
  const ts = t.getTime() / 1000; let bi = -1, bd = 2700;
  for (let i = 0; i < h.time.length; i++) { const d = Math.abs(h.time[i] - ts); if (d < bd) { bd = d; bi = i; } }
  if (bi < 0 || h.cloud_cover_low[bi] == null) return null;
  return { low: h.cloud_cover_low[bi], mid: h.cloud_cover_mid[bi], high: h.cloud_cover_high[bi] };
}
const ccOf = (low, mid, high) => Math.round(Math.min(100, Math.max(low, mid, high * 0.8, low + (100 - low) * mid / 100 * 0.6)));
const _hourAtP = hourAt;
hourAt = function (pt, t) {
  const c0 = _hourAtP(pt, t); if (!c0 || !pt) return c0;
  const ahead = (t.getTime() - Date.now()) / 36e5; let c = c0;
  const m = pickFor(pt.lon, ahead), pm = m && modelAt(m, pt, t);
  if (pm) c = { ...c, low: pm.low, mid: pm.mid ?? c.mid, high: pm.high ?? c.high, model: m };
  const mo = mosFor(pt.lon, ahead);
  const f = { best_match: c0.low == null ? null : { low: c0.low, mid: c0.mid || 0 } };
  if (mo) mo.models.forEach(x => { if (x !== "best_match") { const v = modelAt(x, pt, t); f[x] = v && { low: v.low, mid: v.mid || 0 }; } });
  let blended = false;
  if (mo && mo.on.blend && mo.models.every(x => f[x])) {
    const b = mo.models.reduce((s, x, i) => s + mo.weights[i] * f[x].low, 0), bin = mo.bins[String(Math.min(9, Math.floor(b / 10)))];
    const low = Math.round(bin != null ? bin : b);   // median-bin calibrated, as fitted (mos.binapply)
    c = { ...c, low, calLow: c0.low, model: "blend" }; blended = true;
  }
  if (!blended) { const cl = calAt(c.low, c.model, pt.lon, ahead, "low"); if (cl != null) c = { ...c, low: Math.round(cl), calLow: c.low }; }
  if (mo && mo.on.deck && f.best_match && f.ecmwf_ifs025 && mo.deck && mo.deck.coef) {
    const e = f.ecmwf_ifs025, g = f.best_match, x = [1, e.low / 100, g.low / 100, e.mid / 100, g.mid / 100, e.low / 100 * g.low / 100];
    c = { ...c, pDeck: Math.round(100 / (1 + Math.exp(-x.reduce((s, xi, i) => s + xi * mo.deck.coef[i], 0)))) / 100 };
  }
  return c === c0 ? c0 : { ...c, cc: ccOf(c.low, c.mid, c.high) };
};
