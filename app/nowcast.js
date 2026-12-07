/* Nowcast: for the next 3 hours, what airports are reporting beats what the forecast models said.
   Nearby airport reports (feed/obsnow, refreshed with every satellite scan) replace the forecast's low and mid cloud for
   the forecast point they sit near; high cloud stays the forecast's (automated stations see only to 12,000 ft).
   Weight: full now, fading to 30% three hours ahead. Nov 16 2026: forecast said 100% overcast at Washougal, the
   airports said scattered-to-broken and the sky was partly cloudy. */
"use strict";
let OBSNOW = null;
/* Data that arrives after the first screen is drawn is applied on the next redraw instead of forcing one, so the list
   doesn't shift under your thumb while the page settles (smoke test: layout shift). */
// late data (HRRR, calibration, airport reports) redraws once, shortly after it lands. It used to wait for the next redraw,
// so whether a phone showed it (and the scoring test's result) depended on whether anything else redrew afterwards.
// Safe now: placeholders hold the list's space until it is ready, then the picks keep their order (the pill offers a re-sort).
let __lateT = 0;
// late data the first list also waits for (at most LIST_HOLD_MS, app.js): each changes scores and the reason shown under
// each pick, and the airport-report line added a line to every card ~1 s after the picks showed (load profile, Nov 19)
const LATE = { obs: false, calib: false, hrrr: "" };
function lateSettled() {
  return LATE.obs && LATE.calib && (typeof HANDPOP === "undefined" || HANDPOP !== null)
    && (!WX || !WX.pts || !hrrrBetter(LOC.lon) || LATE.hrrr === wxVer());   // HRRR only where it is used
}
function lateRender() { clearTimeout(__lateT); __lateT = setTimeout(() => { __lateT = 0; if (typeof render === "function") render(); }, 300); }
function obsTileKey(lat, lon) { return `${5 * Math.floor(lat / 5)}_${5 * Math.floor(lon / 5)}`; }
async function loadObsNow() {
  if (typeof LOC === "undefined" || !LOC) { LATE.obs = true; return; }
  const keys = new Set(); for (const dl of [-1.5, 0, 1.5]) for (const dn of [-2, 0, 2]) keys.add(obsTileKey(LOC.lat + dl, LOC.lon + dn));
  const rows = [];
  await Promise.all([...keys].map(k => fetch(`feed/obsnow/${k}.json`, { cache: "no-cache" }).then(r => r.ok ? r.json() : null).then(j => { if (j && j.s) rows.push(...j.s); }).catch(() => { })));
  LATE.obs = true;
  OBSNOW = rows.map(([id, lat, lon, t, low, mid, cover, wx]) => ({ id, lat, lon, t: t * 1000, low, mid, cover, wx: wx || "" }));
  if (typeof __skyMemoAt !== "undefined") __skyMemoAt = -1;   // re-score with the reports
  lateRender();
}
setTimeout(loadObsNow, 300); setInterval(loadObsNow, 15 * 60e3);
// remembered per point, set of reports and minute (it looped over every report on every hourAt call: load profile,
// Nov 18); a report may count for up to a minute past its 100-minute cut-off
let __obsMemo = new Map(), __obsMemoOf = null, __obsMemoMin = -1;
function obsFor(pt) {
  if (!OBSNOW || !OBSNOW.length) return null;
  const min = Math.floor(Date.now() / 60e3);
  if (__obsMemoOf !== OBSNOW || __obsMemoMin !== min) { __obsMemo = new Map(); __obsMemoOf = OBSNOW; __obsMemoMin = min; }
  const k = pt.lat + "," + pt.lon, hit = __obsMemo.get(k); if (hit !== undefined) return hit;
  let best = null, bd = 40;
  for (const o of OBSNOW) { if (Date.now() - o.t > 100 * 60e3) continue; const d = km(pt, o); if (d < bd) { bd = d; best = o; } }
  __obsMemo.set(k, best); return best;
}
/* Calibration (pipeline/skill.py): what forecast low cloud turned out to mean at airports at sunrise/sunset, from the
   last 60 days nationwide. Used only where the held-out test shows it lowers the error. */
let CALIB = null;
fetch("feed/calib.json").then(r => r.ok ? r.json() : null).then(j => { CALIB = j; if (typeof __skyMemoAt !== "undefined") __skyMemoAt = -1; }).catch(e => noteErr("calib", e)).finally(() => { LATE.calib = true; lateRender(); });
function calibLow(v, lon, model) {
  if (!CALIB || !CALIB.cal || v == null) return null;
  const k = `${model || "best_match"}/${lon < -100 ? "west" : "east"}`, bins = CALIB.cal[k], sk = (CALIB.skill || {})[k];
  if (!bins || !sk || !(sk.mae_cal < sk.mae_raw - 1)) return null;
  const pts = bins.filter(b => b[1] != null && b[2] >= 30); if (pts.length < 3) return null;
  if (v <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++) if (v <= pts[i][0]) { const [x0, y0] = pts[i - 1], [x1, y1] = pts[i]; return y0 + (y1 - y0) * (v - x0) / (x1 - x0); }
  return pts[pts.length - 1][1];
}
/* HRRR: NOAA's 3 km, hourly-updated model, for the next 18 hours in the lower 48. Used in place of the default forecast
   only where the forecast check (pipeline/skill.py) shows it was the more accurate of the two for that region. */
