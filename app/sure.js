/* How sure is a pick (roadmap 6.1). Display only: nothing here changes a score (tools/scoretest.py must pass unchanged).
   One word on each card (sure / fair / unsure) and a sentence under "Why this score" saying what it rests on.
   Expected cloud error for the window, in points, from the best source available:
     live      under 2 h with an airport report within 25 km (nowcast.js uses it): 8, ESTIMATED (not separately measured)
     spread    the four models' disagreement (confidence.js), MEASURED in its backtest (30,000 Northwest day-ahead
               sunrises/sunsets vs ERA5): typical miss 3 / 10 / 17 / 23 / 30 points by spread
     skill     day-ahead low-cloud error vs airport reports (feed/calib.json skill.mae_raw, MEASURED, west/east of 100 W),
               used up to 36 h ahead when the spread isn't loaded
     lead      past that, ESTIMATED: 20 points a day ahead, plus 4 for each further day. Beyond 48 h the larger of this
               and the spread's figure, ESTIMATED, since the spread backtest was day-ahead only
   Level: error <= 10 sure, <= 20 fair, else unsure. Then one level down for each of: fog among the top reasons (day-ahead
   fog forecasts came true about 1 in 4 times, verify_obs), a low cloud deck among them (about 1 in 6), and data depth with at most
   one of four parts measured (depth.js). The spread is for the forecast point you are planning from, not each spot.
   Dec 6 (Eric: many picks read "unsure", mostly because the four models disagreed on cloud, which says how sure the
   cloud is, not the pick). Three things can now raise the level before the markdowns:
     pick     the spot is scored again with each model's cloud (shifted from the models' mean): if its score stays within
              8 points under all four it is sure, within 16 fair, whatever the cloud does (a waterfall in soft light).
              MODELED: the app's own score, recomputed; display only
     sat      under 3 h ahead with a satellite scan under 50 min old over the spot (goes_grid, the nowcast): as "live".
              ESTIMATED until the nowcast's grading is in
     ens      the ECMWF ensemble (ensemble.js) near the planning point nearly unanimous on colour (<= 10% or >= 90% of
              51 runs) raises a golden-hour window one level. ESTIMATED until pipeline/ensemble.py has graded it
   Graded Dec 7 (tools/suregrade.py, 3,231 ridge/road camera sunrises and sunsets, 7 days, forecasts 1-3 days ahead vs
   measured sky colour): the spread label holds (the score ranks real colour 0.23 when "sure", -0.01 when "unsure";
   difference 90% CI 0.18-0.33 by day bootstrap). Events the pick rule raised ranked colour like unsure ones (0.03 vs
   0.01, CI -0.06 to 0.12), so pick no longer raises sunrise/sunset windows; it stays (ESTIMATED) for other windows,
   which cameras can't grade. The ensemble raise is off until leadgrade.json ens.use (Dec 7: 25 events, rho -0.32).
   Neither label narrows how far colour strays for the same score: "sure" means the score ranks well, not a tighter
   colour. */
