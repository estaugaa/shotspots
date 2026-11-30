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
   one of four parts measured (depth.js). The spread is for the forecast point you are planning from, not each spot. */
"use strict";
const SURE_WORD = ["unsure", "fair", "sure"];
function sureFor(s, w, f0) {
  if (!w) return null;
  const at = w.kind === "night" ? (w.dark ? w.dark.s : w.start) : (w.peak || w.start); if (!at) return null;
  const lead = (at.getTime() - Date.now()) / 36e5, f = f0 || (typeof fitFor === "function" ? fitFor(s, w) : null);
  let err, basis, measured = true;
  const o = typeof fd === "function" && fd("obs"), near = o && (o.stations || []).some(x => x.lat && km(s, x) < 25 && Date.now() - new Date(x.t) < 2 * 36e5);
  if ((w.kind === "now" || w.live || lead < 2) && near) { err = 8; basis = "an airport report within 25 km steers this window (ESTIMATED: not separately measured)"; measured = false; }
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
  const why = (f && f.why || []).slice(0, 3).join(" ");
  if (lead >= 2 && /\bfog\b/i.test(why)) { lvl--; const a = typeof accFor === "function" && accFor(s, "fog"); down.push(a ? `rests on a fog forecast (day-ahead fog forecasts came true ${oneIn(a.e.hit, a.e.hit + a.e.false_alarm)} times last month)` : "rests on a fog forecast"); }
  else if (lead >= 2 && /low cloud deck|cloud deck/i.test(why)) { lvl--; const a = typeof accFor === "function" && accFor(s, "low"); down.push(a ? `rests on a low cloud forecast (day-ahead ones came true ${oneIn(a.e.hit, a.e.hit + a.e.false_alarm)} times last month)` : "rests on a low cloud forecast"); }
  if (typeof dataDepth === "function" && dataDepth(s).filter(x => x.on).length <= 1) { lvl--; down.push("little is measured about the spot itself"); }
  lvl = Math.max(0, Math.min(2, lvl));
  return { lvl, word: SURE_WORD[lvl], basis, down, measured };
}
function sureTag(s, w, f) {
  const c = sureFor(s, w, f); if (!c) return "";
  const tip = `How sure: ${c.word}. ${c.basis[0].toUpperCase() + c.basis.slice(1)}${c.down.length ? "; less sure because it " + c.down.join(" and ") : ""}.`;
  return `<span class="sure sure-${c.lvl}" title="${esc(tip)}" aria-label="${esc(tip)}">${c.word}${c.measured ? "" : "<sup>est</sup>"}</span>`;
}
const _pickRowS = pickRow;
pickRow = function (x, w) {
  const h = _pickRowS(x, w); if (!x || !x.s || !w) return h;
  return h.replace(/(<small class="cat">)/, `$1${sureTag(x.s, w, x.f)}`);
};
const _openSpotS = openSpot;
openSpot = function (id) {
  _openSpotS(id);
  const s = byId[id], b = $("#sheetBody"); if (!s || !b || b.querySelector(".sureline")) return;
  const ws = allWindows(LOC, PLAN_HOURS), w = ws[UI.focus] || ws[0], c = sureFor(s, w); if (!c) return;
  const at = b.querySelector(".depthline") || [...b.querySelectorAll("h3")].find(x => /^Why this score/.test(x.textContent.trim())); if (!at) return;
  at.insertAdjacentHTML("afterend", `<p class="sureline"><b>How sure</b> <span class="sure sure-${c.lvl}">${c.word}</span><br>${esc(c.basis[0].toUpperCase() + c.basis.slice(1))}${c.down.length ? `. Less sure because it ${esc(c.down.join(" and "))}` : ""}.</p>`);
};