let HRRR = null;
function hrrrBetter(lon) {
  const sk = CALIB && CALIB.skill, reg = lon < -100 ? "west" : "east"; if (!sk) return false;
  const a = sk[`gfs_hrrr/${reg}`], b = sk[`best_match/${reg}`]; return !!(a && b && a.n >= 200 && a.mae_raw < b.mae_raw);
}
async function loadHrrr() {
  const settle = v => { if (LATE.hrrr !== v) { LATE.hrrr = v; lateRender(); } };   // answered (or not needed) for this forecast
  if (!WX || !WX.pts) return;
  if (!(LOC.lat > 21 && LOC.lat < 53 && LOC.lon > -135 && LOC.lon < -60) || (HRRR && HRRR.key === wxVer())) return settle(wxVer());
  const pts = WX.pts, v = wxVer();   // the forecast this request is for: its points (x0, x1, ... are reused per set)
  const url = "https://api.open-meteo.com/v1/forecast?latitude=" + pts.map(p => p.lat.toFixed(3)).join(",") + "&longitude=" + pts.map(p => p.lon.toFixed(3)).join(",") +
    "&hourly=cloud_cover_low,cloud_cover_mid,cloud_cover_high&models=gfs_hrrr&forecast_hours=18&past_hours=1&timeformat=unixtime&timezone=GMT";
  try { const r = await omFetch(url); let j = await r.json(); if (!Array.isArray(j)) j = [j];
    if (v !== wxVer()) return;   // the forecast was replaced meanwhile: this answer is for the old points
    HRRR = { key: v, by: Object.fromEntries(j.map((x, i) => [pts[i].id, x.hourly])) };
    if (typeof __skyMemoAt !== "undefined") __skyMemoAt = -1; lateRender();
  } catch (e) { noteErr("hrrr", e); }
  finally { if (v === wxVer()) settle(v); }
}
const _loadWxH = loadWx;
loadWx = async function (f) { const r = await _loadWxH(f); loadHrrr(); return r; };
function hrrrAt(pt, t) {
  const h = HRRR && HRRR.by[pt.id]; if (!h || !h.time) return null; const ts = t.getTime() / 1000; let bi = -1, bd = 2700;
  for (let i = 0; i < h.time.length; i++) { const d = Math.abs(h.time[i] - ts); if (d < bd) { bd = d; bi = i; } }
  if (bi < 0 || h.cloud_cover_low[bi] == null) return null;
  return { low: h.cloud_cover_low[bi], mid: h.cloud_cover_mid[bi], high: h.cloud_cover_high[bi] };
}
const NOWTXT = c => c >= 95 ? "overcast" : c >= 70 ? "broken cloud" : c >= 35 ? "scattered cloud" : c > 0 ? "a few clouds" : "clear";
const _hourAtNC = hourAt;
hourAt = function (pt, t) {
  let c = _hourAtNC(pt, t); if (!c || !pt) return c;
  const ahead = (t.getTime() - Date.now()) / 36e5;
  if (ahead > -1 && ahead <= 18 && hrrrBetter(pt.lon) && !c.model) { const hr = hrrrAt(pt, t);   // c.model: a graded pick or blend (modelpick.js) already chose
    if (hr) c = { ...c, low: hr.low, mid: hr.mid, high: hr.high, cc: Math.round(Math.min(100, Math.max(hr.low, hr.mid, hr.high * 0.8, hr.low + (100 - hr.low) * hr.mid / 100 * 0.6))), model: "gfs_hrrr" }; }
  const cl = c.calLow != null || c.model === "blend" ? null : calibLow(c.low, pt.lon, c.model);   // modelpick.js calibrated it already
  if (cl != null) { const low = Math.round(cl); c = { ...c, low, cc: Math.round(Math.min(100, Math.max(low, c.mid, c.high * 0.8, low + (100 - low) * c.mid / 100 * 0.6))), cal: c.low }; }
  if (ahead < -1 || ahead > 3) return c;
  const o = obsFor(pt); if (!o) return c;
  const wgt = ahead <= 0 ? 1 : 1 - 0.7 * ahead / 3;
  const low = Math.round(c.low * (1 - wgt) + o.low * wgt), mid = Math.round(c.mid * (1 - wgt) + o.mid * wgt);
  const cc = Math.round(Math.min(100, Math.max(low, mid, c.high * 0.8, low + (100 - low) * mid / 100 * 0.6)));
  return { ...c, low, mid, cc, nc: { id: o.id, t: o.t, low: o.low, mid: o.mid, model: c.cc } };
};
const __ncT = new Map();   // the report's time label, made once per report time (toLocaleTimeString builds a formatter per call)
const __ncTime = t => { let v = __ncT.get(t); if (v === undefined) { v = new Date(t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); if (__ncT.size > 5000) __ncT.clear(); __ncT.set(t, v); } return v; };
const _fitNC = fitFor;
fitFor = function (s, w) {
  const f = _fitNC(s, w); if (!f) return f;
  const c = hourAt(nearestPt(s, 60), w.peak);
  if (c && c.nc) { const t = __ncTime(c.nc.t);
    f.why = [`live airport report (${c.nc.id}, ${t}): ${NOWTXT(Math.max(c.nc.low, c.nc.mid))} below 12,000 ft (forecast said ${c.nc.model}%)`, ...f.why]; }
  return f;
};
