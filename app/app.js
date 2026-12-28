/* ShotSpots 2 — a personal field app for landscape & wildlife photography around Washougal.
   Everything runs on the phone: sun/moon math locally, weather from Open-Meteo, drive times from OSRM,
   aurora from NOAA SWPC, alerts from NWS, place search from OpenStreetMap. */
"use strict";
const D = window.SS, SPOTS = D.spots, byId = Object.fromEntries(SPOTS.map(s => [s.id, s]));
/* ---------- your setup (Settings): home, units, how you travel ---------- */
const PREFS = (() => { let p = {}; try { p = JSON.parse(localStorage.getItem("ss2:prefs") || "{}"); } catch (e) { }
  const us = /^en-US|^en$/.test(navigator.language || "en-US") || /^America\/(?!Toronto|Vancouver|Montreal|Edmonton|Winnipeg|Halifax|Regina)/.test(Intl.DateTimeFormat().resolvedOptions().timeZone || "");
  return { units: us ? "us" : "metric", travel: "drive", maxDrive: 120, maxWalk: 30, start: "gps", ...p }; })();
function savePrefs() { try { localStorage.setItem("ss2:prefs", JSON.stringify(PREFS)); } catch (e) { } }
let HOME = (() => { try { const h = JSON.parse(localStorage.getItem("ss2:home") || "null"); if (h && isFinite(h.lat)) return { ...h, src: "home" }; } catch (e) { } return { lat: 45.582, lon: -122.353, label: "Washougal (home)", src: "home" }; })();
const METRIC = () => PREFS.units === "metric";
function fmtKm(k) { if (k == null || !isFinite(k)) return ""; if (METRIC()) return k < 1 ? Math.round(k * 1000) + " m" : (k < 10 ? k.toFixed(1) : Math.round(k)) + " km";
  const mi = k / 1.60934; return mi < 0.2 ? Math.round(mi * 5280 / 10) * 10 + " ft" : (mi < 10 ? mi.toFixed(1) : Math.round(mi)) + " mi"; }
const fmtTemp = f => f == null ? "" : METRIC() ? Math.round((f - 32) * 5 / 9) + "°C" : Math.round(f) + "°F";
const fmtDeg = f => f == null ? "" : (METRIC() ? Math.round((f - 32) * 5 / 9) : Math.round(f)) + "°";
const fmtWind = mph => METRIC() ? Math.round(mph * 1.609) + " km/h" : Math.round(mph) + " mph";
const maxTravel = () => PREFS.travel === "walk" ? PREFS.maxWalk : PREFS.maxDrive;
const tooFar = s => driveMin(s) > maxTravel();
const GRID = [
  ["coast", "North Coast", 45.88, -123.96], ["coastrange", "Coast Range", 45.72, -123.35], ["willamette", "Willamette Valley", 45.05, -122.95],
  ["pdx", "Portland", 45.53, -122.68], ["home", "Camas–Washougal", 45.585, -122.37], ["wgorge", "West Gorge", 45.59, -122.10],
  ["mgorge", "Hood River", 45.70, -121.52], ["egorge", "East Gorge", 45.69, -120.90], ["plateau", "Columbia Plateau", 45.75, -120.10],
  ["hood", "Mt. Hood", 45.33, -121.75], ["adams", "Trout Lake & Adams", 46.00, -121.53], ["helens", "St. Helens", 46.25, -122.20],
  ["larch", "Larch Mountain", 45.53, -122.09], ["vanc", "Vancouver", 45.67, -122.55], ["southcoast", "Central Coast", 45.20, -123.95]
].map(([id, n, lat, lon]) => ({ id, n, lat, lon }));
const PRESETS = [["Washougal (home)", 45.582, -122.353], ["Camas", 45.587, -122.400], ["Fisher's Landing", 45.6116, -122.5068], ["Vancouver", 45.627, -122.672],
  ["Battle Ground", 45.781, -122.533], ["Portland", 45.52, -122.68], ["Troutdale", 45.539, -122.387], ["Gresham", 45.498, -122.431],
  ["Cascade Locks", 45.67, -121.89], ["Stevenson", 45.696, -121.885], ["Hood River", 45.71, -121.52], ["Government Camp", 45.30, -121.75], ["Cannon Beach", 45.89, -123.96]];
const FOG_ABOVE = ["cape-horn-lookout", "womens-forum", "vista-house", "jonsrud", "scout-cape-horn-uplands", "angels-rest", "larch-mtn", "scout-capehorn-foothill-sunset", "silver-star", "council-crest", "pittock", "scout-angels-hood", "scout-mt-norway-sunset"];
const WETCITY = new Set(["cathedral-park", "eastbank-esplanade", "hawthorne-bridge", "grant-street-pier", "portland-tram", "camas-mill", "scout-sandyhenge", "scout-burnsidehenge", "scout-evergreenhenge", "scout-camas-4th-moonset", "marine-park-vancouver", "downtown-ginkgos", "ladds-elms", "waterfront-cherries", "astoria-column"]);
const SKY = ["vista", "mountain", "reflection", "coast", "city", "alignment", "geology", "historic"];
const SOFT = ["waterfall", "fallcolor", "garden", "wildflowers"];
const LIFE = ["birds", "wildlife"];
/* Scoring weights in one place. Defaults are the best current settings (webcam checks: pipeline/camtruth.py); the hidden
   tuning panel (#tune in the URL) overrides them on this device for testing. */
const TUNE_DEFAULT = { lowBroken: 0.85, lowDeck: 0.4, clearLight: 64, alpenglow: 8, qMin: 0.5, qMax: 1.12, wildlifeOutside: 0.85,
  capMorning: 0.8, capMidday: 0.62, capAfternoon: 0.74, distance: 0.1, canvasFloor: 0.32,
  sunLow: 0.95, sunMid: 0.82, sunHigh: 0.72, sunOverhead: 0.62, faceAway: 0.9, blocked: 0.75 };
/* daytime windows: light quality follows how high the sun is, not the clock (a November afternoon at 45°N has the sun
   below 20°: low, raking light all day; a July noon has it at 68°) */
function capFor(w, p) {
  if (!DAYK.has(w.kind)) return KCAP[w.kind] || 1;
  let alt = null; try { alt = sunPos(w.peak, (p || LOC).lat, (p || LOC).lon).app; } catch (e) { noteErr("sun height for the window", e); }
  if (alt == null) return KCAP[w.kind] || 1;
  return alt <= 12 ? TUNE.sunLow : alt <= 25 ? TUNE.sunMid : alt <= 40 ? TUNE.sunHigh : TUNE.sunOverhead;
}
let TUNE = { ...TUNE_DEFAULT }; try { Object.assign(TUNE, JSON.parse(localStorage.getItem("ss2:tune") || "{}")); } catch (e) { }
const NIGHT = ["night", "aurora"];
const WALK = { road: 5, short: 15, hike: 45, hard: 90 };
const GROUPS = [["all", "All"], ["saved", "Saved"], ["land", "Landscape"], ["water", "Waterfalls"], ["life", "Birds & wildlife"], ["night", "Night sky"], ["city", "City"], ["align", "Alignments"]];
const groupTest = { all: () => true, saved: s => !!SAVED[s.id], land: s => s.cats.some(c => SKY.includes(c) && c !== "city"), water: s => s.cats.includes("waterfall"),
  life: s => s.cats.some(c => LIFE.includes(c)), night: s => (s.cats.some(c => NIGHT.includes(c)) || (s.seed && /viewpoint|peak|arch|beach|hotspring|lighthouse/.test(s.kind) && typeof sqmKnown === "function" && sqmKnown(s.lat, s.lon) && spotSqm(s) >= 21.0)) && !(s.cats.includes("city") && !s.cats.includes("aurora")) && !(/\b20(2[7-9]|3\d)\b/.test(s.name) && !new RegExp("\\b" + new Date().getFullYear() + "\\b").test(s.name)), city: s => s.cats.includes("city"), align: s => s.cats.includes("alignment") };