"use strict";
const SURE_WORD = ["unsure", "fair", "sure"];
let __cloudShift = 0;   // non-zero only inside pickRobust: every hourAt answer shifted to one model's cloud
const _hourAtSure = hourAt;
hourAt = function (pt, t) {
  const c = _hourAtSure(pt, t); if (!c || !__cloudShift || c.cc == null) return c;
  const cc = clamp(c.cc + __cloudShift, 0, 100), k = c.cc > 0 ? cc / c.cc : 0, sc = x => clamp((x || 0) * k, 0, 100);
  return { ...c, cc, low: c.cc > 0 ? sc(c.low) : 0, mid: c.cc > 0 ? sc(c.mid) : cc, high: c.cc > 0 ? sc(c.high) : 0 };
};
const __robC = new Map();
function pickRobust(s, w) {
  const at = w.peak || w.start, c = typeof confAt === "function" && at ? confAt(at) : null;
  if (!c || c.lvl === "agree" || typeof _fitPerf !== "function") return null;
  const i = CONF.t.findIndex(x => x >= at.getTime() - 18e5); if (i < 0) return null;
  const v = CONF.m.map(a => a[i]).filter(x => x != null); if (v.length < 3) return null;
  const k = [s.id, w.kind, w.start.getTime(), wxVer(), CONF.at].join("|"); if (__robC.has(k)) return __robC.get(k);
  const ns = [];
  try { for (const m of v) { __cloudShift = (m - c.mean) || 0.001; __skyMemoAt = ""; const r = _fitPerf(s, w); if (r) ns.push(r.n); } }
  catch (e) { noteErr("how sure: pick under each model", e); }
  finally { __cloudShift = 0; __skyMemoAt = ""; }
  let res = null;
  if (ns.length >= 3) { const lo = Math.min(...ns), hi = Math.max(...ns); res = { lo, hi, lvl: hi - lo <= 8 ? 2 : hi - lo <= 16 ? 1 : 0 }; }
  if (__robC.size > 3000) __robC.clear();
  __robC.set(k, res); return res;
}
function satFresh(s) {
  const g = typeof fd === "function" && fd("goes_grid");
  if (!g || !g.d9 || Date.now() - new Date(g.obs) > 50 * 60000) return null;
  if (s.lon < g.w || s.lon > g.e || s.lat < g.s || s.lat > g.n) return null;
  return Math.round((Date.now() - new Date(g.obs)) / 60000);
}
function sureFor(s, w, f0) {
  if (!w) return null;
  const at = w.kind === "night" ? (w.dark ? w.dark.s : w.start) : (w.peak || w.start); if (!at) return null;
  const lead = (at.getTime() - Date.now()) / 36e5, f = f0 || (typeof fitFor === "function" ? fitFor(s, w) : null);
  let err, basis, measured = true;
  const o = typeof fd === "function" && fd("obs"), near = o && (o.stations || []).some(x => x.lat && km(s, x) < 25 && Date.now() - new Date(x.t) < 2 * 36e5);
  const satAge = lead < 3 ? satFresh(s) : null;
  if ((w.kind === "now" || w.live || lead < 2) && near) { err = 8; basis = "an airport report within 25 km steers this window (ESTIMATED: not separately measured)"; measured = false; }
  else if (satAge != null) {   // graded against airport reports (pipeline/nowcast.py skill): MEASURED once each lead has 2,000+ reports
    const g = fd("goes_grid"), sk = g && g.skill && g.skill[String(Math.min(3, Math.max(1, Math.round(lead))))];
    if (sk && sk.mae != null && sk.n >= 2000) { err = sk.mae; basis = `the satellite scan from ${satAge} min ago covers this spot; ${Math.max(1, Math.round(lead))} h on, its cloud misses by about ${Math.round(sk.mae)} points (MEASURED against ${sk.n.toLocaleString()} airport reports)`; }
    else { err = 10; basis = `the satellite scan from ${satAge} min ago covers this spot and the next 3 hours (ESTIMATED: the satellite nowcast is still being graded)`; measured = false; } }
  else {
    const c = typeof confAt === "function" ? confAt(at) : null;
    const sk = typeof CALIB !== "undefined" && CALIB && CALIB.skill && CALIB.skill[`best_match/${s.lon < -100 ? "west" : "east"}`];
    const est = 20 + 4 * Math.max(0, lead / 24 - 1), ahead = lead < 36 ? `${Math.round(lead)} hours ahead` : `${Math.round(lead / 24)} days ahead`;
    if (c && lead > 48) { err = Math.max(c.err, est); measured = false; basis = `${ahead}; the four weather models ${c.lvl === "agree" ? "agree" : c.lvl === "mixed" ? "partly disagree" : "disagree"} (${c.lo}–${c.hi}% cloud). Expect misses of ${Math.round(err)}+ points (ESTIMATED: model spread was measured only a day ahead)`; }
    else if (c) { err = c.err; const nw = s.lat > 41.5 && s.lat < 49.5 && s.lon < -116; measured = nw; basis = `the four weather models ${c.lvl === "agree" ? "agree" : c.lvl === "mixed" ? "partly disagree" : "disagree"} (${c.lo}–${c.hi}% cloud); at that spread forecasts miss by about ${c.err} points (${nw ? "MEASURED, 30,000 Northwest sunrises and sunsets" : "ESTIMATED: measured on 30,000 Northwest sunrises and sunsets, not yet here"})`; }
    else if (lead <= 36 && sk && sk.n >= 200) { err = sk.mae_raw; basis = `day-ahead cloud forecasts here miss by about ${Math.round(sk.mae_raw)} points (MEASURED against airport reports, ${sk.n.toLocaleString()} checks)`; }
    else { err = est; measured = false; basis = `${ahead} the sky usually misses by ${Math.round(err)}+ points (ESTIMATED: ${lead <= 36 ? "no measured skill loaded for here" : "not yet measured this far out"})`; }
  }
  let lvl = err <= 10 ? 2 : err <= 20 ? 1 : 0; const down = [];
  const rb = lvl < 2 && !GOLDK.has(w.kind) ? pickRobust(s, w) : null;   // graded Dec 7 (tools/suregrade.py): at sunrise/sunset it did not hold
  if (rb && rb.lvl > lvl) { lvl = rb.lvl; measured = false; basis += `; but its score stays ${rb.lo}–${rb.hi} with each model's cloud, so the pick holds either way`; }
  const e = lvl < 2 && typeof LEADENS !== "undefined" && LEADENS && LEADENS.use && typeof ensAt === "function" && GOLDK.has(w.kind) && km(LOC, s) < 60 ? ensAt(w) : null;   // only once graded better (leadgrade.json ens.use)
  if (e && (e.colour <= 0.1 || e.colour >= 0.9)) { lvl++; measured = false; basis += `; ${Math.round(e.colour * 100)}% of ${e.n} ECMWF ensemble runs give colour here (ESTIMATED: still being graded)`; }
  const why = (f && f.why || []).slice(0, 3).join(" ");
  if (lead >= 2 && /\bfog\b/i.test(why)) { lvl--; const a = typeof accFor === "function" && accFor(s, "fog"); down.push(a ? `rests on a fog forecast (day-ahead fog forecasts came true ${oneIn(a.e.hit, a.e.hit + a.e.false_alarm)} times last month)` : "rests on a fog forecast"); }
  else if (lead >= 2 && /low cloud deck|cloud deck/i.test(why) && deckChance(s, w) != null) {   // graded chance (modelpick.js): only a toss-up lowers the label
    const pd = deckChance(s, w), txt = `${Math.round(pd * 100)}% chance of a low cloud deck (calibrated against airport reports, held out by day)`;
    if (pd > 0.25 && pd < 0.75) { lvl--; down.push(`rests on a low cloud deck that's a toss-up: ${txt}`); } else basis += `; ${txt}`; }
  else if (lead >= 2 && /low cloud deck|cloud deck/i.test(why)) { lvl--; const a = typeof accFor === "function" && accFor(s, "low"); down.push(a ? `rests on a low cloud forecast (day-ahead ones came true ${oneIn(a.e.hit, a.e.hit + a.e.false_alarm)} times last month)` : "rests on a low cloud forecast"); }
  if (typeof dataDepth === "function" && dataDepth(s).filter(x => x.on).length <= 1) { lvl--; down.push("little is measured about the spot itself"); }
  lvl = Math.max(0, Math.min(2, lvl));
  return { lvl, word: SURE_WORD[lvl], basis, down, measured };
}
function deckChance(s, w) { const k = typeof skyAt === "function" ? skyAt(s, w) : null; return k && k.pDeck != null ? k.pDeck : null; }
function sureTag(s, w, f) {
  const c = sureFor(s, w, f); if (!c) return "";
  const tip = `How sure: ${c.word}. ${c.basis[0].toUpperCase() + c.basis.slice(1)}${c.down.length ? "; less sure because it " + c.down.join(" and ") : ""}.`;
  return `<span class="sure sure-${c.lvl}" title="${esc(tip)}" aria-label="${esc(tip)}">${c.word}${c.measured ? "" : " <sup>est</sup>"}</span> `;   // spaces: the label ran into the next word ("sureestCoast", roadmap 7.11)
}
const _pickRowS = pickRow;
pickRow = function (x, w) {
  const h = _pickRowS(x, w); if (!x || !x.s || !w || !haveWx()) return h;   // no how-sure label without a forecast (7.3)
  return h.replace(/(<small class="cat">)/, `$1${sureTag(x.s, w, x.f)}`);
};
const _openSpotS = openSpot;
openSpot = function (id) {
  _openSpotS(id);
  const s = byId[id], b = $("#sheetBody"); if (!s || !b || b.querySelector(".sureline") || !haveWx()) return;
  const ws = allWindows(LOC, PLAN_HOURS), w = ws[UI.focus] || ws[0], c = sureFor(s, w); if (!c) return;
  const at = b.querySelector(".depthline") || [...b.querySelectorAll("h3")].find(x => /^Why this score/.test(x.textContent.trim())); if (!at) return;
  at.insertAdjacentHTML("afterend", `<p class="sureline"><b>How sure</b> <span class="sure sure-${c.lvl}">${c.word}</span><br>${esc(c.basis[0].toUpperCase() + c.basis.slice(1))}${c.down.length ? `. Less sure because it ${esc(c.down.join(" and "))}` : ""}.</p>`);
};
