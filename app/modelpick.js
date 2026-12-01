/* Model choice by region and lead day (pipeline/leadgrade.py, ROADMAP 2.2). The nightly grading saves forecasts made 1-3
   days ahead at airports and webcams and checks them against what happened; feed/leadgrade.json lists a "pick" only
   where another model's low cloud was clearly more accurate than the default on the same events (200+ pairs, 7+ days,
   1+ point lower error, 95% of day resamples). Where there is a pick, that model's cloud layers replace the default's
   for windows that many days ahead. No pick: nothing changes and nothing extra is fetched.
   Loaded before nowcast.js, so HRRR (0-18 h), calibration and airport reports still apply on top.
   Mid-cloud calibration (ROADMAP 5.2): leadgrade.json `cal` per model, region, lead day and layer, switched on only where
   the held-out error fell (refitted nightly). Mid only here: low cloud keeps feed/calib.json (nowcast.js) until Eric
   decides how low cloud should be gated (STATUS). */
let LEADPICK = null, PICKWX = null, LEADCAL = {};
fetch("feed/leadgrade.json").then(r => r.ok ? r.json() : null).then(j => {
  LEADPICK = (j && j.pick) || {}; LEADCAL = (j && j.cal) || {};
  if (Object.values(LEADCAL).some(c => c.on)) { if (typeof __skyMemoAt !== "undefined") __skyMemoAt = -1; if (typeof lateRender === "function") lateRender(); }
  loadPicked(); })
  .catch(e => noteErr("leadgrade", e));
function pickFor(lon, ahead) {
  if (!LEADPICK || ahead <= 0 || ahead > 72) return null;
  return LEADPICK[`${lon < -100 ? "west" : "east"}|${Math.ceil(ahead / 24)}`] || null;
}
async function loadPicked() {
  if (!LEADPICK || typeof wxVer !== "function" || !WX || !WX.pts || typeof LOC === "undefined" || !LOC) return;
  const reg = LOC.lon < -100 ? "west" : "east", models = [...new Set([1, 2, 3].map(d => LEADPICK[`${reg}|${d}`]).filter(Boolean))];
  if (!models.length || (PICKWX && PICKWX.key === wxVer())) return;
  const pts = WX.pts, v = wxVer(), by = {};
  try {
    for (const m of models) {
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
  const k = `${model || "best_match"}|${lon < -100 ? "west" : "east"}|${Math.ceil(ahead / 24)}|${layer}`, c = LEADCAL[k];
  if (!c || !c.on || !c.bins) return null;
  const pts = c.bins.filter(b => b[1] != null && b[2] >= 30).map(b => [b[0], b[1]]); if (pts.length < 3) return null;   // as skill.py's _apply
  if (v <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++) if (v <= pts[i][0]) { const [x0, y0] = pts[i - 1], [x1, y1] = pts[i]; return y0 + (y1 - y0) * (v - x0) / (x1 - x0); }
  return pts[pts.length - 1][1];
}
const _hourAtP = hourAt;
hourAt = function (pt, t) {
  let c = _hourAtP(pt, t); if (!c || !pt) return c;
  c = pickedAt(c, pt, t);
  const cm = calAt(c.mid, c.model, pt.lon, (t.getTime() - Date.now()) / 36e5, "mid");
  if (cm != null) { const mid = Math.round(cm); c = { ...c, mid, cc: Math.round(Math.min(100, Math.max(c.low, mid, c.high * 0.8, c.low + (100 - c.low) * mid / 100 * 0.6))), calMid: c.mid }; }
  return c;
};
function pickedAt(c, pt, t) {
  if (!PICKWX || typeof wxVer !== "function" || PICKWX.key !== wxVer()) return c;
  const m = pickFor(pt.lon, (t.getTime() - Date.now()) / 36e5), h = m && PICKWX.by[m] && PICKWX.by[m][pt.id];
  if (!h || !h.time) return c;
  const ts = t.getTime() / 1000; let bi = -1, bd = 2700;
  for (let i = 0; i < h.time.length; i++) { const d = Math.abs(h.time[i] - ts); if (d < bd) { bd = d; bi = i; } }
  if (bi < 0 || h.cloud_cover_low[bi] == null) return c;
  const low = h.cloud_cover_low[bi], mid = h.cloud_cover_mid[bi] ?? c.mid, high = h.cloud_cover_high[bi] ?? c.high;
  return { ...c, low, mid, high, cc: Math.round(Math.min(100, Math.max(low, mid, high * 0.8, low + (100 - low) * mid / 100 * 0.6))), model: m };
}