/* ---------- storage ---------- */
const store = { get(k, d) { try { const v = localStorage.getItem("ss2:" + k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("ss2:" + k, JSON.stringify(v)); } catch (e) { } } };   // storage can fail (private mode, full): ignored here and in the other localStorage/vibrate calls, on purpose
let LOC = store.get("loc", null) || { ...HOME };
let WX = store.get("wx", null), KP = store.get("kp", null), NWS = store.get("nws", null);
let DRIVES = store.get("drives", {});
let SAVED = store.get("saved", {}), LOG = store.get("log", []);
const UI = { view: "now", focus: 0, more: false, group: store.get("group", "all"), q: "", sort: "best", inSeason: true };
if (!groupTest[UI.group]) UI.group = "all";
const inGroup = s => (groupTest[UI.group] || groupTest.all)(s);   // the app-wide filter in the header

/* ---------- small helpers ---------- */
const $ = s => document.querySelector(s);
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// Errors the app recovers from (a feed that failed to load, a bad response) are counted here instead of vanishing; problem
// reports (Settings › "Send a problem report", debug.js) include them. The first message of each kind is kept.
const SOFT_ERRS = {};
function noteErr(where, e) { const k = String(where); const x = SOFT_ERRS[k] || (SOFT_ERRS[k] = { n: 0, first: String(e && e.message || e || "").slice(0, 160) }); x.n++; return null; }
// Links built from feed or third-party data: only web, mail, phone, map and relative links; anything else (javascript:, data:) becomes "#".
const safeUrl = u => { const t = String(u == null ? "" : u).trim(); return /^(https?:|mailto:|tel:|geo:)/i.test(t) || !/^[a-z][a-z0-9+.-]*:/i.test(t) ? esc(t) : "#"; };
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
// Distance only: the same formula and operations as geoTo's dist, without the bearing it threw away; the last answer
// per spot is kept (checked against both positions), since a redraw asked the same distances millions of times.
const __kmMemo = new WeakMap();
function km(a, b) {
  const o = b !== null && typeof b === "object", m = o && __kmMemo.get(b);
  if (m && m.a === a && m.la === a.lat && m.lo === a.lon && m.lb === b.lat && m.ob === b.lon) return m.d;
  const p1 = a.lat * D2R, p2 = b.lat * D2R, dl = (b.lon - a.lon) * D2R;
  const d = RE * Math.acos(Math.max(-1, Math.min(1, Math.sin(p1) * Math.sin(p2) + Math.cos(p1) * Math.cos(p2) * Math.cos(dl)))) / 1000;
  if (o) __kmMemo.set(b, { a, la: a.lat, lo: a.lon, lb: b.lat, ob: b.lon, d });
  return d;
}
function dest(p, az, kmD) { const R = 6371, d = kmD / R, la1 = p.lat * D2R, lo1 = p.lon * D2R, th = az * D2R;
  const la2 = Math.asin(Math.sin(la1) * Math.cos(d) + Math.cos(la1) * Math.sin(d) * Math.cos(th));
  const lo2 = lo1 + Math.atan2(Math.sin(th) * Math.sin(d) * Math.cos(la1), Math.cos(d) - Math.sin(la1) * Math.sin(la2));
  return { lat: la2 * R2D, lon: lo2 * R2D }; }
const atHome = () => km(LOC, HOME) < 4;
let __lk = { o: null, la: NaN, lo: NaN, k: "" };   // remembered while LOC is the same object at the same place
/* Per-place caches (roadmap 7.1): every file that keeps data for the planning place registers a dropper here. dropStale()
   runs at the top of every redraw and on a place change, so nothing worked out for another place (Mt. Hood cards in
   Moab, a Washougal forecast scored for Santa Monica) is ever read; the loaders then fetch the new place's data. */
const PLACE_DROP = [];
function dropStale() { const k = locKey(), off = x => x && x.key !== k;
  if (off(WX)) WX = null; if (off(NWS)) NWS = null; if (HZN && !String(HZN.key).startsWith(k + "|")) HZN = null;
  for (const f of PLACE_DROP) try { f(k); } catch (e) { noteErr("place change", e); } }
const locKey = () => { if (__lk.o !== LOC || __lk.la !== LOC.lat || __lk.lo !== LOC.lon) __lk = { o: LOC, la: LOC.lat, lo: LOC.lon, k: LOC.lat.toFixed(2) + "," + LOC.lon.toFixed(2) }; return __lk.k; };
function fmtDur(min) { min = Math.round(min); if (min < 60) return min + " min"; const h = Math.floor(min / 60), m = min % 60; return h + " h" + (m ? " " + m + " m" : ""); }
function fmtIn(t) { const m = Math.round((t - Date.now()) / 60000); if (m <= 0) return "now"; return "in " + fmtDur(m); }
function dayWord(t) { const y = laYMD(new Date()), d = laYMD(t); if (d === y) return "Today"; if (d === addDays(y, 1)) return "Tomorrow"; return t.toLocaleDateString("en-US", { timeZone: TZ, weekday: "long" }); }
function fmtDate(t) { return t.toLocaleDateString("en-US", { timeZone: TZ, weekday: "short", month: "short", day: "numeric" }); }
function mmdd(t) { return laYMD(t).slice(5); }
function inRange(md, from, to) { return from <= to ? md >= from && md <= to : md >= from || md <= to; }
function toast(msg, ms) { const t = $("#toast"); t.textContent = msg; t.hidden = false; clearTimeout(toast._t); toast._t = setTimeout(() => t.hidden = true, ms || 3500); }
function haptic() { try { navigator.vibrate && navigator.vibrate(8); } catch (e) { } }

/* ---------- drive time ---------- */
function driveMin(s) {   // travel minutes: driving, or walking when Settings say you're on foot
  if (PREFS.travel === "walk") return Math.round(km(LOC, s) * 1.3 / 4.8 * 60);
  const k = locKey(); if (DRIVES[k] && DRIVES[k].m[s.id] != null) return DRIVES[k].m[s.id];
  if (atHome() && s.drive != null) return s.drive;
  const d = km(LOC, s); return Math.round(6 + Math.min(d, 10) * 1.25 / 55 * 60 + Math.max(0, d - 10) * 1.15 / 95 * 60);   // town streets, then highway (real routes replace this when they load)
}
// road times asked for (per place) and requests in flight: the first list waits for its top candidates' road times,
// since an estimated time can put a spot inside the travel limit that the real route then takes out
const __drvAsked = new Set(); let __drvBusy = 0;
async function loadDrives(ids) {
  // one shared object per place, made before any request: two requests in flight used to each start an empty one, and
  // the last to finish replaced the other's road times
  const k = locKey(); if (!(DRIVES[k] && Date.now() - DRIVES[k].at < 6 * 36e5)) DRIVES = { [k]: { at: Date.now(), m: {} } };
  const have = DRIVES[k];
  const all = ids.filter(id => have.m[id] == null && !__drvAsked.has(k + "|" + id)).slice(0, 180); if (!all.length) return false;
  all.forEach(id => __drvAsked.add(k + "|" + id));
  let any = false; __drvBusy++;
  try { for (let c = 0; c < all.length; c += 90) { const part = all.slice(c, c + 90);
      if (await _route(part, have, k)) any = true; else part.forEach(id => __drvAsked.delete(k + "|" + id)); } }   // failed: ask again next redraw
  finally { __drvBusy--; }
  return any;
}
const drivesFetched = () => PREFS.travel === "walk";   // the case where renderNow fetches no road times (at home: starter spots only, Dec 6)
const homeHand = s => atHome() && LOC.src !== "gps" && !s.seed;   // at home a hand spot's researched drive is used, not fetched
function drivesReady(ranked) {
  if (drivesFetched()) return true;
  const k = locKey(), m = (DRIVES[k] || { m: {} }).m;
  return !__drvBusy && ranked.slice(0, 10).every(x => homeHand(x.s) || m[x.s.id] != null || __drvAsked.has(k + "|" + x.s.id));
}
async function _route(need, have, k) {
  const coords = [[LOC.lon, LOC.lat], ...need.map(id => byId[id].park ? [byId[id].park[1], byId[id].park[0]] : [byId[id].lon, byId[id].lat])].map(c => c[0].toFixed(5) + "," + c[1].toFixed(5)).join(";");
  try {
    const r = await fetch("https://router.project-osrm.org/table/v1/driving/" + coords + "?sources=0&annotations=duration");
    const j = await r.json(); if (j.code !== "Ok") return false;
    need.forEach((id, i) => { const sec = j.durations[0][i + 1]; if (sec != null) have.m[id] = Math.round(sec / 60 * 1.08); });
    if (DRIVES[k] === have) store.set("drives", DRIVES); return true;   // (moved meanwhile: this answer is for the old place)
  } catch (e) { return false; }
}

/* ---------- weather (Open-Meteo) ---------- */
function wxPoints() {
  const pts = [...GRID.filter(g => km(g, LOC) < 400), { id: "me", n: "Here", lat: LOC.lat, lon: LOC.lon }];   // the fixed grid is Northwest-only: skip it elsewhere
  const far = SPOTS.filter(s => !s.closed && !tooFar(s) && !pts.some(p => km(p, s) < 45));
  const cells = {}; for (const s of far) { const k = `${Math.round(s.lat * 2) / 2},${Math.round(s.lon * 2) / 2}`; (cells[k] = cells[k] || []).push(s); }
  Object.values(cells).sort((a, b) => b.length - a.length).slice(0, 8).forEach((g, i) => pts.push({ id: "x" + i, n: g[0].name, lat: g.reduce((a, s) => a + s.lat, 0) / g.length, lon: g.reduce((a, s) => a + s.lon, 0) / g.length }));
  return pts; }
// The forecast's identity for caches: its time AND which request produced it. Time alone missed a replacement made
// in the same millisecond (and every one under the scoring test's frozen clock), leaving nearest points, sky memos,
// day-tab rankings and the HRRR fetch on the old, smaller set of forecast points.
// a forecast for this place is in (7.3: without one no score, how-sure label or "leave now" is shown, only placeholders)
const haveWx = () => !!(WX && WX.pts);
const wxVer = () => WX ? WX.at + ":" + (WX.ver || 0) : "0";
let __wxSeq = 0;   // a plain variable, not loadWx.seq: nowcast.js replaces loadWx with a wrapper, which has no .seq
// Spot tiles land in bursts and each asks for the forecast again with a few more points (5 requests in 3 s on a
// first open): once this place has a forecast, forced reloads within 700 ms share one request for the final point set.
let __wxBatch = null;
function loadWx(force) {
  if (!force || !WX || WX.key !== locKey()) return loadWxGo(force);
  return __wxBatch || (__wxBatch = new Promise(res => setTimeout(res, 700)).then(() => { __wxBatch = null; return loadWxGo(true); }));
}
async function loadWxGo(force) {
  if (!force && WX && Date.now() - WX.at < 30 * 60000 && WX.key === locKey() && WX.n === wxPoints().length) return false;
  const pts = wxPoints(), key = locKey();
  const url = "https://api.open-meteo.com/v1/forecast?latitude=" + pts.map(p => p.lat.toFixed(3)).join(",") + "&longitude=" + pts.map(p => p.lon.toFixed(3)).join(",") +
    "&hourly=cloud_cover,cloud_cover_low,cloud_cover_mid,cloud_cover_high,visibility,relative_humidity_2m,dew_point_2m,temperature_2m,wind_speed_10m,precipitation_probability,weather_code,precipitation,sunshine_duration" +
    "&past_days=2&forecast_days=8&timeformat=unixtime&wind_speed_unit=mph&temperature_unit=fahrenheit&timezone=GMT";
  const seq = ++__wxSeq;   // seed.js asks again as each batch of spot tiles adds forecast points: an older request that answers
  try {                      // last must not overwrite the newer, larger set (far spots then lost their own point; Nov 18)
    const r = await omFetch(url, { early: true });
    let j = await r.json(); if (!Array.isArray(j)) j = [j];
    if (seq !== __wxSeq) return false;
    if (key !== locKey()) return false;   // the place changed while this was asked
    WX = { at: Date.now(), ver: seq, key, n: pts.length, pts: j.map((x, i) => ({ id: pts[i].id, n: pts[i].n, lat: pts[i].lat, lon: pts[i].lon, h: x.hourly })) };
    store.set("wx", WX); loadHorizon(true).then(ok => { if (ok) { __topsKey = ""; render(); } }); return true;
  } catch (e) { if (seq !== __wxSeq) return false; WXERR = String(e.message || e); if (WX && WX.key !== locKey()) WX = null; WX && (WX.err = WXERR); if (!loadWx.retry) { loadWx.retry = setTimeout(async () => { loadWx.retry = 0; if (await loadWx(true)) { __topsKey = ""; render(); } }, 20000); } return false; }
}
// Open-Meteo, with a fallback through our Cloudflare Worker when the direct request is refused (rate limits, outages).
// Polite by design (roadmap 7.2; Dec 11-12 user tests saw 429 retry storms, ~65 calls in 2 minutes):
//  - one shared back-off after a 429: Retry-After if given, else 60 s for Open-Meteo's "Minutely" limit (10 min hourly,
//    30 min daily); while it lasts no direct call is made and callers' retries fail at once without touching the network
//  - at most OM_MAX calls in flight; identical requests share one answer (in flight, and for OM_MEMO after it)
//  - the forwarder is asked once per call: 2 s into a slow direct call, or 1 s after a failed one (not the same second)
//  - a first-time guest still on the default place gets only the calls its first list needs (opt.early) until a place
//    is chosen, the welcome is answered, they touch the page, or OM_EARLY passes
const WORKER_URL = "https://shotspots-forms.shotspots-eric.workers.dev"; let WXERR = null;
const OM_MAX = 4, OM_MEMO = 60000, OM_EARLY = 30000;
const OM = { hold: 0, why: "", fwdHold: {}, live: 0, wait: [], memo: new Map(), t0: Date.now(), released: false, calls: 0, refused: 0 };
function omHoldFor(r, body) {
  const ra = parseFloat(r.headers.get("Retry-After")); if (isFinite(ra) && ra > 0) return Math.min(ra, 3600) * 1000;
  const why = ((body && body.reason) || "").toLowerCase();
  return why.includes("daily") ? 30 * 60000 : why.includes("hourly") ? 10 * 60000 : 60000;   // "Minutely ..." and unknown: 60 s
}
async function om429(r, where, url) {
  let body = null; try { body = await r.clone().json(); } catch (e) { }
  const ms = omHoldFor(r, body); OM.refused++;
  if (where === "direct") { OM.hold = Math.max(OM.hold, Date.now() + ms); OM.why = (body && body.reason) || "HTTP 429"; }
  else OM.fwdHold[url] = Date.now() + ms;
}
function omUnsettled() {
  if (OM.released) return false;
  const guest = !(typeof isOwner === "function" && isOwner()) && LOC.src === "home" && !store.get("welcomed", false);
  if (!guest || Date.now() - OM.t0 > OM_EARLY) { OM.released = true; return false; }
  return true;
}
["pointerdown", "keydown"].forEach(ev => addEventListener(ev, () => { OM.released = true; }, { once: true, passive: true }));
async function omEarlyGate() {   // counts its own polls too: a frozen page clock (tests) must not hold calls for ever
  for (let i = 0; omUnsettled() && i < OM_EARLY / 500; i++) await new Promise(res => setTimeout(res, 500));
  OM.released = OM.released || !omUnsettled(); }
async function omSlot() { if (OM.live < OM_MAX) { OM.live++; return; } await new Promise(res => OM.wait.push(res)); OM.live++; }
function omFree() { OM.live--; const n = OM.wait.shift(); n && n(); }
async function omFetch(url, opt) {
  const m = OM.memo.get(url);
  if (m && (m.pending || Date.now() - m.at < OM_MEMO)) { const text = await m.p; return new Response(text, { headers: { "Content-Type": "application/json" } }); }
  const p = omCall(url, opt || {}), e = { at: Date.now(), pending: true, p };
  OM.memo.set(url, e);
  p.then(() => { e.pending = false; e.at = Date.now(); }, () => { if (OM.memo.get(url) === e) OM.memo.delete(url); });
  if (OM.memo.size > 40) for (const [k, v] of OM.memo) if (!v.pending && Date.now() - v.at > OM_MEMO) OM.memo.delete(k);
  return new Response(await p, { headers: { "Content-Type": "application/json" } });
}
async function omCall(url, opt) {
  if (!opt.early) await omEarlyGate();
  await omSlot();
  try { return await omRace(url); } finally { omFree(); }
}
async function omRace(url) {
  // Direct first; if it hasn't answered in 2 s (busy or rate-limited), the forwarder (which keeps a cached copy) is asked
  // too and whichever answers first wins. During a back-off only the forwarder is tried; when it is held too, fail now.
  let fwdP = null;
  const viaProxy = () => fwdP || (fwdP = (async () => {
    if ((OM.fwdHold[url] || 0) > Date.now()) throw new Error("forwarder busy for this request");
    OM.calls++; const r = await fetch(WORKER_URL + "/om?u=" + encodeURIComponent(url));
    if (r.status === 429) await om429(r, "forwarder", url);
    if (!r.ok) throw new Error("via proxy HTTP " + r.status); return r.text(); })());
  if (OM.hold > Date.now()) {
    try { return await viaProxy(); }
    catch (e) { throw new Error(`Open-Meteo busy (${OM.why}); waiting ${Math.ceil((OM.hold - Date.now()) / 1000)} s; ${e.message || e}`); }
  }
  const ac = new AbortController(), kill = setTimeout(() => ac.abort(), 12000);
  let settled = false; OM.calls++;
  const direct = fetch(url, { signal: ac.signal }).then(async r => {
    if (r.status === 429) await om429(r, "direct", url);
    if (!r.ok) { WXERR = "HTTP " + r.status; throw new Error(WXERR); }
    const text = await r.text(); settled = true; return text; })
    .catch(e => { WXERR = e.name === "AbortError" ? "timed out" : String(e.message || e); throw e; });
  const late = new Promise(res => setTimeout(res, 2000)).then(() => { if (settled) throw new Error("not needed"); return viaProxy(); });
  const after = direct.catch(() => new Promise(res => setTimeout(res, 1000)).then(viaProxy));   // not in the same second
  const tryAll = ps => new Promise((res, rej) => { let n = ps.length, last; ps.forEach(p => p.then(res, e => { last = e; if (--n === 0) rej(last); })); });
  try { const r = await tryAll([direct, late, after]); clearTimeout(kill); return r; }
  catch (e) { clearTimeout(kill); throw new Error((WXERR || "") + "; " + String(e.message || e)); }
}

// how well-known a starter spot is: Wikipedia/Wikidata links and eBird species (seed score), plus geotagged photos on
// Commons and Flickr and iNaturalist sightings (pop). About -2 for an obscure pin, up to +6 for a famous one.
const GENERIC_NAME = /^((former |old )?[a-z ]*airport control tower|control tower|(port area |wildlife |fire )?(viewing platform|observation (tower|deck|platform)|lookout( tower)?)|wildlife (viewing|lookout|platform)[a-z ]*|viewpoint|overlook|scenic (view|overlook|viewpoint)|vista point|hawk watch)$/i;
/* a spot that is mainly about animals: birding hotspots and refuges, or any spot whose first category is wildlife/birds */
function lifeLed(s) { return /hotspot|refuge/.test(s.kind || "") || LIFE.includes((s.cats || [])[0]); }
/* what a spot is, for every spot: starter spots carry a map "kind"; hand-researched ones are described by categories */
function kindOf(s) {
  if (s.kind) return s.kind; const c = s.cats || [];
  if (c.includes("landmark")) return "landmark"; if (c[0] === "waterfall") return "waterfall"; if (c.includes("cave")) return "cave";
  if (LIFE.includes(c[0])) return "refuge"; return "";
}
function seedFame(s) {
  // pop: 3 = median mapped place, 10 = top 3% (a well-known landmark), 12.6 = top 1%. Icons need to clear ordinary spots
  const wiki = s.score != null ? (Math.log2(Math.max(1, s.score)) - 2.3) * 1.2 : 0, pop = s.pop != null ? (s.pop >= 4 ? (s.pop - 4) * 0.8 : (s.pop - 4) * 0.4) : 0;
  // Wikipedia page views a year: ~2k adds nothing, ~20k +2, ~200k +4, ~2M +6
  const views = s.views ? Math.max(0, Math.min(6, (Math.log10(s.views) - 3.3) * 2.2)) : 0;
  return Math.max(-2, Math.min(10, wiki + pop + views + (s.standFame || 0)));
}
function wxMiss() { return !WX ? (navigator.onLine === false ? "offline: no forecast" : "forecast loading") : "no forecast point near here yet"; }
// memoised per place and forecast (it ran ~370k times a redraw); keyed by rounded position, so probe points work too
let __npMemo = new Map(), __npAt = 0; const __npG = new WeakMap();
function nearestPt(p, maxKm, exclude) {
  if (!WX) return null;
  if (__npAt !== wxVer()) { __npMemo = new Map(); __npAt = wxVer(); }
  const key = p.lat.toFixed(4) + "," + p.lon.toFixed(4) + "|" + (maxKm || 60) + "|" + (exclude || "");
  const hit = __npMemo.get(key); if (hit !== undefined) return hit;
  // km()'s formula with each point's sin/cos of latitude kept, and the arccos only where a point can be nearest
  // (arccos falls as its argument rises): the same operations in the same order, so the same answer; misses (probe
  // points toward and away from the sun differ every window) were ~2 s of a phone's return visit. Checked Nov 19: 0
  // differences in 393k lookups, 7.7x faster
  const p1 = p.lat * D2R, s1 = Math.sin(p1), c1 = Math.cos(p1);
  let best = null, bd = 1e9, bx = -Infinity;
  for (const q of WX.pts) { if (exclude && q.id === exclude) continue;
    let g = __npG.get(q); if (!g || g[2] !== q.lat) { const p2 = q.lat * D2R; g = [Math.sin(p2), Math.cos(p2), q.lat]; __npG.set(q, g); }
    const x = s1 * g[0] + c1 * g[1] * Math.cos((q.lon - p.lon) * D2R); if (x < bx) continue;
    const d = RE * Math.acos(Math.max(-1, Math.min(1, x))) / 1000; if (d < bd) { bd = d; best = q; bx = x; } }
  const r = bd <= (maxKm || 60) ? best : null; if (__npMemo.size > 50000) __npMemo.clear(); __npMemo.set(key, r); return r;
}
function hourAt(pt, t) {
  if (!pt) return null; const h = pt.h, ts = t.getTime() / 1000; let bi = -1, bd = 1e12;
  for (let i = 0; i < h.time.length; i++) { const d = Math.abs(h.time[i] - ts); if (d < bd) { bd = d; bi = i; } }
  if (bi < 0 || bd > 5400) return null;
  return { cc: h.cloud_cover[bi], low: h.cloud_cover_low[bi], mid: h.cloud_cover_mid[bi], high: h.cloud_cover_high[bi], vis: h.visibility[bi], rh: h.relative_humidity_2m[bi],
    dew: h.dew_point_2m[bi], tf: h.temperature_2m[bi], wind: h.wind_speed_10m[bi], pop: h.precipitation_probability[bi], code: h.weather_code[bi], precip: h.precipitation ? h.precipitation[bi] || 0 : 0,
    sun: h.sunshine_duration ? h.sunshine_duration[bi] : null };   // seconds of sunshine in the hour
}

/* ---------- light windows ---------- */
function windows(p, n) {
  const out = [], now = Date.now(), y = laYMD(new Date());
  for (let k = 0; k < 3; k++) {
    const e = dayEvents(p, addDays(y, k));
    if (e.sunrise) out.push({ kind: "sunrise", start: e.civilDawn, peak: e.sunrise, end: e.goldEndAM || new Date(e.sunrise.getTime() + 40 * 60000) });
    if (e.sunset) out.push({ kind: "sunset", start: e.goldStartPM || new Date(e.sunset.getTime() - 40 * 60000), peak: e.sunset, end: e.civilDusk });
  }
  return out.filter(w => w.end.getTime() > now).sort((a, b) => a.peak - b.peak).slice(0, n || 3);
}
function nightWindow(p) {
  const y = laYMD(new Date()), now = new Date();
  for (let k = -1; k < 2; k++) {
    const e1 = dayEvents(p, addDays(y, k)), e2 = dayEvents(p, addDays(y, k + 1));
    if (!e1.astroDusk || !e2.astroDawn) continue;
    if (e2.astroDawn > now) {
      // moon-down part of the dark window
      const s = e1.astroDusk, e = e2.astroDawn, step = 15 * 60000; let best = null, cur = null;
      for (let t = s.getTime(); t <= e.getTime(); t += step) { const m = moonPos(new Date(t), p.lat, p.lon); const dark = m.alt < -2 || m.illum < 0.25;
        if (dark && !cur) cur = { s: t }; if (!dark && cur) { cur.e = t; if (!best || cur.e - cur.s > best.e - best.s) best = cur; cur = null; } }
      if (cur) { cur.e = e.getTime(); if (!best || cur.e - cur.s > best.e - best.s) best = cur; }
      const mm = moonPos(new Date((s.getTime() + e.getTime()) / 2), p.lat, p.lon);
      return { kind: "night", start: s, end: e, peak: new Date(best ? (best.s + best.e) / 2 : (s.getTime() + e.getTime()) / 2), dark: best ? { s: new Date(best.s), e: new Date(best.e) } : null, illum: mm.illum };
    }
  }
  return null;
}

const KNAME = { blueAM: "Morning blue hour", sunrise: "Sunrise", morning: "Morning", midday: "Midday", afternoon: "Afternoon", sunset: "Sunset", bluePM: "Evening blue hour", night: "Night sky" };
const KSHORT = { blueAM: "AM blue", sunrise: "Sunrise", morning: "Morning", midday: "Midday", afternoon: "Afternoon", sunset: "Sunset", bluePM: "PM blue", night: "Night" };
const KCAP = { blueAM: 0.95, sunrise: 1, sunset: 1, bluePM: 0.95, night: 0.95, get morning() { return TUNE.capMorning; }, get midday() { return TUNE.capMidday; }, get afternoon() { return TUNE.capAfternoon; } };
const DAYK = new Set(["morning", "midday", "afternoon"]), BLUEK = new Set(["blueAM", "bluePM"]), GOLDK = new Set(["sunrise", "sunset"]);
const AMK = new Set(["blueAM", "sunrise", "morning"]), PMK = new Set(["afternoon", "sunset", "bluePM"]);
const mid = (a, b) => new Date((a.getTime() + b.getTime()) / 2);
const addMin = (t, m) => new Date(t.getTime() + m * 60000);
function nightFor(p, ymd) {
  const e1 = dayEvents(p, ymd), e2 = dayEvents(p, addDays(ymd, 1)); if (!e1.astroDusk || !e2.astroDawn) return null;
  const s = e1.astroDusk, e = e2.astroDawn, step = 15 * 60000; let best = null, cur = null;
  for (let t = s.getTime(); t <= e.getTime(); t += step) { const m = moonPos(new Date(t), p.lat, p.lon); const dark = m.alt < -2 || m.illum < 0.25;
    if (dark && !cur) cur = { s: t }; if (!dark && cur) { cur.e = t; if (!best || cur.e - cur.s > best.e - best.s) best = cur; cur = null; } }
  if (cur) { cur.e = e.getTime(); if (!best || cur.e - cur.s > best.e - best.s) best = cur; }
  const mm = moonPos(mid(s, e), p.lat, p.lon);
  return { kind: "night", start: s, end: e, peak: new Date(best ? (best.s + best.e) / 2 : (s.getTime() + e.getTime()) / 2), dark: best && best.e - best.s >= 45 * 60000 ? { s: new Date(best.s), e: new Date(best.e) } : null, illum: mm.illum };
}
const __winCache = {};
function allWindows(p, hours) {
  const now = Date.now(), key = p.lat.toFixed(2) + "," + p.lon.toFixed(2) + "," + Math.floor(now / 300000) + "," + (hours || 40);
  if (__winCache[key]) return __winCache[key];
  const out = [], y = laYMD(new Date());
  for (let k = -1; k < 8; k++) {
    const ymd = addDays(y, k), e = dayEvents(p, ymd); if (!e.sunrise || !e.sunset) continue;
    const civD = e.civilDawn || addMin(e.sunrise, -32), civK = e.civilDusk || addMin(e.sunset, 32);
    const astD = e.astroDawn || addMin(civD, -70), astK = e.astroDusk || addMin(civK, 70);
    const blueAMend = new Date(civD.getTime() + 0.35 * (e.sunrise - civD)), sunsetEnd = new Date(e.sunset.getTime() + 0.35 * (civK - e.sunset));
    const gEnd = e.goldEndAM || addMin(e.sunrise, 45), gStart = e.goldStartPM || addMin(e.sunset, -45);
    out.push({ kind: "blueAM", start: mid(astD, civD), peak: civD, end: blueAMend });
    out.push({ kind: "sunrise", start: blueAMend, peak: e.sunrise, end: gEnd });
    const t11 = laDate(ymd, 11 * 60), t15 = laDate(ymd, 15 * 60);
    const mEnd = new Date(Math.max(t11.getTime(), gEnd.getTime() + 60 * 60000)), dEnd = new Date(Math.min(Math.max(t15.getTime(), mEnd.getTime() + 60 * 60000), gStart.getTime() - 30 * 60000));
    out.push({ kind: "morning", start: gEnd, peak: mid(gEnd, mEnd), end: mEnd });
    if (dEnd > mEnd) out.push({ kind: "midday", start: mEnd, peak: mid(mEnd, dEnd), end: dEnd });
    const aStart = dEnd > mEnd ? dEnd : mEnd; if (gStart > aStart) out.push({ kind: "afternoon", start: aStart, peak: mid(aStart, gStart), end: gStart });
    out.push({ kind: "sunset", start: gStart, peak: e.sunset, end: sunsetEnd });
    out.push({ kind: "bluePM", start: sunsetEnd, peak: civK, end: mid(civK, astK) });
    const nf = nightFor(p, ymd); if (nf) out.push(nf);
  }
  const res = out.filter(w => w.end.getTime() > now && w.start.getTime() < now + (hours || 40) * 36e5).sort((a, b) => a.start - b.start)
    .map(w => (!GOLDK.has(w.kind) && w.kind !== "night" && w.start.getTime() < now) ? { ...w, peak: new Date(Math.max(w.peak.getTime(), now + 15 * 60000)), live: true } : (w.start.getTime() < now ? { ...w, live: true } : w));
  return (__winCache[key] = res);
}
function wTitle(w) {
  if (w.kind === "night") { const d = dayWord(w.start); return w.live ? "Tonight (now)" : d === "Today" ? "Tonight" : d + " night"; }
  return w.live ? `${KNAME[w.kind]} (now)` : `${dayWord(w.peak)} ${KNAME[w.kind].toLowerCase()}`; }

/* ---------- sky scoring ---------- */
const CMP = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
function cmp(az) { return CMP[Math.round(((az % 360) + 360) % 360 / 22.5) % 16]; }
function dayWindow(p) {
  const now = new Date(), e = dayEvents(p, laYMD(now)); if (!e.sunrise || !e.goldStartPM) return null;
  if (now < new Date(e.sunrise.getTime() + 30 * 60000) || now > new Date(e.goldStartPM.getTime() - 60 * 60000)) return null;
  const c = hourAt(nearestPt(p, 60), new Date(now.getTime() + 30 * 60000)); if (!c || (c.cc < 70 && c.pop < 40)) return null;
  return { kind: "day", start: now, peak: new Date(now.getTime() + 30 * 60000), end: e.goldStartPM };
}
/* ---------- sunset/sunrise gap: is there a clear slot under the clouds toward the sun? ----------
   The light that paints clouds overhead at sunset travels in almost flat from the horizon, passing over
   ~40–260 km of ground. Low cloud anywhere along that path (or thick mid cloud far out) blocks it and the
   colour never comes. So for each place we sample the forecast along the sun's bearing at 40/80/130/190/260 km. */
const HZ_KM = [40, 80, 130, 190, 260];
let HZN = store.get("hzn", null);
function hzAnchors() { if (!WX) return []; const near = WX.pts.filter(q => km(LOC, q) < 140).sort((a, b) => km(LOC, a) - km(LOC, b)).slice(0, 7);
  return [{ id: "me", lat: LOC.lat, lon: LOC.lon }, ...near.filter(q => q.id !== "me" && km(LOC, q) > 15)]; }
async function loadHorizon(force) {
  const an = hzAnchors(); if (!an.length) return false; const key = locKey() + "|" + an.length;
  if (!force && HZN && HZN.key === key && Date.now() - HZN.at < 60 * 60000) return false;
  const day = laYMD(new Date()), paths = [];
  for (const a of an) { const e = dayEvents(a, day); for (const [kind, t] of [["sunrise", e.sunrise], ["sunset", e.sunset]]) { if (!t) continue;
    const az = sunPos(t, a.lat, a.lon).az; paths.push({ id: a.id, lat: a.lat, lon: a.lon, kind, az, pts: HZ_KM.map(k => dest(a, az, k)) }); } }
  const flat = paths.flatMap(p => p.pts);
  try { const r = await omFetch("https://api.open-meteo.com/v1/forecast?latitude=" + flat.map(p => p.lat.toFixed(2)).join(",") + "&longitude=" + flat.map(p => p.lon.toFixed(2)).join(",") +
      "&hourly=cloud_cover_low,cloud_cover_mid&forecast_days=3&timeformat=unixtime&timezone=GMT");
    let j = await r.json(); if (!Array.isArray(j)) j = [j]; let k = 0;
    for (const p of paths) p.h = p.pts.map(() => { const x = j[k++].hourly; return { t: x.time, low: x.cloud_cover_low, mid: x.cloud_cover_mid }; });
    HZN = { at: Date.now(), key, paths: paths.map(({ pts, ...p }) => p) }; store.set("hzn", HZN); return true;
  } catch (e) { return false; }
}
function hzBlock(p, w) {
  if (!HZN || !GOLDK.has(w.kind)) return null; let best = null, bd = 60;
  for (const q of HZN.paths) if (q.kind === w.kind) { const d = km(p, q); if (d < bd) { bd = d; best = q; } } if (!best) return null;
  const ts = w.peak.getTime() / 1000, at = h => { let bi = -1, d0 = 1e12; h.t.forEach((x, i) => { const d = Math.abs(x - ts); if (d < d0) { d0 = d; bi = i; } }); return d0 <= 5400 ? bi : -1; };
  let block = 0, worst = null;
  best.h.forEach((h, i) => { const bi = at(h); if (bi < 0) return; const kmI = HZ_KM[i];
    const b = Math.max(h.low[bi] || 0, kmI >= 130 ? (h.mid[bi] || 0) * 0.6 : 0); if (b > block) { block = b; worst = kmI; } });
  // Within 3 h of the event, blend in the latest GOES scan along the same path (western US only)
  const g = typeof fd === "function" && fd("goes_grid"), lead = (w.peak - Date.now()) / 36e5; let sat = null;
  if (g && g.d9 && lead > -0.5 && lead < 3 && Date.now() - new Date(g.obs) < 50 * 60000) {
    // 0-3 h nowcast (pipeline/nowcast.py): once moving the grid along its measured cloud motion has beaten leaving it
    // still (graded against airport reports), look upstream by the time from the scan to the event
    const lh = (w.peak - new Date(g.obs)) / 36e5, mvOn = g.advect && g.mv && lh > 0;
    const cell = q => { let x = (q.lon - g.w) / g.d, y = (g.n - q.lat) / g.d;
      if (mvOn) { const b = g.mv_block || 16, r = g.mv[Math.floor(y / b)], v = r && r[Math.floor(x / b)]; if (v) { x -= v[0] * lh; y -= v[1] * lh; } }
      x = Math.floor(x); y = Math.floor(y); return x < 0 || y < 0 || x >= g.nx || y >= g.ny ? null : +g.d9[y * g.nx + x] * 10 + 5; };
    const v = HZ_KM.map(k => cell(dest(best, best.az, k))); if (v.every(x => x != null)) sat = Math.round(Math.max(...v.map((x, i) => HZ_KM[i] >= 190 ? x * 0.6 : x)));
  }
  // satellite share: fitted per lead against airport reports at sunrise/sunset once there are enough pairs (pipeline/nowcast.py blend), else fixed
  if (sat != null) { const bl = g.blend && g.blend[String(Math.min(3, Math.max(1, Math.round(lead))))], wS = bl && bl.w != null ? bl.w : lead < 1 ? 0.7 : 0.5; return { block: Math.round(wS * sat + (1 - wS) * block), worst, sat, fc: Math.round(block) }; }
  return { block: Math.round(block), worst };
}
let __skyMemo = {}, __skyMemoAt = 0;
function skyAt(p, w) {
  const pt = nearestPt(p, 60); if (!pt) return null;
  const sp = sunPos(w.peak, p.lat, p.lon), probeP = dest(p, sp.az, 90), probePt = nearestPt(probeP, 75, pt && pt.id);
  const memoAt = wxVer() + "|" + (HZN ? HZN.at : 0);
  if (__skyMemoAt !== memoAt) { __skyMemo = {}; __skyMemoAt = memoAt; }
  const mk = pt.id + "|" + (probePt ? probePt.id : "") + "|" + w.kind + "|" + w.peak.getTime();
  if (__skyMemo[mk] !== undefined) return __skyMemo[mk];
  return (__skyMemo[mk] = skyCalc(p, w, pt, sp, probePt));
}
function skyCalc(p, w, pt, sp, probePt) {
  const c = hourAt(pt, w.peak); if (!c) return null; const pc = hourAt(probePt, w.peak);
  const canvas = Math.round(Math.max(c.mid, c.high * 0.9)), cirrus = c.mid < 30 && c.high >= 70;
  // a sheet of thin high cloud with little mid cloud still lights up if the light can get under it
  const fl = TUNE.canvasFloor;
  let f = canvas < 10 ? fl : canvas <= 70 ? fl + (1 - fl) * Math.min(1, (canvas - 10) / 40) : cirrus ? 0.85 : Math.max(0.2, 1 - (canvas - 70) / 30 * 0.8);
  // broken low cloud (fair-weather cumulus) often lights up from below; only a solid low deck shuts the light out
  // with a graded low-deck chance (modelpick.js, c.pDeck) the deck penalty is weighed by it instead of a 75% cut-off
  const lowF = c.pDeck != null ? c.pDeck * TUNE.lowDeck + (1 - c.pDeck) * (c.low >= 45 ? TUNE.lowBroken : 1) : c.low >= 75 ? TUNE.lowDeck : c.low >= 45 ? TUNE.lowBroken : 1;
  const hz = hzBlock(p, w);
  const block = hz ? hz.block : pc ? Math.max(pc.low, pc.mid * 0.6) : null, g = block == null ? 1 : block <= 30 ? 1 : block <= 60 ? 0.72 : 0.38;
  let q = Math.round(100 * f * lowF * g); if (c.pop >= 60) q = 8;
  // fog: forecast visibility under 3 km in a morning window, and only up to FOG_LEAD_H ahead. Tested against airport
  // reports at sunrise (tools/fogrule.py, Nov 19, 12 days, 75 stations): same day this caught 67% of fog with 60% of
  // calls right; the old rule's "humid and calm" half added mostly false alarms (51% right). A day ahead no rule had
  // skill (15% caught, 26% right), so later fog is only mentioned, never scored.
  // Where the dawn fog model (pipeline/fognat.py, feed fognat.json) has beaten both climatology and this rule in its
  // region, on held-out and live dawns, its yes/no call replaces the rule for that dawn (fogModelAt, app/feed.js).
  const fm = AMK.has(w.kind) && typeof fogModelAt === "function" ? fogModelAt(p, w) : null;
  const fogWx = AMK.has(w.kind) && (fm ? fm.p >= fm.thr : c.vis < 3000), fogNear = (w.peak - Date.now()) / 36e5 <= FOG_LEAD_H;
  const fog = fogWx && fogNear;
  const why = [];
  if (fm && fogNear) { if (fog) why.push(`fog model: ${Math.round(fm.p * 100)}% chance of fog at dawn (${fm.id} airport, ${Math.round(fm.km)} km; tested better than the visibility forecast here)`);
    else if (c.vis < 3000) why.push(`fog model: only ${Math.round(fm.p * 100)}% chance of fog at dawn, although visibility is forecast low (the model has done better here)`); }
  if (fogWx && !fogNear) why.push("fog possible (fog forecasts this far ahead often miss)");
  if (c.pop >= 60) why.push(`${c.pop}% chance of rain`);
  else {
    if (!GOLDK.has(w.kind)) why.push(c.cc >= 80 ? `overcast (${c.cc}%)` : c.cc >= 30 ? `${c.cc}% cloud` : `mostly clear (${c.cc}%)`); else if (canvas >= 15 && canvas <= 75) why.push(`${canvas}% mid/high cloud to catch color`); else if (canvas < 15) why.push(c.low >= 60 ? `low cloud deck (${c.low}%), little high cloud to catch color` : `mostly clear overhead (${c.cc}%)`); else why.push(cirrus ? `thin high cloud overhead (${c.high}%): it can glow if the light gets under it` : `thick cloud overhead (${c.cc}%)`);
    if (c.low >= 45 && !why.some(x => /low cloud deck/.test(x))) why.push(`${c.low}% low cloud`);
    const side = w.kind === "sunset" ? "west" : "east";
    if (hz && hz.sat != null) why.push(hz.sat <= 30 ? `satellite now: the path toward the ${side} is open` : `satellite now: cloud along the path toward the ${side} (${hz.sat}%)`);
    if (hz && GOLDK.has(w.kind)) why.push(block <= 30 ? `clear gap toward the ${side}: light can get under the clouds` : block <= 60 ? `patchy cloud toward the ${side} (${block}%): the light may break through` : `cloud ${fmtKm(hz.worst)} ${side} (${block}%) will likely block the light`);
    else if (block != null && GOLDK.has(w.kind)) why.push(block <= 30 ? `clear horizon toward the ${side}` : `cloud on the ${side}ern horizon (${block}%)`);
  }
  const prev = [1, 2, 3].map(k => hourAt(pt, new Date(w.peak.getTime() - k * 36e5))).filter(Boolean);
  const prevPop = Math.max(0, ...prev.map(x => x.pop)), prevRain = prev.reduce((a, x) => a + (x.precip || 0), 0);
  const mode = c.pop >= 40 && c.tf <= 34 ? "snow" : c.pop >= 60 ? "rain" : (prevPop >= 60 || prevRain >= 1) && c.pop < 40 && c.cc < 90 ? "clearing" : fog ? "fog" : c.pop >= 30 ? "showers" : c.wind >= 18 ? "wind" : c.cc <= 15 ? "clear" : c.cc >= 85 ? "overcast" : "color";
  if (mode === "clearing") { q = Math.min(100, q + 20); why.unshift("rain clearing just before: light breaking through"); }
  // Measured (tools/rainbowtruth.py, Dec 1): on 447 Commons rainbow photos this hourly rule fired 1.8x as often at the
  // photo hour as at the same hour on the 12 days around it (14% vs 7.7%, ERA5; 1.7x on held-out years). Real but modest skill.
  // rainbows: showers around and sun breaking through, sun under 42 degrees. Shower days average ~99% cloud in hourly
  // data even when the sun keeps breaking out (Round Lake double rainbow, Nov 18), so sun breaks are judged by minutes of
  // sunshine in the hour, falling back to cloud cover only when that isn't available.
  const sunBreaks = c.sun != null ? c.sun >= 600 : c.cc < 90;
  const showery = mode === "showers" || mode === "clearing" || [80, 81, 82, 95].includes(c.code) || (c.pop >= 25 && c.precip > 0);
  const rainbow = showery && sp.alt > -1 && sp.alt < 42 && sunBreaks, rbDir = cmp((sp.az + 180) % 360);
  if (rainbow) why.push(`showers with a low sun: rainbow about 2x likelier than usual (modeled), look ${rbDir}`);
  if (mode === "snow") why.unshift(`snow likely (${fmtTemp(c.tf)})`);
  return { ...c, q, fog, canvas, block, hzWorst: hz && hz.worst, why, probe: probePt && probePt.n, mode, rainbow, rbDir, kind: w.kind };
}
function verdict(sk) {
  if (!sk) return { cls: "poor", txt: "No forecast yet" };
  if (BLUEK.has(sk.kind)) {
    if (sk.fog) return { cls: "fog", txt: "Fog: glowing lights, silhouettes, go above it for a sea of cloud" };
    if (sk.mode === "rain" || sk.mode === "snow") return { cls: "mid", txt: "Wet: city lights doubled in the streets, light trails" };
    if (sk.cc <= 30) return { cls: "good", txt: `Clear: deep blue sky${sk.kind === "bluePM" ? " and the Belt of Venus to the east" : " and alpenglow on the peaks"}` };
    if (sk.cc >= 85) return { cls: "mid", txt: "Overcast: city lights, bridges and light trails" };
    return { cls: "good", txt: "Broken cloud: blue sky with texture over the lights" };
  }
  if (DAYK.has(sk.kind)) {
    if (sk.fog) return { cls: "fog", txt: "Fog burning off: forests, silhouettes and layers" };
    if (sk.mode === "snow") return { cls: "good", txt: "Snow: clean forests and falls" };
    if (sk.mode === "rain") return { cls: "mid", txt: "Rain: waterfalls, wet forest, moody mist" };
    if (sk.mode === "clearing") return { cls: "good", txt: "Clearing: dramatic clouds and light breaking through" };
    if (sk.rainbow) return { cls: "good", txt: `Showers and sun: rainbow about 2x likelier than usual (modeled), look ${sk.rbDir}` };
    if (sk.cc >= 75) return { cls: "mid", txt: "Overcast: even light for waterfalls, forests and birds" };
    if (sk.cc >= 30) return { cls: "mid", txt: "Broken cloud: cloud shadows on the ridges" };
    return { cls: "poor", txt: sk.kind === "midday" ? "Clear midday: hard light. Shade, forests, black and white" : "Clear: crisp side light, long shadows" };
  }
  if (sk.fog) return { cls: "fog", txt: "Fog likely in the lowlands: go above it" };
  if (sk.mode === "snow") return { cls: "good", txt: "Snow: fresh snow on forests and falls" };
  if (sk.mode === "rain") return sk.kind === "day" ? { cls: "mid", txt: "Rain: waterfalls, wet forest, moody mist" } : { cls: "poor", txt: `Rain at ${sk.kind}: little color. ` + ((() => { const near = SPOTS.filter(s => !tooFar(s)), c = near.filter(s => s.cats.includes("city")).length; return c >= 6 && c >= near.length * 0.25; })() ? "Wet city lights at blue hour are the best bet" : "Try storm surf, waterfalls or moody forest instead") };
  if (sk.mode === "clearing") return { cls: "good", txt: "Storm clearing: dramatic light odds" };
  if (sk.rainbow) return { cls: "good", txt: `Showers and low sun: rainbow about 2x likelier than usual (modeled), look ${sk.rbDir}` };
  if (sk.mode === "wind") return { cls: "mid", txt: `Windy (${fmtWind(sk.wind)}): skip reflections, try streaking clouds` };
  if (sk.q >= 70) return { cls: "good", txt: "Strong color odds" };
  if (sk.q >= 45) return { cls: "good", txt: "Good color odds" };
  if (sk.cc <= 15) return { cls: "mid", txt: "Clear: clean light, peaks and alignments" };
  if (sk.cc >= 85) return { cls: "mid", txt: GOLDK.has(sk.kind) ? `Little ${sk.kind} color likely. The score is for soft overcast light: waterfalls, forest and birds` : "Overcast: soft light for waterfalls and birds" };
  return { cls: "mid", txt: "Fair: some color possible" };
}
const FOG_LEAD_H = 18;   // fog is scored only this many hours ahead (see skyAt)
function lowlandFog(w) { const sk = skyAt(HOME, w) || skyAt(LOC, w); return !!(sk && sk.fog && sk.pop < 40); }

/* ---------- events ---------- */
function wildlifeNow(s, t) {
  const md = mmdd(t || new Date()); const out = [];
  (D.WEVENTS || []).forEach(ev => { if (!ev.spots || !ev.spots.includes(s.id)) return;
    (ev.windows || []).forEach(win => { if (inRange(md, win.from, win.to)) out.push({ ev, peak: win.peak && inRange(md, win.peak[0], win.peak[1]) }); }); });
  return out;
}
let ALIGN_CACHE = null;
function alignEvents() {
  if (ALIGN_CACHE) return ALIGN_CACHE;
  const out = [];
  (D.ALIGN || []).forEach(a => { const v = D.VANT[a.v], tg = D.TARGETS[a.tk]; if (!v || !tg) return;
    out.push({ t: new Date(a.t), spot: v.spot, body: a.b, rising: !!a.r, illum: a.i, what: `${a.b === "sun" ? "Sun" : "Moon"} ${a.r ? "rises" : "sets"} behind ${tg.name}`, from: v.name }); });
  Object.entries(D.PEAKCAL || {}).forEach(([k, rows]) => { const [id, pk] = k.split("|"); const sid = Object.keys(D.PEAK_OF || {}).find(x => D.PEAK_OF[x] === id) || id;
    rows.forEach(r => out.push({ t: new Date(r[0]), spot: byId[sid] ? sid : id, body: r[1] === "s" ? "sun" : "moon", rising: !!r[2], illum: r[3], what: `${r[1] === "s" ? "Sun" : "Moon"} ${r[2] ? "rises" : "sets"} behind ${pk === "Hood" ? "Mt. Hood" : pk === "Adams" ? "Mt. Adams" : "Mt. St. Helens"}`, from: (byId[sid] || byId[id] || {}).name })); });
  Object.entries(D.STREET_OF || {}).forEach(([sid, list]) => list.forEach(([k, lbl]) => (D.STREETCAL[k] || []).forEach(r =>
    out.push({ t: new Date(r[0]), spot: sid, body: r[1] === "s" ? "sun" : "moon", rising: !!r[2], illum: r[3], what: `${r[1] === "s" ? "Sun" : "Moon"} ${r[2] ? "rises" : "sets"} straight down the street`, from: lbl }))));
  const seen = new Set();
  ALIGN_CACHE = out.filter(e => byId[e.spot] && (e.body === "sun" || (e.illum || 0) >= 40)).sort((a, b) => a.t - b.t).filter(e => { const k = e.spot + laYMD(e.t) + e.what; if (seen.has(k)) return false; seen.add(k); return true; })
    .filter((e, i, arr) => !arr.slice(0, i).some(o => o.body === e.body && Math.abs(o.t - e.t) < 5 * 6e4 && byId[o.spot] && byId[e.spot] && km(byId[o.spot], byId[e.spot]) < 2));
  return ALIGN_CACHE;
}
function alignOn(s, w) { if (DAYK.has(w.kind)) return null; const d0 = w.start.getTime() - 40 * 60000, d1 = w.end.getTime() + 40 * 60000; return alignEvents().find(e => e.spot === s.id && e.t >= d0 && e.t <= d1); }
function roadStatus(s, t) {
  const d = t || new Date(), md = mmdd(d), mine = (D.SEASONAL_ROADS || []).filter(x => x.spots.includes(s.id));
  // The researched, sourced rules (config/access_rules.json) decide the dates when they cover this spot.
  if (typeof closedRule === "function" && fd("access_rules")) {
    const src = accessRules(s.id).filter(r => r.type === "closed" || r.type === "open_only");
    if (src.length) { const r = closedRule(s.id, d); if (!r) return null;
      return mine[0] ? { ...mine[0], text: r.text } : { id: "rule", spots: [s.id], level: "closed", short: reopenText(r), title: "Seasonal closure", text: r.text }; }
  }
  return mine.find(x => inRange(md, x.from, x.to)) || null;
}
function showersSoon(days) {
  const now = new Date(), out = [];
  (D.SHOWERS || []).forEach(sh => { for (let k = 0; k <= days; k++) { const t = new Date(now.getTime() + k * 864e5); if (mmdd(t) === sh.peak) out.push({ sh, t }); } });
  return out;
}

/* ---------- spot scoring ---------- */
const FLOODLIT = new Set(["multnomah", "willamette-falls-overlook", "vista-house", "bridge-of-gods", "hood-river-bridge", "astoria-column", "maryhill-museum"]);
const LIGHTTRAILS = new Set(["cape-horn-lookout", "womens-forum", "rocky-butte", "pittock", "council-crest", "scout-broughton-bridge-hood", "hawthorne-bridge", "eastbank-esplanade", "portland-tram", "rowena", "maryhill-loops", "cascade-locks"]);
function sessionFits(ses, kind) {
  if (ses === "both") return true;
  if (ses === "dusk") return kind === "sunset" || kind === "bluePM";
  if (ses === "owl") return kind === "sunset" || kind === "bluePM" || kind === "afternoon";
  if (ses === "dawn") return kind === "blueAM" || kind === "sunrise";
  if (ses === "morning") return kind === "sunrise" || kind === "morning";
  if (ses === "day" || ses === "tide") return DAYK.has(kind);
  return false;
}
function moonEvent(s, w) {
  const e = dayEvents(s, laYMD(w.peak)), lo = w.start.getTime() - 20 * 60000, hi = w.end.getTime() + 25 * 60000;
  for (const [t, rise] of [[e.moonrise, true], [e.moonset, false]]) { if (!t || t.getTime() < lo || t.getTime() > hi) continue;
    const m = moonPos(rise ? addMin(t, 20) : addMin(t, -20), s.lat, s.lon); if (m.illum < 0.45) continue; return { t, rise, az: m.az, illum: m.illum }; }
  return null;
}
function blueParts(s, w, sk, parts, why) {
  const m = sk.mode, wet = m === "rain" || m === "snow", has = k => s.cats.includes(k);
  if (has("city") || has("historic")) { let v = has("city") ? 70 : 48;
    if (WETCITY.has(s.id) && (wet || sk.precip > 0 || m === "clearing")) { v += 14; why.push("wet pavement doubles the lights"); }
    else if (wet && !WETCITY.has(s.id)) { v = 46; why.push("rain softens the distant lights"); }
    if (sk.cc <= 40 && !wet) { v += 5; why.push("deep blue sky behind the lights"); }
    parts.push(v); }
  if (LIGHTTRAILS.has(s.id)) { parts.push(wet ? 60 : 72); why.push("car light trails against the blue"); }
  if (FLOODLIT.has(s.id)) { parts.push(76); why.push("floodlights balance with the sky now"); }
  if (has("reflection")) { const calm = sk.wind <= 4; parts.push(wet ? 30 : calm ? 72 : 46); if (calm && !wet) why.push("calm water mirrors the blue"); }
  if ((has("mountain") || has("vista")) && !wet) { const v = sk.cc <= 30 ? 66 : sk.cc <= 70 ? 50 : 26; parts.push(v); if (sk.cc <= 30) why.push(w.kind === "bluePM" ? "Belt of Venus and earth shadow opposite the sunset" : "alpenglow on the peaks before sunrise"); }
  if (has("coast") && !wet) { parts.push(60); why.push("long exposures turn the surf to mist"); }
  if (has("waterfall") && !FLOODLIT.has(s.id)) parts.push(24);
  if (has("night") || has("aurora")) parts.push(sk.cc <= 30 ? 52 : 30);
  if (s.cats.some(c => LIFE.includes(c))) { let v = 30; const wl = wildlifeNow(s, w.peak);
    const f = wl.find(x => sessionFits(x.ev.session, w.kind)); if (f) { v = f.peak ? 78 : 64; why.unshift(`${f.ev.icon || ""} ${f.ev.name}: ${w.kind === "bluePM" ? "fly-in at dusk" : "fly-out at first light"}`.trim()); }
    if (FOG_ABOVE.includes(s.id)) v = Math.max(v, 30);
    parts.push(wet ? v - 12 : v); }
  if (FOG_ABOVE.includes(s.id) && w.kind === "blueAM" && sk.pop < 50 && lowlandFog(w)) { parts.push(88); why.unshift("above the fog: a blue sea of cloud"); }
  const me = moonEvent(s, w);
  if (me && !wet && sk.cc < 80 && s.cats.some(c => ["mountain", "vista", "coast", "reflection", "city", "alignment"].includes(c))) {
    const faces = me.rise ? s.light !== "sunset" : s.light !== "sunrise";
    if (faces) { parts.push(Math.max(...parts, 55) + 14); why.unshift(`${Math.round(me.illum * 100)}% moon ${me.rise ? "rises" : "sets"} ${fmtT(me.t)}, ${cmp(me.az)}`); } }
  const al = alignOn(s, w); if (al && al.body === "moon" && !wet && sk.cc < 80) { parts.push(Math.max(...parts, 60) + 15); why.unshift(`${al.what} ${fmtT(al.t)}`); }
  if (!parts.length) parts.push(22);
}
function dayParts(s, w, sk, parts, why) {
  const m = sk.mode, wet = m === "rain" || m === "snow", has = k => s.cats.includes(k), k = w.kind, cc = sk.cc;
  const over = cc >= 75 || m === "overcast" || m === "fog" || m === "showers", broken = cc >= 30 && cc < 75, clear = cc < 30 && !wet;
  if (has("waterfall")) { const v = wet ? 86 : over ? 84 : broken ? 56 : 30; parts.push(v); why.push(wet ? "rain: no glare, saturated moss" : over ? "overcast: no harsh highlights on the water" : clear ? "harsh sun on the water; look for a shaded canyon" : "patchy sun: wait for a cloud"); }
  if (has("fallcolor")) { const v = wet ? 74 : over ? 78 : clear && k !== "midday" ? 64 : 46; parts.push(v); why.push(over || wet ? "wet or overcast leaves glow" : clear && k !== "midday" ? "side light through the leaves" : "flat overhead light on the leaves"); }
  if (has("garden") || has("wildflowers")) { let v = wet ? 52 : over ? 70 : k === "morning" ? 62 : k === "midday" ? 40 : 50; if (sk.wind >= 12) { v -= 15; why.push("wind will blur flowers"); } else if (k === "morning" && !wet) why.push("calm morning: dew and still flowers"); parts.push(v); }
  if (s.cats.some(c => LIFE.includes(c))) { let v = k === "morning" ? 60 : k === "midday" ? 36 : 46; if (wet) v -= 15; if (over && !wet) v += 4;
    const wl = wildlifeNow(s, w.peak), f = wl.find(x => sessionFits(x.ev.session, k));
    if (f) { v += f.peak ? 26 : 14; why.unshift(`${f.ev.icon || ""} ${f.ev.name}${f.peak ? " at peak" : " in season"}`.trim()); }
    else if (k === "morning") why.push("morning: birds still active");
    if (s.id === "bonney-butte" && k !== "morning" && !wet) { v = Math.max(v, 70); why.unshift("midday thermals: raptors stream past the ridge"); }
    parts.push(v); }
  if (has("mountain") || has("vista")) { let v;
    if (wet) v = 14; else if (m === "clearing") { v = 72; why.unshift("clearing after rain: clouds breaking around the ridges"); }
    else if (broken && sk.pop < 40) { v = 56; why.push("cloud shadows sweep the ridges"); }
    else if (clear) { v = k === "midday" ? 30 : 48; why.push(k === "midday" ? "flat overhead light; try black and white" : "crisp, low-haze side light"); }
    else v = 26;
    if (has("mountain") && clear && sk.vis > 30000 && k === "morning") { v += 6; why.push("clear, dry air: peaks sharp"); }
    if (sk.rainbow) { v += 20; why.unshift(`showers and sun: rainbow about 2x likelier than usual (modeled), look ${sk.rbDir}`); }
    parts.push(v); }
  if (has("reflection")) { const v = !wet && sk.wind <= 3 ? (k === "morning" ? 62 : 44) : 26; parts.push(v); if (v >= 44) why.push(`calm (${fmtWind(sk.wind)}): clouds mirrored`); }
  if (has("coast")) { let v = wet ? (sk.wind >= 18 ? 64 : 36) : over ? 54 : 40; if (wet && sk.wind >= 18) why.push(`${fmtWind(sk.wind)}: storm surf`); parts.push(v); }
  if (has("geology")) { const v = clear ? (k === "midday" ? 34 : 58) : over ? 42 : 46; if (clear && k !== "midday") why.push("raking side light on the rock"); parts.push(v); }
  if (has("historic")) parts.push(over ? 48 : 38);
  if (has("city")) parts.push(over ? 30 : 24);
  if (FOG_ABOVE.includes(s.id) && k === "morning" && sk.pop < 50 && lowlandFog(w)) { parts.push(80); why.unshift("fog burning off below: layers and rays"); }
  if (!parts.length) parts.push(22);
}
function fitFor(s, w) {
  if (s.closed) return null;
  const road = roadStatus(s, w.peak); if (road && road.level === "closed") return null;
  const why = [], sk = skyAt(s, w), month = +laYMD(w.peak).slice(5, 7);
  const has = list => s.cats.some(c => list.includes(c));
  let parts = [];
  if (w.kind === "night") {
    if (!has(NIGHT) && !s.cats.includes("mountain")) return null;
    const pt = nearestPt(s, 60), c = hourAt(pt, w.peak); let v = c ? (c.cc <= 15 ? 92 : c.cc <= 40 ? 62 : c.cc <= 70 ? 30 : 10) : 40;
    if (c) why.push(c.cc <= 15 ? "clear sky" : c.cc <= 40 ? "some cloud" : "cloudy");
    if (w.dark) why.push(`moon-free ${fmtT(w.dark.s)}–${fmtT(w.dark.e)}`); else { v *= 0.6; why.push(`${Math.round(w.illum * 100)}% moon up all night`); }
    parts.push(has(NIGHT) ? v : v * 0.7);
    if (!w.dark && w.illum >= 0.7 && c && c.cc <= 30 && c.pop < 40 && s.cats.some(k => ["mountain", "waterfall", "vista", "coast"].includes(k))) { parts.push(56); why.unshift("bright moon: moonlit landscape with stars"); }
  } else if (BLUEK.has(w.kind)) {
    if (!sk) return { n: 40, why: [wxMiss()], sk: null };
    blueParts(s, w, sk, parts, why);
  } else if (DAYK.has(w.kind)) {
    if (!sk) return { n: 40, why: [wxMiss()], sk: null };
    if (has(NIGHT) && !s.cats.some(k => !NIGHT.includes(k))) return null;
    dayParts(s, w, sk, parts, why);
  } else {
    if (!sk) return { n: 40, why: [wxMiss()], sk: null };
    const m = sk.mode, wet = m === "rain" || m === "snow", dayW = false;
    if (has(SKY)) { let v = sk.q;
      if (wet) { v = 12;
        if (WETCITY.has(s.id)) { v = dayW ? 34 : 66; why.push("wet streets mirror city lights at blue hour"); }
        if (s.cats.includes("coast") && sk.wind >= 15) { v = Math.max(v, 68); why.push(`${fmtWind(sk.wind)} wind: storm surf`); }
        if (m === "snow" && (s.cats.includes("mountain") || s.cats.includes("vista"))) { v = Math.max(v, 58); why.push("fresh snow on the trees"); }
      } else {
        if (s.cats.includes("mountain")) { if (sk.cc <= 40) { v += 12; why.push("peaks likely out"); } else if (sk.low + sk.mid >= 120) { v -= 18; why.push("peaks may be in cloud"); } }
        if (!s.cats.includes("coast") && s.cats.some(c => ["vista", "mountain", "geology"].includes(c)) && !wet && (sk.cc >= 85 || (sk.block != null && sk.block >= 80)) && v < 25) { v = 25; why.push("flat light: moody, even light on the view"); }
        if (s.cats.includes("coast") && (sk.cc >= 85 || (sk.block != null && sk.block >= 80)) && v < 30) { v = 30; why.push("flat light: long exposures of the surf and rocks"); }
        if (s.cats.includes("reflection")) { if (sk.wind <= 3) { v += 8; why.push(`calm (${fmtWind(sk.wind)}): reflections`); } else if (sk.wind >= 15) { v -= s.cats.includes("coast") ? 5 : 15; why.push(s.cats.includes("coast") ? "windy: no glassy wet-sand reflections" : "too windy for reflections"); } }
        if (sk.rainbow && s.cats.some(c => ["vista", "mountain", "coast", "reflection"].includes(c))) { v += 12; why.push(`rainbow about 2x likelier (modeled): look ${sk.rbDir}`); }
      }
      if (dayW && m !== "clearing") v = Math.min(v, 30);
      parts.push(v); }
    // clear or nearly clear golden hour: the sky itself is plain, but warm low light rakes across the land (cliffs, forest,
    // fields) and peaks glow. Credited when the sun's path is open and no low deck is in the way.
    const LAND = ["vista", "mountain", "geology", "reflection", "coast", "fallcolor", "forest", "historic"];
    if ((w.kind === "sunrise" || w.kind === "sunset") && !wet && s.cats.some(c => LAND.includes(c)) && sk.low < 45 && sk.cc <= 60 && (sk.block == null || sk.block <= 60)) {
      let v = TUNE.clearLight * (sk.cc <= 30 ? 1 : 0.85);
      if (s.cats.includes("mountain")) { v += TUNE.alpenglow; why.push(w.kind === "sunrise" ? "clear: first light and alpenglow on the peaks" : "clear: alpenglow on the peaks after sunset"); }
      else why.push("clear: warm, low light across the land");
      parts.push(v); }
    if (has(SOFT)) { const wf = s.cats.includes("waterfall"), fc = s.cats.includes("fallcolor"), gd = s.cats.includes("garden"); let v;
      if (m === "rain") { v = wf ? 88 : fc ? 76 : gd ? 60 : 42; why.push(wf ? "rain: no glare, saturated moss (bring a lens cloth)" : fc ? "wet leaves glow under overcast" : "rain"); }
      else if (m === "snow") { v = wf ? 76 : fc ? 62 : 40; why.push(wf ? "snow on the rocks around the falls" : "snow"); }
      else if (["showers", "overcast", "fog"].includes(m) || (sk.cc >= 70 && sk.low + sk.mid >= 60)) { v = wf ? 84 : 74; why.push("soft overcast light"); }
      else if (sk.cc >= 70) { v = wf ? 70 : 62; why.push("thin high cloud: gentle, even light"); }
      else v = sk.cc >= 40 ? 60 : 38;
      if (w.kind === "sunrise" || w.kind === "sunset") {
        if (fc && !wet && sk.cc < 70) { v = Math.max(v, 66); why.push("low sun backlights the leaves"); }
        else if (s.cats.includes("wildflowers") && !wet && sk.cc < 70) { v = Math.max(v, 64); why.push("low warm light on the flowers"); }
        else { v = Math.min(v, wf ? 42 : 50); if (!s.cats.some(c => LIFE.includes(c) || (SKY.includes(c) && c !== "city"))) why.unshift(wet ? (w.kind === "sunrise" ? "rain at dawn: wait for full daylight" : "light fades fast in the rain; go earlier in the day") : wf ? "waterfalls shoot best in daytime shade or overcast, not at " + w.kind : "soft-light subject: better in daytime"); }
      }
      if (sk.wind >= 15 && (s.cats.includes("wildflowers") || fc)) { v -= 10; why.push("wind will blur leaves and flowers"); }
      parts.push(v); }
    if (has(LIFE)) { let v = 48 + (w.kind === "sunrise" ? 8 : 3); if (sk.wind <= 6) v += 4; if (sk.pop >= 60) v -= 18;
      const wl = wildlifeNow(s, w.peak); if (sk.mode === "snow") v -= 5; if (dayW) v -= 4;
      if (wl.length) { const pk = wl.find(x => x.peak), ses = wl[0].ev.session;
        const fits = ses === "both" || ses === "owl" && w.kind === "sunset" || (ses === "dawn" || ses === "morning") && w.kind === "sunrise" || ses === "dusk" && w.kind === "sunset";
        v += (pk ? 24 : 12) * (fits ? 1 : 0.3); why.unshift(`${wl[0].ev.icon || ""} ${wl[0].ev.name}${pk ? " at peak" : " in season"}${fits ? "" : " (better at another time of day)"}`.trim()); }
      if (typeof SCORE_V !== "undefined" && SCORE_V === 2 && UI.group !== "life" && lifeLed(s)) v *= 0.6;   // v2: animals are not the light; outside Wildlife a wildlife spot competes on its view (any spot, researched or not)
      if (w.kind === "sunrise" && s.cats.includes("birds") && sk.tf <= 38 && sk.wind <= 4 && UI.group === "life") { v += 6; why.push(`${fmtTemp(sk.tf)} and calm: breath plumes on singing birds`); }
      parts.push(v); }
    if (FOG_ABOVE.includes(s.id) && sk.pop < 50 && lowlandFog(w)) { parts.push(93); why.unshift("should be above the fog"); }
    else { const fa = (((typeof fd === "function" && fd("fogabove")) || {}).spots || {})[s.id], hit = fa && fa.find(x => Math.abs(new Date(x.t) - w.peak) < 100 * 6e4);
      if (hit && sk.pop < 50 && (w.peak - Date.now()) / 36e5 <= FOG_LEAD_H) { const m = v => METRIC() ? `${v} m` : `${Math.round(v * 3.281 / 10) * 10} ft`; parts.push(hit.p + 10); why.unshift(`should be above the fog: tops near ${m(hit.top)}, you're at ${m(hit.elev)}`); } }
    const al = alignOn(s, w);
    if (al) { if (wet || m === "overcast" || (sk.block != null && sk.block > 60)) why.push(`${al.what} ${fmtT(al.t)}, likely hidden by cloud`);
      else { parts.push(Math.max(...parts, 60) + 18); why.unshift(`${al.what} ${fmtT(al.t)}`); } }
    if (!parts.length) parts.push(GOLDK.has(w.kind) && sk ? Math.round(25 + 0.4 * sk.q) : 40);   // landmarks etc.: golden light still depends on the sky
  }
  let n = Math.max(...parts);
  if (s.months && !s.months.includes(month)) { n *= 0.45; why.push("out of season"); }
  const side = AMK.has(w.kind) ? "sunrise" : PMK.has(w.kind) ? "sunset" : null;
  // a famous view whose terrain "faces away" is usually shot with the sun behind you: warm light on the subject (Tunnel View at sunset)
  const famous = (s.score || 0) >= 12 || (s.views || 0) >= 40000 || (s._stand && s._stand.u >= 4) || seedFame(s) >= 7;   // any spot, by the data
  if (famous && side && GOLDK.has(w.kind) && (s.light === "blocked" || ((s.light === "sunrise" || s.light === "sunset") && s.light !== side))) why.push("sun behind you: warm light on the view");
  else if (side && !s.cats.some(c => LIFE.includes(c)) && (GOLDK.has(w.kind) || BLUEK.has(w.kind)) && (s.light === "sunrise" || s.light === "sunset") && s.light !== side) { n = GOLDK.has(w.kind) ? n * TUNE.faceAway : n - 6; why.push(`faces ${s.light === "sunrise" ? "east: a sunrise spot" : "west: a sunset spot"}`); }
  // starter spots: terrain says which way they open up (pipeline/seedlight.py)
  // Measured Nov 20 (Commons photo history, 287 spots with a horizon profile and >= 20 photo days; share of photo days
  // at sunset): terrain 5 deg or more toward the sun x0.75 (95% 0.58-0.93) vs under 2 deg; "blocked" x0.74; facing the
  // other way x0.90 (0.80-1.02; was x0.55). Small horizon differences under 2 deg made no difference. The +4 for an
  // open view stays: both groups compared (facing the sun, open both ways) had it, so the test says nothing about it.
  if (side && GOLDK.has(w.kind)) {   // every spot (hand-researched ones too): data, not origin
    const hzSun = s.hzp ? s.hzp[((Math.round(sunPos(w.peak, s.lat, s.lon).az) % 360) + 360) % 360] / 10 : null, dir = side === "sunrise" ? "east" : "west";
    if (hzSun != null && hzSun >= 2) { if (!famous) { n *= 1 - (1 - TUNE.blocked) * clamp((hzSun - 2) / 4, 0, 1); why.push(`terrain ${Math.round(hzSun)}° high toward the sun: it goes behind the hills early`); } }
    else if (hzSun == null && s.light === "blocked") { if (!famous) { n *= TUNE.blocked; why.push("hills block the low sun here"); } }
    else if ((s.hz || !s.seed) && (s.light === side || s.light === "both")) { n += 4; why.push(`open view toward the ${dir}`); }
    const K = kindOf(s), KW = /bridge|landmark/.test(K) ? 0.85 : K === "waterfall" ? 0.85 : K === "refuge" ? 0.85 : 1; n *= KW;
   // big areas: the pin is just the middle of them   // bridges, landmarks and falls are better at blue hour or in soft light
  }
  if (BLUEK.has(w.kind) && /bridge|landmark|lighthouse/.test(kindOf(s))) n += 5;
  if (w.kind !== "night" && !BLUEK.has(w.kind) && s.light === "night") n -= 25;
  n *= capFor(w, s);   // by sun height for daytime windows
  // starter spots all share the same sky, so let how notable a place is (Wikipedia links, photos) break ties
  // fame: at golden and blue hour the known natural views should rise (Cadillac Mountain over an unnamed lookout); not for landmarks, birding hotspots or refuges
  const v2 = typeof SCORE_V !== "undefined" && SCORE_V === 2 && w.kind !== "night" && UI.group !== "life";   // v2 applies fame as a multiplier (score2.js)
  if (!v2) { const fm = seedFame(s); n += fm * ((GOLDK.has(w.kind) || BLUEK.has(w.kind)) && UI.group !== "life" && !/landmark|hotspot|refuge|bridge/.test(s.kind) ? 2 : 1); }
  if (GENERIC_NAME.test(s.name) && (GOLDK.has(w.kind) || BLUEK.has(w.kind))) n *= 0.8;
  // flat light everywhere (thick overcast or rain at a golden hour): the well-known views are still the best bet, so fame counts double
  if (!v2 && GOLDK.has(w.kind) && sk && (sk.cc >= 85 || sk.block >= 80) && UI.group !== "life" && !/landmark|hotspot|refuge|bridge/.test(s.kind)) n += Math.max(0, seedFame(s));   // also when distant cloud blocks the sun
  // (no bonus for being hand-researched: scoring is data driven, Eric Nov 16)
  // big areas (parks, wildernesses): the pin is just the middle of them, not a place to stand
  if ((/^seed-r/.test(s.id) || /^(grand canyon|.* (wilderness|national forest|national park|national monument|recreation area|preserve))$/i.test(s.name)) && UI.group !== "life") n *= 0.7;
  // starter summits: often no trail (buttes inside canyons, remote peaks). Trust them only when people actually photograph from there
  if (s.kind === "peak" && !(s.pop >= 12) && s.effort !== "road") n *= s.pop != null ? 0.65 : 0.8;
  // lookout towers: real fire lookouts are great; city observation towers are often rides or closed - trust them when people photograph from them
  if (kindOf(s) === "cave" && (GOLDK.has(w.kind) || BLUEK.has(w.kind))) n *= 0.5;   // a cave mouth is no sunrise/sunset spot (starter data marks caves "both")
  if (s.kind === "lookout" && !(s.pop >= 10) && /garden|park|fair|amusement|six flags|ride|plaza/i.test(s.name)) n *= 0.5;
  // an eBird hotspot named just for a town ("Jackson", "Moab") covers the whole town: no place to go
  if (s.kind === "hotspot" && !/[:(]|park|lake|pond|marsh|refuge|reserve|preserve|trail|river|creek|bay|beach|island|wetland|slough|sanctuary|garden|area|point|dam|canyon|meadow|lagoon|reservoir|springs?\b|woods|forest|ranch|farm|center|road|loop|overlook/i.test(s.name)) n *= 0.4;
  // refuges and wildlife areas are for animals, not sunrise/sunset views (outside Wildlife, unless a season event is on)
  if (kindOf(s) === "refuge" && UI.group !== "life" && GOLDK.has(w.kind) && !why.some(x => /at peak|staging|migration|\brut\b|run in season|in bloom now/.test(x))) n *= 0.6;
  if (s.kind === "hotspot" && UI.group !== "life" && !why.some(x => /at peak|staging|migration|\brut\b|run in season|in bloom now/.test(x))) n *= GOLDK.has(w.kind) ? 0.55 : 0.65;   // a season event, not just routine sightings
  if (road) { n -= 10; why.push(road.short || road.title); }
  return { n: Math.round(clamp(n, 0, 100)), why, sk };
}
function rankFor(w, filter) {
  const now = Date.now(), list = [];
  for (const s of SPOTS) { if ((filter && !filter(s)) || !inGroup(s) || tooFar(s)) continue;
    const f = fitFor(s, w); if (!f) continue;
    const d = driveMin(s), walk = WALK[s.effort] || 15, leave = new Date((w.kind === "night" ? (w.dark ? w.dark.s : w.start) : w.peak).getTime() - (d + walk) * 60000);
    const reachable = now + (d + walk * 0.5) * 60000 < w.end.getTime();
    if (!reachable) continue;
    list.push({ s, f, d, leave, r: (typeof SCORE_V !== "undefined" && SCORE_V === 2 && w.kind !== "night" && UI.group !== "life" ? f.n * (1 - TUNE.distance * Math.min(1, d / Math.max(1, maxTravel())))   /* inside the chosen range distance is only a tie-breaker: at most -10% at the edge */ : f.n - d * 0.28) + (UI.group === "water" && s.cats[0] === "waterfall" ? 8 : 0) });   // Waterfalls filter: the falls themselves first
  }
  // Spots showing the same score: the one made for this light first, then the more photographed one (MEASURED, spot
  // photographers), then the exact score. Dec 11 testers: Acadia's top 6 all read 67, ordered by spot id. Roadmap 7.10.
  const ev = /sunrise|morning/.test(w.kind) ? "sunrise" : /sunset|evening/.test(w.kind) ? "sunset" : null, ph = fd("spotphotos");
  const tie = x => (ev && (x.s.light === ev || x.s.light === "both") ? 2 : 0) + Math.min(1, ((ph && ph.spots && ph.spots[x.s.id]) || [0])[0] / 30);
  list.forEach(x => { x.tk = tie(x); });
  return list.sort((a, b) => (Math.round(b.r) - Math.round(a.r)) || (b.tk - a.tk) || (b.r - a.r) || (a.s.id < b.s.id ? -1 : a.s.id > b.s.id ? 1 : 0));
}

/* ---------- rendering: light strip ---------- */
function stripSvg(p, wins) {
  const t0 = Date.now() - 1 * 36e5, span = 36 * 36e5, W = 360, H = 46, x = t => (t - t0) / span * W;
  let rects = "", prev = null, px = 0;
  for (let i = 0; i <= 144; i++) { const t = t0 + i * span / 144, a = sunPos(new Date(t), p.lat, p.lon).alt;
    const c = a > 6 ? "var(--day)" : a > -1 ? "var(--golden)" : a > -6 ? "var(--blue)" : "var(--night)";
    if (c !== prev) { if (prev) rects += `<rect x="${px.toFixed(1)}" y="8" width="${(x(t) - px + .6).toFixed(1)}" height="20" fill="${prev}"/>`; prev = c; px = x(t); } }
  rects += `<rect x="${px.toFixed(1)}" y="8" width="${(W - px).toFixed(1)}" height="20" fill="${prev}"/>`;
  let marks = ""; wins.forEach((w, i) => {
    if (i === UI.focus) { const a = clamp(x(w.start.getTime()), 0, W), b = clamp(x(w.end.getTime()), 0, W); if (b > a) marks += `<rect x="${a.toFixed(1)}" y="5" width="${(b - a).toFixed(1)}" height="26" fill="none" stroke="var(--ink)" stroke-width="2" rx="3"/>`; }
    if (!GOLDK.has(w.kind)) return; const xx = x(w.peak.getTime()); if (xx < 0 || xx > W) return;
    marks += `<text class="lbl" x="${clamp(xx, 22, W - 22)}" y="44" text-anchor="middle">${w.kind === "sunrise" ? "↑" : "↓"} ${fmtT(w.peak).replace(" ", "")}</text>`; });
  const nx = x(Date.now());
  return `<div class="strip" aria-hidden="true"><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" style="height:56px">${rects}${marks}<line class="now" x1="${nx}" x2="${nx}" y1="2" y2="34"/><text class="lbl" x="${nx + 3}" y="6" style="font-size:10px">now</text></svg></div>`;
}
// one tappable line on the main screen; the bars open underneath (they used to push the first spot below the fold)
function skyLine(sk) {
  if (!sk) return "";
  const p = v => Math.round(v) + "%";
  return `<details class="skyd"><summary>Cloud here: high ${p(sk.high)}, mid ${p(sk.mid)}, low ${p(sk.low)}${sk.block != null ? `, toward the light ${p(sk.block)}` : ""}</summary>${skyBars(sk)}</details>`;
}
function skyBars(sk) {
  if (!sk) return "";
  const row = (lbl, v, cls) => `<span>${lbl}</span><span class="bar ${cls || ""}"><i style="width:${clamp(v, 0, 100)}%"></i></span><span>${Math.round(v)}%</span>`;
  return `<div class="sky">${row("High cloud", sk.high)}${row("Mid cloud", sk.mid)}${row("Low cloud", sk.low, "low")}${sk.block != null ? row("Horizon", sk.block, "low") : ""}</div>`;
}
function scoreCls(n) { return n >= 70 ? "s-hi" : n >= 45 ? "s-mid" : "s-lo"; }
// Night list essentials on the card itself (roadmap 7.9; was only on the spot page): darkness class and the Milky Way
// core window at this spot (above 10 deg in full darkness; field.js), remembered per spot and night.
const __mwMemo = new Map();
function mwText(s, w) {
  if (typeof coreWindow !== "function") return "";
  const ymd = laYMD(w.start), k = s.id + "|" + ymd + "|" + TZ; if (__mwMemo.has(k)) return __mwMemo.get(k);
  let t = ""; try { const cw = coreWindow(s, ymd, dayEvents(s, ymd)); t = cw.none ? "Milky Way core not up in the dark" : `Milky Way core ${fmtT(cw.a)}–${fmtT(cw.b)}`; } catch (e) { noteErr("mw window", e); }
  if (__mwMemo.size > 2000) __mwMemo.clear(); __mwMemo.set(k, t); return t;
}
function nightEssentials(x, w) { return [x.f.sqm != null && typeof bortleLabel === "function" ? bortleLabel(x.f.sqm) + " sky" : "", mwText(x.s, w)].filter(Boolean).join(" · "); }
// aurora at your latitude from the Kp forecast: a rule of thumb (ESTIMATED), the aurora's edge moving ~2.2 deg of
// latitude per Kp step (about 55 N at Kp 5, 46 N at Kp 9 in the US); seen low on the north horizon ~5 deg beyond it
function auroraAtLat(lat) {
  const kp = Math.max((typeof LIVE !== "undefined" && LIVE.kpNow && Date.now() - LIVE.kpNow.at < 3 * 36e5) ? LIVE.kpNow.kp : 0, KP && KP.max || 0);
  if (!kp) return ""; const edge = 66 - 2.2 * kp;
  return `Aurora: Kp ${kp.toFixed(1)} forecast; ${lat >= edge ? "likely visible here" : lat >= edge - 5 ? "possible low on the northern horizon" : "not at your latitude"} (estimate)`;
}
function pickRow(x, w) {
  const nw = !haveWx(), leave = x.leave, soon = !nw && leave - Date.now() < 3 * 36e5;
  return `<button class="pick" data-spot="${x.s.id}">${nw ? `<span class="score s-none" title="No score until the forecast is in" aria-label="no score yet">–</span>` : `<span class="score ${scoreCls(x.f.n)}">${x.f.n}</span>`}
    <span><b>${esc(x.s.name)}</b><small class="cat">${esc(((D.CATS || {})[primaryCat(x.s)] || {}).label || "")}</small><small>${esc(x.f.why.slice(0, 2).join("; ") || x.s.region)}</small>${w && w.kind === "night" ? `<small class="nightess">${esc(nightEssentials(x, w))}</small>` : ""}</span>
    <span class="drive">${fmtDur(x.d)}<small>${soon ? (leave < Date.now() ? "leave now" : "leave " + fmtT(leave)) : esc(x.s.region.split(" · ")[0])}</small></span></button>`;
}

/* ---------- Now ---------- */
function primaryCat(s) { return s.cats.find(c => c !== "alignment") || s.cats[0]; }
function diversify(list, n) { const out = [], used = new Set();
  for (const x of list) { if (out.length >= n) break; const c = primaryCat(x.s);
    if (!out.length || (!used.has(c) && x.r >= out[0].r - 15)) { out.push(x); used.add(c); } }
  for (const x of list) { if (out.length >= n) break; if (!out.includes(x)) out.push(x); }
  return out.sort((a, b) => b.r - a.r); }
const PLAN_HOURS = 168;   // a week ahead, so Monday can plan the weekend (days 6-7 are rough)
const KSHORT2 = { blueAM: "Blue hour", sunrise: "Sunrise", morning: "Morning", midday: "Midday", afternoon: "Afternoon", sunset: "Sunset", bluePM: "Blue hour", night: "Night" };
function winDay(w) { return laYMD(w.kind === "night" ? w.start : w.peak); }
function dayTab(ymd) { const y = laYMD(new Date()); if (ymd === y) return "Today"; if (ymd === addDays(y, 1)) return "Tomorrow";
  return new Date(ymd + "T12:00:00").toLocaleDateString("en-US", { weekday: "short" }); }
const TOPS_QUIET_MS = 3000;
let __tops3 = [], __topsKey = "", __tops = [], __topsJob = 0, __topsDone = new Set(), __topsOne = null, __topsR = [];   // __topsR: each window's top 25 (moments.js week timeline reads it, no second ranking)
function windowTops(all) {   // best spot per window, cached per forecast/feed state
  const k = all.length + "|" + SPOTS.length + "|" + (all[0] && all[0].start.getTime()) + "|" + wxVer() + "|" + (window.FEED && FEED.m ? FEED.m.gen : "") + "|" + Object.keys(SAVED).length + "|" + LOC.lat + "|" + UI.group + "|" + PREFS.travel + maxTravel() + "|" + (HZN ? HZN.at : 0);
  if (k !== __topsKey) {
    // The day you're looking at is ranked now; the rest of the week fills in, in slices of ~30 ms between frames,
    // then one redraw. A full week in one go (~50 rankings) froze a phone for 2-8 s each time data arrived.
    const same = __tops.length === all.length, old = __tops, old3 = __tops3;
    __tops = all.map((x, i) => same ? old[i] : null); __tops3 = all.map((x, i) => same ? old3[i] || 0 : 0); const oldR = __topsR; __topsR = all.map((x, i) => same ? oldR[i] || null : null); __topsKey = k;
    __topsDone = new Set();
    const one = __topsOne = i => { __topsDone.add(i); const r = rankFor(all[i]); __tops3[i] = r.length ? Math.round(r.slice(0, 3).reduce((a, y) => a + y.f.n, 0) / Math.min(3, r.length)) : 0; __tops[i] = r[0] || null; __topsR[i] = r.slice(0, 25); };
    const day = UI.day || winDay(all[clamp(UI.focus, 0, all.length - 1)]), rest = [];
    all.forEach((w, i) => { if (i === UI.focus || winDay(w) === day) one(i); else rest.push(i); });
    // the rest of the week starts 3 s after data stops arriving (each arrival used to restart it: ~1 s a window on
    // a slow phone, so the phone computed for 30 s); a tapped day is ranked on the spot (click handler below)
    clearTimeout(__topsJob);
    if (rest.length) { const job = k, step = () => { if (__topsKey !== job) return; const t0 = performance.now();
        while (rest.length && performance.now() - t0 < 30) { const i = rest.shift(); if (!__topsDone.has(i)) one(i); }
        if (rest.length) __topsJob = setTimeout(step, 0); else render(); };
      __topsJob = setTimeout(step, TOPS_QUIET_MS); }
  }
  return __tops;
}
function chipTime(w) { return w.kind === "night" ? (w.dark ? fmtT(w.dark.s) : "all night") : w.live ? "now" : fmtT(GOLDK.has(w.kind) ? w.peak : w.start); }
function plannerHtml(all, tops) {
  const days = [...new Set(all.map(winDay))];
  if (!UI.day || !days.includes(UI.day)) UI.day = winDay(all[UI.focus]);
  const dayBest = d => !haveWx() ? 0 : Math.max(0, ...all.map((w, i) => winDay(w) === d ? (__tops3[i] || 0) : 0));   // top-3 average: the best single spot hits 100 most days near home
  const alertAt = (window.upcoming ? upcoming() : []).map(a => new Date(a.at).getTime());
  const bests = days.map(dayBest), top = Math.max(...bests), star = bests.filter(x => x >= top - 4).length === 1 ? days[bests.indexOf(top)] : null;   // mark the best day when it clearly stands out
  let h = `<div class="planner" id="planner"><div class="daytabs" role="tablist">${days.map(d => { const n = dayBest(d);
    return `<button class="daytab" role="tab" data-day="${d}" aria-selected="${d === UI.day}"><span>${d === star ? "★ " : ""}${dayTab(d)}</span><small class="${n ? scoreCls(n) : "s-none"}">${n || "–"}</small></button>`; }).join("")}</div>`;
  const idx = all.map((w, i) => i).filter(i => winDay(all[i]) === UI.day);
  // a sunrise/sunset under solid cloud can still score well (waterfalls, birds), but it isn't a colourful sunrise: say so
  const soft = i => { const w = all[i]; if (!GOLDK.has(w.kind)) return false; const k = skyAt(LOC, w); return !!(k && k.cc >= 85 && k.low + k.mid >= 60); };   // thin high cloud alone can still light up
  const bestOf = i => tops[i] && !soft(i) ? tops[i].f.n : 0;
  const best = Math.max(0, ...idx.map(bestOf));
  const bestI = idx.find(i => bestOf(i) === best), nBest = idx.filter(i => bestOf(i) === best).length;   // one "best" chip, and none when all tie
  h += `<div class="winchips">${idx.map(i => { const w = all[i], t = tops[i], n = t && haveWx() ? t.f.n : 0;
    const flag = alertAt.some(x => x >= w.start.getTime() && x < w.end.getTime());
    return `<button class="winchip${i === UI.focus ? " on" : ""}" data-focus="${i}" aria-pressed="${i === UI.focus}"><span class="wk">${KSHORT2[w.kind]}${flag ? ` <i class="adot" title="alert"></i>` : ""}</span><span class="wt">${chipTime(w)}${soft(i) ? " · ☁ soft" : ""}</span><span class="score sm ${scoreCls(n)}">${n || "–"}</span>${n && n === best && i === bestI && nBest < idx.length ? `<span class="wbest">best</span>` : ""}</button>`; }).join("")}</div></div>`;
  return h;
}
/* A list that stays put (Nov 18, load profile: the top cards were replaced 2-3 times in the first 15 s on a phone).
   Until the main data is in (forecast for the current points, spot tiles) the list shows placeholder cards, at most
   LIST_HOLD_MS. After that the top picks keep their order for this window, filter and place while later data only
   updates their scores; when the order would change, a pill offers it. Any choice you make (window, day, filter,
   place) starts a fresh list. Display only: the ranking itself (rankFor) is unchanged. */
const LIST_HOLD_MS = 3500, LIST_NOWX_MS = 12000;
let __listOk = false, __pin = null, __listHold = 0, __listHoldCap = 0;
function listReady(ranked) {
  if (__listOk) return true;
  // spot tiles: wait for the tile index too (before it loads, "no tiles cover this place" looked true and the list showed early)
  const tiles = typeof SEED === "undefined" || (SEED.idxDone && !SEED.busy && (SEED.n > 0 || !(typeof seedCovers === "function" && seedCovers())));
  // the forecast and nearby tiles are enough: the second forecast fetch (adding far cluster points) only nudges far
  // spots, and if that changes the top picks the pill offers it
  // core data too: on a return visit it lands ~0.1 s after the forecast and adds the planner tabs above the list
  // late data (airport reports, calibration, HRRR) and the eager feeds (the alert line above the list) too, so neither
  // changes the cards or pushes them once shown
  const late = (typeof lateSettled !== "function" || lateSettled()) && (typeof FEED === "undefined" || FEED.eager);
  // the 3.5 s cap only once the forecast is in: without it every card said "forecast loading" and grew a line when it
  // came (first visit, forecast at 7.1 s, picks moved 110-190 px, Nov 19); with no forecast at all, the list shows at 12 s
  const wx = !!(WX && WX.pts), cap = wx ? LIST_HOLD_MS : LIST_NOWX_MS, age = Date.now() - BOOT.t0;
  if ((wx && tiles && BOOT.core && late && drivesReady(ranked || [])) || age > cap) __listOk = true;
  else if (!__listHold || __listHoldCap !== cap) { clearTimeout(__listHold); __listHoldCap = cap; __listHold = setTimeout(() => { __listHold = 0; render(); }, Math.max(50, cap - age)); }
  return __listOk;
}
const pinKeyFor = w => [w.kind, w.start.getTime(), UI.group, locKey(), PREFS.travel, maxTravel()].join("|");
function pinned(top, ranked, key) {   // returns { top, moved }: the shown order if it still holds, else the new one
  const fresh = () => { __pin = { key, ids: top.map(x => x.s.id), wx: haveWx(), at: Date.now() }; return { top, moved: false }; };
  if (!__pin || __pin.key !== key) return fresh();
  // 7.3: a list first shown without a forecast (placeholders, no scores) sorts itself when the forecast arrives instead
  // of keeping a light-only order behind "tap to re-sort" (lowest first, Dec 11-12 tests). Only then: also re-sorting
  // in the first seconds after that moved the picks 4 times in the Moab load profile.
  if (__pin.wx !== haveWx()) return fresh();
  const by = new Map(ranked.map(x => [x.s.id, x])), keep = __pin.ids.map(id => by.get(id));
  if (keep.some(x => !x) || keep.length !== top.length) { __pin = { key, ids: top.map(x => x.s.id) }; return { top, moved: false }; }   // a pick left the list: show the new one
  return { top: keep, moved: keep.some((x, i) => x !== top[i]) };
}
const skelRows = n => `<ul class="picks skel" aria-busy="true" aria-label="Finding the best spots">${Array.from({ length: n }, () => `<li><div class="pick"><span class="score">&nbsp;</span><span><b>&nbsp;</b><small>&nbsp;</small></span><span class="drive">&nbsp;<small>&nbsp;</small></span></div></li>`).join("")}</ul>`;
function renderNow() {
  const el = $("#v-now"); const all = allWindows(LOC, PLAN_HOURS);
  if (!all.length) { el.innerHTML = `<p class="empty">Working out the light…</p>`; return; }
  UI.focus = clamp(UI.focus, 0, all.length - 1);
  const w = all[UI.focus], tops = windowTops(all);
  const sk = w.kind === "night" ? null : skyAt(LOC, w), v = w.kind === "night" ? null : verdict(sk);
  const ranked = rankFor(w), fresh3 = diversify(ranked, 3), ready = listReady(ranked);
  const pin = ready && fresh3.length ? pinned(fresh3, ranked, pinKeyFor(w)) : { top: fresh3, moved: false };
  const top = pin.top; let more = ranked.filter(x => !top.includes(x)).slice(0, 7), moreMoved = false;
  if (__pin && ready) {   // the open "more options" list keeps its order too (it re-ranked silently under the reader)
    if (!UI.more || !__pin.more) __pin.more = more.map(x => x.s.id);
    else { const by = new Map(ranked.map(x => [x.s.id, x])), kept = __pin.more.map(id => by.get(id)).filter(x => x && !top.includes(x));
      const nm = [...kept, ...more.filter(x => !kept.includes(x))].slice(0, 7); moreMoved = nm.some((x, i) => x !== more[i]); more = nm; } }
  const timeTxt = !GOLDK.has(w.kind) && w.kind !== "night" ? `${fmtT(w.start)}–${fmtT(w.end)}` : w.kind === "night" ? (w.dark ? `${fmtT(w.dark.s)}–${fmtT(w.dark.e)} moon-free` : `Moon ${Math.round(w.illum * 100)}% all night`) : `${fmtT(w.peak)} · golden ${fmtT(w.start)}–${fmtT(w.end)}`;
  if ((tops[UI.focus] || null) !== (ranked[0] || null) && (!tops[UI.focus] || !ranked[0] || tops[UI.focus].f.n !== ranked[0].f.n)) tops[UI.focus] = ranked[0] || null;
  let h = plannerHtml(all, tops);
  h += `<div class="window" id="winDetail"><div class="wtitle"><h2>${wTitle(w)}</h2><span class="when">${w.live ? "until " + fmtT(w.end) : fmtIn(w.kind === "night" && w.dark ? w.dark.s : w.start)}</span></div>
    <p class="muted wtime">${timeTxt}</p>`;
  if (v) h += `<p class="verdict ${v.cls}">${v.txt}</p><p class="why">${esc(sk ? sk.why.join(", ") : (WX ? "No forecast for this place." : loadWx.retry ? "The forecast service is busy; trying again in a few seconds…" : "Loading the forecast…"))}</p>${skyLine(sk)}`;
  else { const c = hourAt(nearestPt(LOC, 60), w.peak); h += `<p class="verdict ${c && c.cc <= 20 ? "good" : "mid"}">${c ? (c.cc <= 20 ? "Clear and dark enough for stars" : c.cc <= 50 ? "Partly cloudy: gaps for stars" : "Cloudy: skip the stars") : "Forecast doesn't reach this far yet"}</p>
    <p class="muted">${esc([mwText({ id: "loc", lat: LOC.lat, lon: LOC.lon }, w) + (mwText({ id: "loc", lat: LOC.lat, lon: LOC.lon }, w) ? " here" : ""), auroraAtLat(LOC.lat)].filter(Boolean).join(". "))}</p>
    <button class="chip" data-v="sky" style="margin:4px 0 8px">Night sky details: Milky Way, moon, planets ›</button>`; }
  // the headline is for where you are; say so (under the picks, so it can't push them down when it appears late)
  let forHere = "";
  // say so when the top pick is somewhere with different weather
  { const t0 = top[0] || ranked[0]; if (t0 && km(LOC, t0.s) > 25) {
      if (w.kind === "night") { const here = hourAt(nearestPt(LOC, 60), w.peak), there = typeof nightCloud === "function" ? nightCloud(t0.s, w) : null;   // sky.js loads after this file
        if (here && there && Math.abs(here.cc - there.cc) >= 30) forHere = `<p class="why forhere">The headline above is for here. At ${esc(t0.s.name)}: ${there.cc <= 20 ? "clear" : there.cc <= 50 ? "partly cloudy" : "cloudy"} (${Math.round(there.cc)}% cloud).</p>`; }
      else if (v && t0.f.sk) { const vt = verdict(t0.f.sk); if (vt.cls !== v.cls) forHere = `<p class="why forhere">The headline above is for here. At ${esc(t0.s.name)}: ${esc(vt.txt.split(". ")[0])}.</p>`; } } }
  if (pin.moved || moreMoved) h += `<button class="resort" id="resortBtn">Updated picks · tap to re-sort</button>`;  h += !ready ? skelRows(3) : top.length ? `<ul class="picks">${top.map(x => `<li>${pickRow(x, w)}</li>`).join("")}</ul>` : `<p class="empty">${typeof SEED !== "undefined" && SEED.busy ? "Still finding spots near you…" : !WX ? "Waiting for the forecast…" : w.kind === "night" && (() => { const c = hourAt(nearestPt(LOC, 60), w.peak); return c && c.cc > 60; })() ? "Too cloudy tonight for the night-sky spots. Try another night above." : UI.group !== "all" && !SPOTS.some(s => groupTest[UI.group] && groupTest[UI.group](s) && !tooFar(s)) ? `No ${(GROUPS.find(g => g[0] === UI.group) || [, "matching"])[1].toLowerCase()} spots within your travel limit here yet. Tap Show all above, or allow more travel time in Settings.` : "No spots you can reach in time. Pick a later window above, or allow more travel time in Settings."}</p>`;
  if (ready) h += forHere;
  if (more.length && ready) h += UI.more ? `<ul class="picks" style="border-top:0">${more.map(x => `<li>${pickRow(x, w)}</li>`).join("")}</ul>` : `<button class="more" id="moreBtn">${more.length} more options</button>`;
  h += `</div>`;
  h += `<p class="muted scorenote">Scores compare across windows: a midday 50 is a decent midday, a sunset 50 is a weak sunset. Days 3–7 use fewer forecast models, so treat them as rough.</p>`;
  h += specialsHtml();
  el.innerHTML = h;
  const ids = ranked.slice(0, 40).map(x => x.s.id);
  if ((!atHome() || LOC.src === "gps") && PREFS.travel !== "walk") { const L = maxTravel(), near = SPOTS.filter(s => km(LOC, s) < 160).sort((a, b) => km(LOC, a) - km(LOC, b));
    const edge = near.filter(s => { const e = driveMin(s); return e > L * 0.6 && e < L * 1.6; }).sort((a, b) => (a.seed ? 1 : 0) - (b.seed ? 1 : 0) || (b.score || 0) - (a.score || 0));
    // last: the top 10 of the week's other windows (day tabs, 'Moments this week'), so their picks show a routed drive too
    // (Dec 6: a third of the week's picks at Washougal and Denver had only 1 of 4 data-depth parts, app/depth.js)
    const week = __topsR.flatMap(r => (r || []).slice(0, 10).map(x => x.s.id));
    loadDrives([...new Set([...near.slice(0, 60), ...edge.slice(0, 100)].map(s => s.id).concat(ids, week))]).then(ch => ch && render()); }
  else if (PREFS.travel !== "walk") {   // at home hand spots carry a researched drive; starter spots had only the straight-line estimate
    const week = __topsR.flatMap(r => (r || []).slice(0, 10).map(x => x.s.id)), seedIds = [...new Set(ids.concat(week))].filter(id => byId[id] && byId[id].seed);
    if (seedIds.length) loadDrives(seedIds).then(ch => ch && render()); }
  const on = el.querySelector(".winchip.on"); if (on && on.scrollIntoView) on.scrollIntoView({ block: "nearest", inline: "center" });
}
function specialsHtml() {
  const items = [], now = new Date();
  // aurora
  const atHome = km(LOC, HOME) < 60;
  if (KP && KP.max != null && KP.max >= 5) items.push(["🌌", `Aurora possible: Kp ${KP.max.toFixed(1)} forecast`, `${KP.when || ""}. ` + (atHome ? "Washougal needs about Kp 6 on camera; Trout Lake or Satus Pass about 5.5." : LOC.lat >= 44 ? "Look low on the northern horizon from somewhere dark; a phone's night mode picks up colour the eye can't see." : "This far south it will only show low on the northern horizon, if at all.")]);
  // rainy-day playbook
  { const aw = allWindows(LOC, PLAN_HOURS), w0 = aw[clamp(UI.focus, 0, aw.length - 1)] || aw[0], s0 = w0 && skyAt(LOC, w0), mo = +laYMD(w0 ? w0.peak : now).slice(5, 7);
    if (s0 && ["rain", "showers", "snow"].includes(s0.mode)) {
      const best = (cat) => { const r = rankFor(w0, s => s.cats.includes(cat))[0]; return r ? r.s : null; };
      const wf = best("waterfall"), ct = best("city"), fc = mo >= 9 && mo <= 11 ? best("fallcolor") : null;
      const ideas = [wf && `Waterfalls run biggest now; ${wf.name} is your best bet. Use 1/4–1 s and wipe the lens between frames.`,
        fc && `Wet leaves are at their most saturated: ${fc.name}. A polarizer cuts the glare off wet leaves.`,
        ct && `At blue hour, puddles and wet pavement mirror the lights. Shoot low at ${ct.name}.`,
        mo >= 10 && mo <= 11 ? (atHome ? "Mushroom season: look on mossy logs along Gorge falls trails." : "Mushroom season: look on mossy logs along shaded trails.") + " The 70–300 focuses close enough for raindrop details." : "Use the 70–300 at minimum focus for raindrops on leaves, spider webs and lichen.",
        !atHome ? "When the rain lifts, mist often hangs on hills and over water: the half hour after a shower is worth being out." : "When the rain lifts, mist hangs on the Gorge cliffs. Crown Point and Cape Horn are the classic views of it.",
        s0.mode === "snow" ? "Snow plus overcast gives the evergreens clean, graphic shapes. Overexpose +1 so the snow stays white." : ""].filter(Boolean);
      const dlab = winDay(w0) === laYMD(now) ? "" : ` for ${dayTab(winDay(w0))}`;
      items.push(["☔", (s0.mode === "snow" ? "Snow-day ideas" : "Rainy-day ideas") + dlab, ideas.join(" ")]); } }
  // NWS alerts
  (NWS && NWS.items || []).slice(0, 2).forEach(a => items.push([a.ic || "⚠️", a.headline, a.tip || a.area || ""]));
  const fa = fogAdvisoryAt(LOC); if (fa && !(NWS && NWS.items || []).some(a => /Fog/.test(a.headline))) items.push(["🌫️", `${fa.event} here until ${fmtT(new Date(fa.ends))}`, "Fog shots: valleys and water are socked in. Viewpoints above the fog may see a sea of cloud."]);
  // meteors
  showersSoon(10).forEach(({ sh, t }) => { const m = moonPos(new Date(t.getTime()), LOC.lat, LOC.lon); items.push(["☄️", `${sh.n} peak ${fmtDate(t)}`, `Up to ${sh.zhr}/hr in a dark sky. ${sh.note || ""} Moon ${Math.round(m.illum * 100)}% lit.`]); });
  // alignments within 14 days, nearest first
  const soon = alignEvents().filter(e => e.t > now && e.t - now < 14 * 864e5 && (e.body === "sun" || sunPos(e.t, byId[e.spot].lat, byId[e.spot].lon).alt < 2)).map(e => ({ e, d: driveMin(byId[e.spot]) })).filter(x => !tooFar(byId[x.e.spot])).sort((a, b) => a.e.t - b.e.t).slice(0, 4);
  soon.forEach(({ e, d }) => items.push(["🎯", `${fmtDate(e.t)} ${fmtT(e.t)}: ${e.what}`, `from ${e.from || byId[e.spot].name} · ${fmtDur(d)} ${PREFS.travel === "walk" ? "walk" : "drive"}`, e.spot]));
  // wildlife at peak
  const md = mmdd(now); (D.WEVENTS || []).forEach(ev => (ev.windows || []).forEach(win => { const sp = (ev.spots || []).map(id => byId[id]).filter(Boolean);
    if (win.peak && inRange(md, win.peak[0], win.peak[1]) && sp.some(s => km(LOC, s) < 150 && !tooFar(s))) items.push([ev.icon || "🦅", `${ev.name}: peak now`, ev.what || "", sp[0].id]); }));
  if (!items.length) return "";
  return `<div class="sect"><h3>Also worth knowing</h3>${items.map(([ic, t, p, sid]) => `<div class="item"${sid ? ` data-spot="${sid}" role="button" tabindex="0"` : ""}><b>${ic} ${esc(t)}</b>${p ? `<p>${esc(p)}</p>` : ""}</div>`).join("")}</div>`;
}

/* ---------- Spots ---------- */
function renderSpots() {
  const el = $("#v-spots"), allW = allWindows(LOC, PLAN_HOURS), w = allW[UI.focus] || allW[0]; const month = +laYMD(new Date()).slice(5, 7);
  let list = SPOTS.filter(s => !s.closed && inGroup(s)); const farN = UI.showFar ? 0 : list.filter(tooFar).length; if (!UI.showFar) list = list.filter(s => !tooFar(s));
  if (UI.inSeason && UI.group !== "saved" && UI.group !== "new") list = list.filter(s => !s.months || s.months.includes(month));
  if (UI.q) { const q = UI.q.toLowerCase(); list = list.filter(s => (s.name + " " + s.region + " " + s.cats.join(" ") + " " + (s.tip || "")).toLowerCase().includes(q)); }
  let rows = list.map(s => ({ s, f: w ? fitFor(s, w) || { n: 0, why: [] } : { n: 0, why: [] }, d: driveMin(s) }));
  if ((UI.group === "new" || UI.sort === "new") && typeof newestRank === "function") rows.sort((a, b) => newestRank(b.s) - newestRank(a.s)); else rows.sort(UI.sort === "near" ? (a, b) => a.d - b.d : UI.sort === "az" ? (a, b) => a.s.name.localeCompare(b.s.name) : (a, b) => (b.f.n - b.d * 0.28) - (a.f.n - a.d * 0.28));
  const shown = rows.slice(0, UI.limit || 40);
  el.innerHTML = `${filtNote()}<form class="search" id="spotSearch"><input id="spotQ" type="search" placeholder="Search spots, subjects, places" value="${esc(UI.q)}" aria-label="Search spots"></form>
   <div class="sortrow"><label>For <select id="whenSel" aria-label="Which light window">${whenOpts(allW)}</select></label></div>
   <div class="sortrow"><label><input type="checkbox" id="inSeason" ${UI.inSeason ? "checked" : ""}> In season</label>
     <label>Sort <select id="sortSel"><option value="best"${UI.sort === "best" ? " selected" : ""}>Best match</option><option value="near"${UI.sort === "near" ? " selected" : ""}>Closest</option><option value="az"${UI.sort === "az" ? " selected" : ""}>A–Z</option>${typeof newestRank === "function" ? `<option value="new"${UI.sort === "new" ? " selected" : ""}>Newest added</option>` : ""}</select></label></div>
   ${farN ? `<p class="filtnote">${farN} spot${farN === 1 ? "" : "s"} more than ${fmtDur(maxTravel())} ${PREFS.travel === "walk" ? "on foot" : "by car"} hidden <button class="chip" id="showFar">Show them</button></p>` : ""}
   ${shown.length ? `<ul class="picks">${shown.map(x => `<li>${pickRow({ ...x, leave: new Date(8.64e15) }, w)}</li>`).join("")}</ul>` : `<p class="empty">${UI.group === "saved" ? "Nothing saved yet. Open a spot and tap Save." : "No spots match. Clear the search or turn off In season."}</p>`}
   ${rows.length > shown.length ? `<button class="more" id="moreSpots">Show ${Math.min(40, rows.length - shown.length)} more</button>` : ""}
   ${LOG.length ? `<div class="sect"><h3>Your shot log</h3>${LOG.slice(0, 12).map(l => `<div class="item" data-spot="${l.id}" role="button" tabindex="0"><b>${esc((byId[l.id] || {}).name || l.id)}</b><p>${fmtDate(new Date(l.t))} ${fmtT(new Date(l.t))}${l.c ? " · " + esc(l.c) : ""}</p></div>`).join("")}</div>` : ""}`;
}

/* ---------- Calendar ---------- */
function renderCal() {
  const el = $("#v-cal"), now = new Date(), days = 45, ev = [];
  alignEvents().filter(e => e.t > now && e.t - now < days * 864e5).forEach(e => { const d = driveMin(byId[e.spot]); if (d <= 120) ev.push({ t: e.t, ic: e.body === "sun" ? "☀️" : "🌕", title: `${e.what}`, sub: `${e.from || byId[e.spot].name} · ${fmtT(e.t)} · ${fmtDur(d)}${e.illum ? " · " + e.illum + "% lit" : ""}`, spot: e.spot }); });
  showersSoon(days).forEach(({ sh, t }) => ev.push({ t, ic: "☄️", title: `${sh.n} meteor shower peak`, sub: `Up to ${sh.zhr}/hr. ${sh.note || ""}` }));
  for (let k = 0; k < days; k++) { const t = new Date(now.getTime() + k * 864e5), md = mmdd(t), mdPrev = mmdd(new Date(t.getTime() - 864e5));
    // wildlife seasons are hand-researched Northwest events: only when one of the event's own spots is within 200 km
    // (Dec 13 testers at Acadia saw Columbia eagles and Naches elk; roadmap 7.14)
    (D.WEVENTS || []).filter(e => (e.spots || []).some(id => byId[id] && km(LOC, byId[id]) <= 200)).forEach(e => (e.windows || []).forEach(win => {
      if (md === win.from) ev.push({ t, ic: e.icon || "🦅", title: `${e.name} season starts`, sub: e.what || "", spot: e.spots && e.spots[0] });
      if (win.peak && md === win.peak[0]) ev.push({ t, ic: e.icon || "🦅", title: `${e.name}: peak begins`, sub: e.count || e.what || "", spot: e.spots && e.spots[0] });
    }));
    const m0 = moonPos(new Date(t.getTime()), LOC.lat, LOC.lon), m1 = moonPos(new Date(t.getTime() + 864e5), LOC.lat, LOC.lon);
    // full moon: the brightest day only (two tests used to both fire: Dec 22 and 23 at Acadia)
    const mp = moonPos(new Date(t.getTime() - 864e5), LOC.lat, LOC.lon);
    if (m0.illum >= 0.95 && m0.illum > mp.illum && m0.illum >= m1.illum) ev.push({ t, ic: "🌕", title: "Full moon", sub: "Moonrise near sunset: a big moon low in the east at dusk." });
    // new moon: the darkest day (the 1.5% threshold fired ~2 days early: Jan 5 vs Jan 7, 2027)
    if (m0.illum < 0.05 && m0.illum <= mp.illum && m0.illum < m1.illum) ev.push({ t, ic: "🌑", title: "New moon", sub: "Darkest nights of the month for stars." });
  }
  ev.sort((a, b) => a.t - b.t);
  const by = {}; ev.forEach(e => { const k = laYMD(e.t); (by[k] = by[k] || []).push(e); });
  el.innerHTML = `<h2 style="font-size:26px;margin:8px 0 0">Next ${days} days</h2><p class="muted" style="margin:2px 0 0">Alignments within 2 hours of ${esc(LOC.label)}, meteor showers, wildlife seasons and moon phases.</p>` +
    (Object.keys(by).length ? Object.entries(by).map(([k, list]) => `<div class="day"><h4>${fmtDate(list[0].t)}</h4>${list.map(e => `<button class="ev"${e.spot ? ` data-spot="${e.spot}"` : ""}><span class="ic">${e.ic}</span><span><b>${esc(e.title)}</b><small>${esc(e.sub)}</small></span></button>`).join("")}</div>`).join("") : `<p class="empty">Nothing scheduled.</p>`);
}

/* ---------- Map ---------- */
let MAP = null, MAPLAYER = null;
function renderMap() {
  if (!window.L) { $("#map").innerHTML = `<p class="empty" style="padding:20px">The map needs a connection the first time it loads.</p>`; return; }
  const w = allWindows(LOC, PLAN_HOURS)[UI.focus] || allWindows(LOC, PLAN_HOURS)[0];   // the window picked in the planner
  if (!MAP) { MAP = L.map("map", { zoomControl: false }).setView([LOC.lat, LOC.lon], 9);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 17, attribution: "© OpenStreetMap" }).addTo(MAP);
    L.control.zoom({ position: "topright" }).addTo(MAP); }
  setTimeout(() => MAP.invalidateSize(), 50);
  if (MAPLAYER) MAPLAYER.remove(); MAPLAYER = L.layerGroup().addTo(MAP);
  L.circleMarker([LOC.lat, LOC.lon], { radius: 7, color: "#fff", weight: 2, fillColor: "#C98A1E", fillOpacity: 1 }).addTo(MAPLAYER).bindTooltip("You");
  const month = +laYMD(new Date()).slice(5, 7);
  SPOTS.forEach(s => { if (s.closed || !inGroup(s) || (s.months && !s.months.includes(month))) return; const f = w ? fitFor(s, w) : null; const n = f ? f.n : 0;
    const far = tooFar(s), col = far ? "#B4BEBF" : n >= 70 ? "#3D6A49" : n >= 45 ? "#C98A1E" : "#7B8A8C";
    L.circleMarker([s.lat, s.lon], { radius: far ? 4 : n >= 70 ? 8 : 6, color: "#fff", weight: far ? 1 : 1.5, fillColor: col, fillOpacity: far ? .7 : .95 }).addTo(MAPLAYER)
      .on("click", () => openSpot(s.id)); });
  $("#mapLegend").innerHTML = (UI.group !== "all" ? `${esc((GROUPS.find(g => g[0] === UI.group) || [, ""])[1])} only · ` : "") + (w ? `Colored for ${esc(wTitle(w).toLowerCase())}: <span style="color:#3D6A49">●</span> great <span style="color:#C98A1E">●</span> good <span style="color:#7B8A8C">●</span> fair` : "");
}

/* ---------- Spot sheet ---------- */
function hashStr(t) { let x = 2166136261; for (const ch of t) { x ^= ch.charCodeAt(0); x = Math.imul(x, 16777619); } return x >>> 0; }
function sentences(t) { return String(t || "").split(/(?<=[.!?])\s+(?=[A-Z0-9“"(])/).filter(Boolean); }
function pickRun(t, n, seed) { const ss = sentences(t); if (ss.length <= n) return ss.join(" "); if (n === 1) return ss[seed % ss.length];
  const i = seed % ss.length, j = (i + 1 + (seed >>> 4) % (ss.length - 1)) % ss.length; return [Math.min(i, j), Math.max(i, j)].map(k => ss[k]).join(" "); }
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function monthsTxt(ms) { if (!ms || ms.length >= 12) return "any month"; const runs = []; let st = null, pv = null;
  const sorted = ms.slice().sort((a, b) => a - b);
  sorted.forEach(m => { if (st == null) { st = pv = m; } else if (m === pv + 1) pv = m; else { runs.push([st, pv]); st = pv = m; } }); runs.push([st, pv]);
  if (runs.length > 1 && runs[0][0] === 1 && runs[runs.length - 1][1] === 12) { const f = runs.shift(); runs[runs.length - 1][1] = f[1]; }
  return runs.map(([a, b]) => a === b ? MON[a - 1] : `${MON[a - 1]}–${MON[b - 1]}`).join(", "); }
function planLine(s) {
  const bits = [], L = { sunrise: "a sunrise spot", sunset: "a sunset spot", both: "works at sunrise or sunset", overcast: "an overcast-day spot", night: "a night spot" }[s.light];
  bits.push(`${L ? L[0].toUpperCase() + L.slice(1) : "A flexible spot"}, best ${monthsTxt(s.months)}.`);
  bits.push({ road: "It's roadside, so it works on short notice when conditions line up.", short: "A short walk, so you can wait for the forecast and still make it.", hike: "It's a real hike: commit only when the forecast is solid and allow time to get there before the light.", hard: "It's strenuous: pick your day carefully and carry a headlamp for the walk out." }[s.effort] || "");
  const pv = (D.PEAKVIS || {})[(D.PEAK_OF || {})[s.id] || s.id];
  if (pv) { const vis = pv.filter(r => r[3] >= 0.3); if (vis.length) bits.push(`From here ${vis.map(r => `${r[0] === "Hood" ? "Mt. Hood" : r[0] === "Adams" ? "Mt. Adams" : r[0] === "St. Helens" ? "St. Helens" : r[0]} sits ${cmp(r[1])} at ${r[2].toFixed(1)}° up`).join(", ")}; at 300 mm that's a big peak in the frame.`); }
  const ev = (D.WEVENTS || []).filter(e => e.spots && e.spots.includes(s.id)); if (ev.length) bits.push(`Wildlife timing: ${ev.map(e => e.name + " (" + e.windows.map(w => w.from.replace("-", "/") + "–" + w.to.replace("-", "/")).join(", ") + ")").join("; ")}.`);
  if ((D.GAUGES || {})[s.id]) bits.push("Check the river gauge below: flow changes the look more than the light.");
  if ((D.TIDES || {})[s.id]) bits.push("Plan around the tide table below. A falling tide near sunset leaves wet sand that mirrors the sky.");
  return bits.filter(Boolean).join(" ");
}
function proNotes(s) {
  const P = (D.PRO || {})[s.id] || {}, seed = hashStr(s.id), cats = s.cats.filter(k => D.CRAFT && D.CRAFT[k]);
  const landCats = cats.filter(k => !LIFE.includes(k)), lifeCats = cats.filter(k => LIFE.includes(k));
  let land = P.land && P.land.length >= 90 ? P.land : (P.land ? P.land + " " : "");
  if (land.length < 90 && landCats.length) { const base = land; land = "";  { land = pickRun(D.CRAFT[landCats[0]].land, 2, seed); if (landCats[1]) land += " " + pickRun(D.CRAFT[landCats[1]].land, 1, seed >>> 3); land = base + land; } }
  let bird = P.bird && P.bird.length >= 70 ? P.bird : "";
  if (!bird && P.bird) bird = P.bird + " ";
  if (bird.length < 70 && lifeCats.length) bird = bird + pickRun(D.CRAFT[lifeCats[0]].bird, 2, seed >>> 5) + (lifeCats[1] ? " " + pickRun(D.CRAFT[lifeCats[1]].bird, 1, seed >>> 7) : "");
  else if (!bird && landCats.length && seed % 3 === 0) bird = pickRun(D.CRAFT[landCats[0]].bird, 1, seed >>> 9);
  const pool = cats.flatMap(k => D.CRAFT[k].idea || []), ideas = [...(P.idea || [])];
  for (let i = 0; i < pool.length && ideas.length < (P.idea ? 4 : 2); i++) { const x = pool[(seed + i * 7) % pool.length]; if (!ideas.includes(x)) ideas.push(x); }
  (D.IDEAS || []).filter(x => x[3] === s.id).forEach(x => ideas.unshift(`${x[1]}: ${x[2]}`));
  const longThink = P.think && P.think.length >= 90;
  return { think: longThink ? P.think : ((P.think ? P.think + " " : "") + planLine(s)), plan: longThink ? planLine(s) : "", land, bird, ideas, own: !!P.land };
}
function wxIcon(c, t, p) { const up = sunPos(t, p.lat, p.lon).alt > 0;
  if (c.pop >= 50 && c.tf <= 34) return "🌨"; if (c.pop >= 50) return "🌧"; if (c.vis < 1500) return "🌫"; if (c.cc >= 85) return "☁️"; if (c.cc >= 40) return up ? "⛅" : "☁️"; return up ? "☀️" : "🌙"; }
function hours12(s) {
  const pt = nearestPt(s, 60); if (!pt) return ""; const t0 = Math.ceil(Date.now() / 36e5) * 36e5; let cells = "";
  for (let k = 0; k < 12; k++) { const t = new Date(t0 + k * 36e5), c = hourAt(pt, t); if (!c) continue;
    cells += `<div><small>${t.toLocaleTimeString("en-US", { timeZone: TZ, hour: "numeric" }).replace(" ", "").toLowerCase()}</small><span>${wxIcon(c, t, s)}</span><small>${fmtDeg(c.tf)}</small>${c.pop >= 30 ? `<small class="pop" title="chance of rain">💧${c.pop}%</small>` : ""}</div>`; }
  return cells ? `<div class="hours" tabindex="0" role="region" aria-label="Next 12 hours here">${cells}</div>${cells.includes("💧") ? `<p class="muted" style="font-size:12px;margin:2px 0 0">💧 chance of rain that hour</p>` : ""}` : "";
}
function nightHelp(s) {
  const e = dayEvents(s, laYMD(new Date())), m = moonPos(new Date(), s.lat, s.lon), nw = nightWindow(s);
  const npf = (f, N) => Math.round((35 * N + 30 * 3.03) / f);
  const camName = typeof KITS !== "undefined" && typeof kitId === "function" ? KITS[kitId()].name : "your camera";
  if (typeof kitId === "function" && kitId() !== "fuji_xt5") return `<details><summary>Night settings for ${esc(camName)}</summary><ul class="plain"><li>Use night mode or a tripod with a 3 s timer; 10–30 s exposures pick up the Milky Way.</li><li>Tap to focus on a bright star or distant light, then lock focus (AE/AF lock).</li><li>Turn the screen brightness down and wait 20 minutes for your eyes to adjust.</li></ul></details>`;
  return `<details open><summary>Night settings for your X-T5</summary><ul class="plain">
    <li>Moon ${Math.round(m.illum * 100)}% lit${e.moonrise ? ", rises " + fmtT(e.moonrise) : ""}${e.moonset ? ", sets " + fmtT(e.moonset) : ""}.${nw && nw.dark ? ` Moon-free dark ${fmtT(nw.dark.s)}–${fmtT(nw.dark.e)}.` : ""}</li>
    <li>Pinpoint stars: 16 mm f/2.8 → ${npf(16, 2.8)} s max; 27 mm f/2.8 → ${npf(27, 2.8)} s (NPF rule at the X-T5's pixel size). ISO 3200–6400.</li>
    <li>Focus: magnify a bright star or planet in live view, focus by hand, then tape the ring.</li>
    <li>Turn on Long Exposure NR for single frames; turn it off when stacking.</li></ul></details>`;
}
// Apple Maps on iPhone/iPad/Mac, Google Maps everywhere else (maps.apple.com is a dead end on Android)
const APPLE = /iPhone|iPad|iPod|Macintosh/.test(navigator.userAgent);
function mapsUrl(lat, lon, name) { return APPLE ? `https://maps.apple.com/?daddr=${lat},${lon}&dirflg=${PREFS.travel === "walk" ? "w" : "d"}${name ? "&q=" + encodeURIComponent(name) : ""}`
  : `https://www.google.com/maps/dir/?api=1&destination=${lat},${lon}&travelmode=${PREFS.travel === "walk" ? "walking" : "driving"}`; }
// the answer people open a spot for: when is it best in the next ~40 hours, and when to leave
function bestTimeHtml(s, wins, d) {
  const now = Date.now(), WALKM = { road: 2, short: 10, hike: 30, hard: 60 }[s.effort] ?? 15;
  const sc = wins.map(w => ({ w, f: fitFor(s, w) })).filter(x => x.f && x.w.end.getTime() > now);
  if (!sc.length) return "";
  const b = sc.reduce((a, x) => x.f.n > a.f.n ? x : a);
  if (b.f.n < 25) return `<p class="besttime muted">No strong window here in the next day and a half.</p>`;
  const at = b.w.kind === "night" ? (b.w.dark ? b.w.dark.s : b.w.start) : b.w.peak, leave = new Date(at.getTime() - (d + WALKM) * 60000);
  const dw = dayWord(at), lv = leave < now ? (b.w.live ? "Go now" : "Leave now") : `Leave by ${fmtT(leave)}`, kn = (KSHORT2[b.w.kind] || b.w.kind).toLowerCase();
  const when = b.w.kind === "night" ? (dw === "Today" ? "Tonight" : `${dw} night`) : dw === "Today" ? `This ${kn}` : dw === "Tomorrow" ? `Tomorrow ${kn}` : `${dw} ${kn}`;
  return `<p class="besttime"><b class="bt-${scoreCls(b.f.n)}">${b.f.n}</b> Best next: <b>${when}</b>, ${fmtT(at)}. ${lv}.${b.f.why && b.f.why[0] ? ` <span class="muted">${esc(b.f.why[0])}</span>` : ""}</p>`;
}
function openSpot(id) {
  const s = byId[id]; if (!s) return; haptic();
  const wins = allWindows(s, 40), month = +laYMD(new Date()).slice(5, 7);
  const d = driveMin(s), pro = proNotes(s), road = roadStatus(s), pv = (D.PEAKVIS || {})[(D.PEAK_OF || {})[s.id] || s.id];
  const al = alignEvents().filter(e => e.spot === s.id && e.t > new Date()).slice(0, 4);
  const srcs = [...new Set(s.src || [])].map(k => D.SRC[k]).filter(Boolean);
  const also = (D.ALSO || {})[s.id] || [];
  const la = s.lat.toFixed(5), lo = s.lon.toFixed(5);
  const n3 = wins.map(w => { const f = fitFor(s, w); const dw = w.kind === "night" ? dayWord(w.start) : dayWord(w.peak); return `<div><small>${w.kind === "night" && dw === "Today" ? "Tonight" : ({ Today: "Today", Tomorrow: "Tmrw" })[dw] || dw.slice(0, 3)}</small><small><b class="k">${KSHORT[w.kind]}</b></small><b style="color:var(${f && f.n >= 70 ? "--moss" : f && f.n >= 45 ? "--gold" : "--muted"})">${f ? f.n : "–"}</b><small>${fmtT(GOLDK.has(w.kind) ? w.peak : w.start)}</small></div>`; }).join("");
  const wl = wildlifeNow(s);
  let h = `<h2 id="sheetTitle">${esc(s.name)}</h2><p class="sub">${esc(s.region)} · ${fmtDur(d)} ${PREFS.travel === "walk" ? "walk" : "drive"}${s.effort ? " · " + ({ road: "roadside", short: "short walk", hike: "hike", hard: "strenuous" }[s.effort]) : ""}${s.approx ? " · approximate pin" : ""}</p>
    ${bestTimeHtml(s, wins, d)}
    <div class="actions"><a class="btn primary" href="${safeUrl(mapsUrl(s.park ? s.park[0] : la, s.park ? s.park[1] : lo))}" target="_blank" rel="noopener">Directions${s.park ? " to trailhead" : ""}</a>
      <button class="btn" id="saveBtn" data-id="${s.id}">${SAVED[s.id] ? "★ Saved" : "☆ Save"}</button>
      <button class="btn" id="shotBtn" data-id="${s.id}">📷 Shot it</button>${navigator.share ? `<button class="btn" id="shareBtn" data-id="${s.id}">Share</button>` : ""}</div>
    ${hours12(s)}
    <p class="label" style="margin-bottom:0">Scores here, every window</p><div class="next3 nextw" tabindex="0" role="region" aria-label="Scores here, every window">${n3}</div>${typeof standHtml === "function" ? standHtml(s) : ""}`;
  if (road) h += `<div class="alertbox"><b>${esc(road.title)}</b><br>${esc(road.text || road.short || "")}</div>`;
  if (s.alert) h += `<div class="alertbox">${esc(s.alert)}</div>`;
  if (wl.length) h += wl.map(x => `<div class="item"><b>${x.ev.icon || ""} ${esc(x.ev.name)}${x.peak ? " — peak now" : " — in season"}</b><p>${esc(x.ev.tips || x.ev.what || "")}</p></div>`).join("");
  h += `<div class="prose">${s.why ? `<p>${esc(s.why)}</p>` : ""}<p>${esc(s.tip || "")}</p>${s.lens ? `<p><b>Lens:</b> ${esc(s.lens)}</p>` : ""}${s.pass ? `<p><b>Pass:</b> ${esc(s.pass)}</p>` : ""}</div>`;
  if (s.cats.some(c => NIGHT.includes(c))) h += nightHelp(s);
  if (s.months) h += `<p class="label">Best months</p><div class="months">${"JFMAMJJASOND".split("").map((m, i) => `<span class="${s.months.includes(i + 1) ? "on" : ""} ${i + 1 === month ? "cur" : ""}">${m}</span>`).join("")}</div>`;
  if (pro.think || pro.land || pro.bird) h += `<details open><summary>How to shoot it</summary><div class="prose">${pro.think ? `<p>${esc(pro.think)}</p>` : ""}${pro.plan ? `<p class="muted">${esc(pro.plan)}</p>` : ""}${pro.land ? `<p><b>Landscape:</b> ${esc(pro.land)}</p>` : ""}${pro.bird ? `<p><b>Birds & wildlife:</b> ${esc(pro.bird)}</p>` : ""}</div></details>`;
  if (pro.ideas.length) h += `<details><summary>Experimental ideas</summary><ul class="plain">${pro.ideas.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>`;
  if (al.length) h += `<details open><summary>Upcoming alignments here</summary><ul class="plain">${al.map(e => `<li>${fmtDate(e.t)} ${fmtT(e.t)}: ${esc(e.what)}${e.illum ? ` (${e.illum}% lit)` : ""}</li>`).join("")}</ul></details>`;
  if (pv) h += `<details><summary>Volcanoes visible from here</summary><ul class="plain">${pv.map(([pk, az, alt, show, vm, bkm]) => `<li>${show >= 0.3 ? "✓" : show >= 0.05 ? "◐" : "✗"} ${pk}: ${show >= 0.05 ? `${Math.round(az)}°, ${alt.toFixed(1)}° up${show < 0.3 ? ", summit tip only" : ""}` : `hidden by terrain ${bkm} km out`}</li>`).join("")}</ul><p class="muted" style="font-size:14px">From 30 m terrain profiles; trees and buildings not modeled.</p></details>`;
  h += `<details><summary>See others' photos here</summary><ul class="plain"><li><a href="https://www.flickr.com/search/?lat=${la}&lon=${lo}&radius=0.5&has_geo=1&sort=interestingness-desc" target="_blank" rel="noopener">Flickr</a></li><li><a href="https://www.google.com/maps/search/?api=1&query=${la},${lo}" target="_blank" rel="noopener">Google Maps photos</a></li>${also.map(([n, u]) => `<li><a href="${safeUrl(u)}" target="_blank" rel="noopener">${esc(n)}</a></li>`).join("")}</ul></details>`;
  if (srcs.length) h += `<details><summary>Sources (${srcs.length})</summary><ul class="plain">${srcs.map(([n, u]) => `<li><a href="${safeUrl(u)}" target="_blank" rel="noopener">${esc(n)}</a></li>`).join("")}</ul></details>`;
  h += `<p class="muted" style="font-size:13px;margin-top:14px">${la}, ${lo}</p>`;
  $("#sheetBody").innerHTML = h; $("#sheet").hidden = false; $("#sheetBody").scrollTop = 0;
  history.pushState({ sheet: id }, "");
}
function closeSheet() { $("#sheet").hidden = true; }

/* ---------- location ---------- */
function setLoc(l, quiet) {
  LOC = { ...l, at: Date.now() }; if (typeof tzFor === "function") TZ = tzFor(LOC);   // the zone moves with the place, before anything is worked out (roadmap 7.4)
  store.set("loc", LOC); dropStale(); if (typeof regionalFeeds === "function") regionalFeeds();
  updLoc(); if (!quiet) toast(`Planning from ${l.label}`);
  loadWx(true).then(render); render();
}
function updLoc() { $("#locName").textContent = LOC.label + (LOC.src === "gps" ? "" : ""); $(".pin").classList.toggle("est", LOC.src !== "gps"); }
function gps(timeout) {
  // a fix that arrives after you picked a place yourself is dropped: a slow phone GPS (up to 10 s at start) used to
  // put Washougal back after a search for Santa Monica (Dec 3). Tapping "use my location" starts a new lookup.
  const asked = Date.now();
  return new Promise(res => { if (!navigator.geolocation) return res(false);
    navigator.geolocation.getCurrentPosition(async p => { const l = { lat: p.coords.latitude, lon: p.coords.longitude, label: "Here", src: "gps" };
      if (LOC && LOC.src !== "gps" && (LOC.at || 0) > asked) return res(false);
      l.label = await revName(l) || "Current location";
      if (LOC && LOC.src !== "gps" && (LOC.at || 0) > asked) return res(false);   // picked while the place name was looked up
      setLoc(l, true); res(true); }, e => { gps.err = e && e.code; res(false); }, { enableHighAccuracy: false, timeout: timeout || 10000, maximumAge: 5 * 60000 }); });
}
async function revName(l) {
  if (km(l, HOME) < 1.5) return "Home"; const pr = PRESETS.map(p => ({ n: p[0], d: km(l, { lat: p[1], lon: p[2] }) })).sort((a, b) => a.d - b.d)[0];
  try { const r = await fetch(`https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=14&lat=${l.lat}&lon=${l.lon}`); const j = await r.json(); const a = j.address || {};
    return a.neighbourhood || a.suburb || a.hamlet || a.village || a.town || a.city || (pr && pr.d < 6 ? "Near " + pr.n : null); } catch (e) { return pr && pr.d < 8 ? "Near " + pr.n : null; }
}
let SEARCH_SEQ = 0;
async function searchPlace(q) {
  const msg = $("#locMsg"), hits = $("#locHits"), seq = ++SEARCH_SEQ; q = (q || "").trim();
  if (q.length < 2) { msg.textContent = "Type at least two letters."; return; }
  msg.textContent = "Searching…"; hits.innerHTML = "";
  const pre = PRESETS.filter(p => p[0].toLowerCase().includes(q.toLowerCase())).map(p => ({ label: p[0], lat: p[1], lon: p[2] }));
  let list = [...pre], failed = false;
  // nudge results toward where you are now, not toward one region
  const vb = [LOC.lon - 3, LOC.lat + 2, LOC.lon + 3, LOC.lat - 2].map(v => v.toFixed(2)).join(",");
  try { const r = await fetch(`https://nominatim.openstreetmap.org/search?format=jsonv2&limit=6&countrycodes=us&viewbox=${vb}&bounded=0&q=${encodeURIComponent(q)}`);
    if (!r.ok) throw new Error(r.status);
    const j = await r.json(); list = list.concat(j.map(x => ({ label: x.name || x.display_name.split(",")[0], sub: x.display_name.split(",").slice(1, 3).join(","), lat: +x.lat, lon: +x.lon }))); } catch (e) { failed = true; }
  if (seq !== SEARCH_SEQ) return;   // a newer search is under way
  if (!list.length) { msg.textContent = failed ? (navigator.onLine === false ? "You're offline. Connect and search again, or use your location." : "Place search isn't responding. Try again in a moment.") : `No match for "${q}". Try a town, park or address.`; return; }
  msg.textContent = failed ? "Place search isn't responding; showing saved places only." : ""; hits.innerHTML = list.slice(0, 7).map((x, i) => `<button class="lrow" data-hit="${i}"><span><b>${esc(x.label)}</b><small>${esc(x.sub || "")}</small></span><span class="muted">${fmtKm(km(LOC, x))}</span></button>`).join("");
  hits._list = list;
}

/* ---------- aurora + alerts ---------- */
async function loadKp() {
  if (KP && Date.now() - KP.at < 2 * 36e5) return;
  try { const r = await fetch("https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"); const j = await r.json();
    const rows = (Array.isArray(j[0]) ? j.slice(1).map(x => ({ t: x[0], kp: x[1] })) : j).map(x => ({ t: new Date(String(x.t || x.time_tag).replace(" ", "T").replace(/Z?$/, "Z")), kp: +x.kp })).filter(x => x.t > new Date() && x.t - Date.now() < 36 * 36e5);
    const night = rows.filter(x => { const h = +x.t.toLocaleString("en-US", { timeZone: TZ, hour: "numeric", hourCycle: "h23" }); return h >= 19 || h <= 4; });
    const best = night.sort((a, b) => b.kp - a.kp)[0];
    KP = { at: Date.now(), max: best ? best.kp : null, when: best ? `${dayWord(best.t)} around ${fmtT(best.t)}` : "" }; store.set("kp", KP);
  } catch (e) { noteErr("Kp forecast", e); }
}
// What an NWS alert means for a photographer: fog is an opportunity, the rest are cautions
function nwsItem(f) { const p = f.properties, ev = p.event || "", until = p.ends || p.expires;
  const T = [[/Fog/, "🌫️", "Fog shots: valleys and water are socked in. Viewpoints above the fog may see a sea of cloud."],
    [/Air Quality|Smoke/, "🔥", "Smoke: distant peaks will fade, but sunrise and sunset turn deep red and orange."],
    [/Red Flag|Fire/, "🔥", "High fire danger: no campfires, and some forest roads may close."],
    [/Winter Storm|Blizzard|Ice|Snow|Winter Weather/, "❄️", "Fresh snow makes great scenes, but check road and pass conditions first."],
    [/Wind/, "💨", "Strong wind: tripods shake and lakes won't reflect. Weigh down the tripod or use a faster shutter."],
    [/Coastal Flood|High Surf|Beach Hazard|Sneaker/, "🌊", "Big surf and king-tide water: dramatic waves, but stay well back from the water's edge and off jetties and logs."],
    [/Flood/, "🌊", "Flooding: waterfalls will be huge, but trails and roads near rivers may be closed."],
    [/Heat/, "🌡️", "Heat: shoot early, carry extra water."]];
  const m = T.find(([re]) => re.test(ev)) || [null, "⚠️", ""];
  return { headline: ev + (until ? " until " + fmtT(new Date(until)) : ""), area: p.areaDesc, ic: m[1], tip: m[2] }; }
function inRing(x, y, r) { let c = false; for (let i = 0, j = r.length - 1; i < r.length; j = i++) { const [xi, yi] = r[i], [xj, yj] = r[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; } return c; }
function fogAdvisoryAt(p) { const f = typeof fd === "function" && fd("nwsfog"); if (!f) return null; const now = Date.now();
  return (f.items || []).find(it => (!it.ends || new Date(it.ends) > now) && it.shapes.some(sh => p.lon >= sh.b[0] && p.lon <= sh.b[2] && p.lat >= sh.b[1] && p.lat <= sh.b[3] && sh.r.some(r => inRing(p.lon, p.lat, r)))) || null; }
async function loadNws() {
  if (NWS && Date.now() - NWS.at < 30 * 60000 && NWS.key === locKey()) return;
  const key = locKey();
  try { const r = await fetch(`https://api.weather.gov/alerts/active?point=${LOC.lat.toFixed(3)},${LOC.lon.toFixed(3)}`, { headers: { Accept: "application/geo+json" } });
    const j = await r.json(); if (key !== locKey()) return; NWS = { at: Date.now(), key, items: (j.features || []).map(nwsItem) }; store.set("nws", NWS);
  } catch (e) { noteErr("NWS alerts", e); }
}

/* ---------- shell ---------- */
function fresh() {
  const f = $("#fresh"); if (!WX) { f.textContent = navigator.onLine ? "Loading weather…" : "Offline"; return; }
  const m = Math.round((Date.now() - WX.at) / 60000); f.textContent = (navigator.onLine ? "" : "Offline · ") + (m < 2 ? "Updated now" : `Updated ${fmtDur(m)} ago`);
}
function filtNote() { if (UI.group === "all") return ""; const l = (GROUPS.find(g => g[0] === UI.group) || [, ""])[1];
  return `<p class="filtnote">Showing only ${esc(l.toLowerCase())} spots <button class="chip" data-group="all">Show all</button></p>`; }
const addFiltNote = () => { const v = $("#v-now"), n = filtNote(); if (!v || !n || v.querySelector(".filtnote")) return; const pl = v.querySelector(".planner"); pl ? pl.insertAdjacentHTML("afterend", n) : v.insertAdjacentHTML("afterbegin", n); };
/* the one "when" for the whole app: the window picked on Plan also ranks Spots and colours the map */
function whenLabel(w) { if (w.live) return `Right now (${KNAME[w.kind].toLowerCase()})`;
  const d = dayWord(w.kind === "night" ? w.start : w.peak), day = d === "Today" ? "today" : d === "Tomorrow" ? "tomorrow" : d;
  return w.kind === "night" ? `${d === "Today" ? "Tonight" : d + " night"} · from ${chipTime(w)}` : `${KNAME[w.kind]} ${day} · ${chipTime(w)}`; }
function whenOpts(all) { return all.map((w, i) => [w, i]).filter(([w, i]) => i === UI.focus || i === 0 || ["sunrise", "sunset", "night"].includes(w.kind)).slice(0, 11)
  .map(([w, i]) => `<option value="${i}" ${i === UI.focus ? "selected" : ""}>${esc(whenLabel(w))}</option>`).join(""); }
function focusKind(kind) { const all = allWindows(LOC, PLAN_HOURS), i = all.findIndex(w => w.kind === kind && w.end > new Date()); if (i < 0) return false; UI.focus = i; UI.day = winDay(all[i]); UI.more = false; return true; }
function fbar() { const el = $("#fbar"); if (!el) return;
  el.innerHTML = `<button class="chip travelchip" id="travelChip" aria-label="How far you'll go">${PREFS.travel === "walk" ? "🚶" : "🚗"} ≤ ${fmtDur(maxTravel())}</button>` + GROUPS.map(([k, l]) => `<button class="chip" data-group="${k}" aria-pressed="${UI.group === k}">${l}</button>`).join(""); setStick(); }
/* Rendering. A dozen loaders (forecast, feed files, drive times, extras, GPS) finish at different moments and
   each one used to repaint the whole view on the spot, so the list reflowed and reordered several times in the
   first seconds. Now: calls are merged into one paint per frame; while the core data is still arriving, repaints
   wait (up to BOOT_MS) unless you just tapped something; and every repaint keeps the card you were looking at
   in the same place on screen (Safari has no CSS scroll anchoring, so it's done by hand). */
const BOOT_MS = 2500, BOOT = { t0: Date.now(), core: false, input: 0 };
["pointerdown", "keydown"].forEach(ev => addEventListener(ev, () => { BOOT.input = Date.now(); }, true));
let __rq = 0, __hold = 0;
function bootReady() { if (BOOT.core) return; BOOT.core = true; clearTimeout(__hold); __hold = 0; render(); }
// Nothing is drawn until every script has run. On a slow phone the scripts arrive over about a second, and a page
// drawn before the later ones had run gained their parts one by one above the list: the Light / Night sky / Calendar
// switch (54 px down) and the "right now" line (61 px) (load profile with slow 4G, Nov 19).
let __scriptsIn = document.readyState === "complete";
document.addEventListener("DOMContentLoaded", () => { __scriptsIn = true; render(); });
function render() {
  if (!__scriptsIn) return;
  dropStale();
  const left = BOOT_MS - (Date.now() - BOOT.t0), view = $("#v-" + UI.view);
  if (!BOOT.core && left > 0 && view && view.childElementCount && Date.now() - BOOT.input > 1000) {
    if (!__hold) __hold = setTimeout(() => { __hold = 0; BOOT.core = true; render(); }, left);
    return; }
  // (no spacing of data redraws: drive times and sightings are fetched for the spots a redraw shows, so fewer redraws
  // left them unfetched and changed the list; tried Nov 18, see DECISIONS)
  if (!__rq) __rq = requestAnimationFrame(() => { __rq = 0; paint(); });
}
function paint() {
  window.__paints = (window.__paints || 0) + 1;
  const view = $("#v-" + UI.view); let anc = null, top = 0;
  if (view && scrollY > 40) for (const c of view.querySelectorAll("[data-spot]")) { const r = c.getBoundingClientRect(); if (r.bottom > 60) { anc = c.dataset.spot; top = r.top; break; } }
  updLoc(); fresh(); if ($("#fbar") && !$("#fbar").children.length) fbar();
  if (UI.view === "now") renderNow(); else if (UI.view === "spots") renderSpots(); else if (UI.view === "cal") renderCal(); else if (UI.view === "map") renderMap();
  if (anc) { const c = view.querySelector(`[data-spot="${CSS.escape(anc)}"]`); if (c) { const d = c.getBoundingClientRect().top - top; if (Math.abs(d) > 1) scrollBy(0, d); } }
}
const PLAN_VIEWS = ["now", "sky", "cal"];   // Sky and Calendar live inside the Plan tab
function show(v) { UI.view = v; document.querySelectorAll(".view").forEach(x => x.hidden = x.id !== "v-" + v);
  const tab = PLAN_VIEWS.includes(v) ? "now" : v;
  document.querySelectorAll(".tabs button").forEach(b => { if (b.dataset.v === tab) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  window.scrollTo(0, 0); render(); }
async function refresh(force) { await Promise.all([loadWx(force), loadKp(), loadNws()]); render(); if (typeof FEED !== "undefined" && FEED.m) bootReady(); }

document.addEventListener("click", e => {
  const t = e.target.closest("[data-spot],[data-focus],[data-group],[data-hit],[data-v],#moreBtn,#resortBtn,#moreSpots,#saveBtn,#shotBtn,#shareBtn,#nightBtn,#locBtn,#locClose,#sheetClose,#useGps,#fresh");
  if (!t) return;
  if (t.dataset.v) return show(t.dataset.v);
  if (t.dataset.spot) return openSpot(t.dataset.spot);
  if (t.dataset.focus != null) { UI.focus = +t.dataset.focus; UI.more = false; paint(); showDetail(); return; }
  if (t.dataset.group) { UI.group = t.dataset.group === UI.group && UI.group !== "all" ? "all" : t.dataset.group; store.set("group", UI.group); UI.limit = 40; __topsKey = "";
    const cur = allWindows(LOC, PLAN_HOURS)[UI.focus]; if (UI.group === "night" && (!cur || cur.kind !== "night") && focusKind("night")) toast("Showing tonight's night-sky window");
    fbar(); return render(); }
  if (t.dataset.hit != null) { const x = $("#locHits")._list[+t.dataset.hit]; $("#locSheet").hidden = true; return setLoc({ lat: x.lat, lon: x.lon, label: x.label, src: "search" }); }
  if (t.id === "moreBtn") { UI.more = true; return renderNow(); }
  if (t.id === "resortBtn") { __pin = null; return renderNow(); }
  if (t.id === "moreSpots") { UI.limit = (UI.limit || 40) + 40; return renderSpots(); }
  if (t.id === "saveBtn") { const id = t.dataset.id; if (SAVED[id]) delete SAVED[id]; else SAVED[id] = Date.now(); store.set("saved", SAVED); t.textContent = SAVED[id] ? "★ Saved" : "☆ Save"; haptic(); return; }
  if (t.id === "shotBtn") { const id = t.dataset.id, s = byId[id], w = windows(s, 1)[0], c = hourAt(nearestPt(s, 60), new Date());
    LOG.unshift({ id, t: Date.now(), c: c ? `${fmtTemp(c.tf)}, ${c.cc}% cloud, wind ${fmtWind(c.wind)}` : "" }); store.set("log", LOG.slice(0, 300)); toast(`Logged ${s.name}`); haptic(); return; }
  if (t.id === "shareBtn") { const s = byId[t.dataset.id]; navigator.share({ title: s.name, text: `${s.name}: ${s.tip || ""}`.slice(0, 280), url: `https://maps.apple.com/?ll=${s.lat},${s.lon}&q=${encodeURIComponent(s.name)}` }).catch(() => { }); return; }
  if (t.id === "nightBtn") { const on = document.documentElement.dataset.night !== "on"; document.documentElement.dataset.night = on ? "on" : "off"; t.setAttribute("aria-pressed", on); store.set("night", on); return; }
  if (t.id === "locBtn") { $("#locSheet").hidden = false; $("#locPresets").innerHTML = PRESETS.map((p, i) => `<button class="chip" data-preset="${i}">${esc(p[0])}</button>`).join(""); setTimeout(() => $("#locQ").focus(), 200); return; }
  if (t.id === "locClose") { $("#locSheet").hidden = true; return; }
  if (t.id === "sheetClose") { history.back(); return; }
  if (t.id === "fresh") { toast("Refreshing…", 1500); return refresh(true); }
  if (t.id === "useGps") { $("#locMsg").textContent = "Finding you…"; gps(12000).then(ok => { if (ok) { $("#locSheet").hidden = true; toast(`Planning from ${LOC.label}`); } else $("#locMsg").textContent = gps.err === 1 ? (/iPhone|iPad/.test(navigator.userAgent) ? "Location is off for this site. Turn it on in Settings › Privacy & Security › Location Services › Safari Websites, or search for a place below." : "Location is blocked for this site. Allow it from the lock icon in the address bar, or search for a place below.") : "Couldn't get a location fix. Try again outdoors, or search for a place below."; }); return; }
});
document.addEventListener("click", e => { const p = e.target.closest("[data-preset]"); if (!p) return; const x = PRESETS[+p.dataset.preset]; $("#locSheet").hidden = true;
  setLoc(x[0].startsWith("Washougal") ? { ...HOME } : { lat: x[1], lon: x[2], label: x[0], src: "preset" }); });
document.addEventListener("submit", e => { e.preventDefault(); if (e.target.id === "locForm") searchPlace($("#locQ").value.trim()); });
document.addEventListener("input", e => { if (e.target.id === "spotQ") { UI.q = e.target.value; clearTimeout(UI._qt); UI._qt = setTimeout(() => { renderSpots(); const q = $("#spotQ"); q.focus(); q.setSelectionRange(q.value.length, q.value.length); }, 250); } });
document.addEventListener("change", e => { if (e.target.id === "whenSel") { const all = allWindows(LOC, PLAN_HOURS); UI.focus = +e.target.value; UI.day = winDay(all[UI.focus]); UI.more = false; renderSpots(); }
  if (e.target.id === "sortSel") { UI.sort = e.target.value; renderSpots(); } if (e.target.id === "inSeason") { UI.inSeason = e.target.checked; renderSpots(); } });
document.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.matches(".item[data-spot]")) openSpot(e.target.dataset.spot); if (e.key === "Escape") { if (!$("#sheet").hidden) history.back(); $("#locSheet").hidden = true; } });
window.addEventListener("popstate", () => closeSheet());
document.addEventListener("visibilitychange", () => { if (!document.hidden) { if (!WX || Date.now() - WX.at > 15 * 60000) refresh(); else render(); if (LOC.src === "gps" && Date.now() - (LOC.at || 0) > 20 * 60000) gps(8000); } });
window.addEventListener("online", () => refresh(true)); window.addEventListener("offline", fresh);
setInterval(() => { if (!document.hidden) { if (Date.now() - (WX ? WX.at : 0) > 30 * 60000) refresh(); else render(); } }, 5 * 60000);

/* ---------- boot ---------- */
(function boot() {
  if (store.get("night", false)) { document.documentElement.dataset.night = "on"; $("#nightBtn").setAttribute("aria-pressed", "true"); }
  render(); refresh();
  // Use GPS when we haven't been told a place in the last 2 hours
  if (PREFS.start === "home") { if (LOC.src !== "home" && (LOC.src !== "search" && LOC.src !== "preset" || Date.now() - (LOC.at || 0) > 2 * 36e5)) setLoc({ ...HOME }, true); }
  else if (LOC.src !== "search" && LOC.src !== "preset" || Date.now() - (LOC.at || 0) > 2 * 36e5) gps(10000);
  if ("serviceWorker" in navigator && location.protocol === "https:") { navigator.serviceWorker.register("sw.js", { updateViaCache: "none" }).then(r => { r.update().catch(() => { }); document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") r.update().catch(() => { }); }); }).catch(() => { });
    // when an update takes over, reload once so the page and its scripts are the same version
    const had = !!navigator.serviceWorker.controller; let done = false;
    navigator.serviceWorker.addEventListener("controllerchange", () => { if (had && !done) { done = true; location.reload(); } }); }
})();
/* after picking a window, bring its details up just under the pinned planner (only if they're out of view) */
function showDetail() {
  const d = $("#winDetail"), p = $("#planner"); if (!d || !p) return;
  const desk = matchMedia("(min-width:1100px)").matches, view = d.closest(".view");
  const top0 = desk && view ? view.getBoundingClientRect().top : (parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--stick")) || 0);
  const off = top0 + p.getBoundingClientRect().height + 14, r = d.getBoundingClientRect();
  d.style.scrollMarginTop = (off - (desk && view ? top0 : 0)) + "px";
  if (r.top < off - 4 || r.top > innerHeight * 0.55) d.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" });
}
/* planner: day tabs pick that day's best window (or the first one still ahead) */
document.addEventListener("click", e => {
  const t = e.target.closest("[data-day]"); if (!t || !t.closest("#planner")) return;
  const all = allWindows(LOC, PLAN_HOURS), tops = windowTops(all); UI.day = t.dataset.day; UI.more = false;
  const idx = all.map((w, i) => i).filter(i => winDay(all[i]) === UI.day);
  if (__topsOne) idx.forEach(i => { if (!__topsDone.has(i)) __topsOne(i); });   // that day may not be filled in yet
  UI.focus = idx.reduce((b, i) => (tops[i] ? tops[i].f.n : -1) > (tops[b] ? tops[b].f.n : -1) ? i : b, idx[0] ?? UI.focus);
  paint(); showDetail();
});
/* keep the pinned planner just under the header (phone); on desktop the column scrolls on its own */
function setStick() { const t = document.querySelector(".top"); document.documentElement.style.setProperty("--stick", matchMedia("(min-width:1100px)").matches || !t ? "0px" : t.offsetHeight + "px"); }
addEventListener("resize", setStick); setTimeout(setStick, 0);
// re-measure whenever the header changes height (filter row loading, long place names, iPhone safe area)
if (window.ResizeObserver) { const t = document.querySelector(".top"); if (t) new ResizeObserver(setStick).observe(t); }
{ const _rnF = renderNow; renderNow = function () { _rnF.apply(this, arguments); addFiltNote(); }; }
