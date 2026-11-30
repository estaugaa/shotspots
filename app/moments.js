/* Moments near you (roadmap 1.4): heads-ups for every place, worked out in the app from the same ranking the lists use,
   so they cover wherever you plan from, not just the pipeline's home area. A moment is a window in the next 48 h where
   a well-scoring spot you can reach has an event reason: rainbow chance, above the fog, fresh snow on a peak, the moon
   rising or setting near the horizon, an aurora watch. One per kind (the soonest window, its best-scoring spot with it),
   at most 4. Alpenglow is left out: it comes with most clear evenings at peaks (3 of 4 Grand Canyon moments, Nov 24). MODELED, like the reasons they come from; graded later (roadmap 4.1).
   Recomputed only when the data or the place changes, not on every redraw. */
"use strict";
const MOMENT_KINDS = [
  ["rainbow", /rainbow/i, "Rainbow chance"],
  ["fogabove", /above the fog/i, "Above the fog"],
  ["snow", /fresh snow on/i, "Fresh snow"],
  ["moon", /moon (rises|sets)/i, "Moon on the horizon"],
  ["aurora", /aurora watch/i, "Aurora watch"],
];
// Updates: at once when the place, filter or travel limit changes (and with the first list); otherwise recomputed 3 s
// after redraws settle, at most every 15 s. Some inputs behind the reasons have no version to key on (a cached list
// missed a rainbow at Multnomah Falls, Nov 24). A late update may change what an alert line says but doesn't add or
// remove the line by itself (that moved the list down), so the next redraw shows it.
let __mom = { k: "", list: [], at: -1e9, t: 0 };
function momentsNow() {
  if (typeof __listOk !== "undefined" && !__listOk) return __mom.list;   // not while the first list is held
  if (!LOC || !WX || typeof rankFor !== "function") return [];
  const k = [locKey(), UI.group, PREFS.travel, maxTravel()].join("|");
  if (__mom.k !== k) { __mom = { k, list: computeMoments(), at: performance.now(), t: 0 }; return __mom.list; }
  clearTimeout(__mom.t);
  const later = () => {
    const wait = 15000 - (performance.now() - __mom.at);
    if (wait > 0) { __mom.t = setTimeout(later, wait); return; }   // too soon after the last update: try again then
    const n = computeMoments(), had = __mom.list.length, same = n.map(x => x.key).join() === __mom.list.map(x => x.key).join();
    __mom.list = n; __mom.at = performance.now();
    if (!same && had && n.length) render();
  };
  __mom.t = setTimeout(later, 3000);
  return __mom.list;
}
function computeMoments() {
  const now = Date.now(), out = [], had = new Set();
  try {
    for (const w of allWindows(LOC, PLAN_HOURS)) {
      if (w.end.getTime() < now || w.start.getTime() - now > 48 * 36e5) continue;
      const R = rankFor(w).slice(0, 25); if (!R.length) continue;
      const floor = Math.max(35, 0.7 * R[0].f.n);
      for (const [kind, re, label] of MOMENT_KINDS) {
        if (had.has(kind)) continue;
        const x = R.find(y => y.f.n >= floor && (y.f.why || []).some(t => re.test(t)));
        if (!x) continue;
        const reason = x.f.why.find(t => re.test(t)); had.add(kind);
        out.push({ rule: "m-" + kind, key: `m:${kind}:${x.s.id}:${w.peak.getTime()}`, at: w.peak.toISOString(), p: null, spots: [x.s.id],
                   title: `${label}: ${x.s.name}`, body: `${wTitle(w)}, ${dayWord(w.peak)} ${fmtT(w.peak)}. ${reason} (modeled)`, moment: true });
      }
    }
  } catch (e) { noteErr("moments", e); }
  out.sort((a, b) => new Date(a.at) - new Date(b.at));
  return out.slice(0, 4);
}

/* 7-day timeline (roadmap 4.2): the same moments for the whole week, one per kind per day, under the list on Now.
   It reads the top 25 of each window that the planner already ranks for the day tabs (windowTops, filled in slices
   after data settles), so it costs no extra ranking; days not ranked yet say so. Below the list, so filling in late
   can't move the picks. Confidence falls with lead time (high within a day, medium to 3 days, low after: days 3-7 use
   fewer forecast models) and drops a step when the weather models disagree about cloud then (confidence.js). */
const MOM_CONF = ["low", "medium", "high"];
// "fresh snow on <peak> (N cm in 2 days)" is snow that has fallen up to now (extras.js freshSnowOn), not a forecast for
// that day: past 48 h it repeated the same figure on later days (Mt. Hood 47 cm on Sat and Sun, Nov 30), so it counts only then
const SNOW_SO_FAR = /cm in 2 days/;
function momentConf(w) {
  const lead = (w.peak.getTime() - Date.now()) / 36e5; let lvl = lead <= 24 ? 2 : lead <= 72 ? 1 : 0;
  const c = typeof confAt === "function" ? confAt(w.peak) : null;
  if (c && (c.lvl === "disagree" || (c.lvl === "mixed" && lvl === 2))) lvl--;
  return MOM_CONF[Math.max(0, lvl)];
}
function weekMoments(all) {
  const now = Date.now(), out = [], had = new Set(), R = typeof __topsR !== "undefined" ? __topsR : [];
  let pending = 0;
  try {
    all.forEach((w, i) => {
      if (w.end.getTime() < now) return;
      const r = R[i]; if (!r) { pending++; return; } if (!r.length) return;
      const floor = Math.max(35, 0.7 * r[0].f.n), day = winDay(w);
      for (const [kind, re, label] of MOMENT_KINDS) {
        if (had.has(day + kind)) continue;
        const ok = t => re.test(t) && !(SNOW_SO_FAR.test(t) && w.peak.getTime() - now > 48 * 36e5);
        const x = r.find(y => y.f.n >= floor && (y.f.why || []).some(ok)); if (!x) continue;
        had.add(day + kind);
        out.push({ w, day, kind, label, x, reason: x.f.why.find(ok), conf: momentConf(w) });
      }
    });
  } catch (e) { noteErr("week moments", e); }
  return { list: out.sort((a, b) => a.w.peak - b.w.peak), pending };
}
function weekMomentsHtml() {
  const all = allWindows(LOC, PLAN_HOURS), { list, pending } = weekMoments(all);
  const days = [...new Set(list.map(m => m.day))];
  const rows = days.map(d => `<p class="label momday">${dayTab(d)}</p>` + list.filter(m => m.day === d).map(m =>
    `<button class="lrow momrow" data-spot="${m.x.s.id}"><span><b>${esc(m.label)}: ${esc(m.x.s.name)}</b><small>${esc(wTitle(m.w))} ${fmtT(m.w.peak)} · score ${m.x.f.n} · ${esc(m.reason)}</small></span><span class="mconf c-${m.conf}">${m.conf}</span></button>`).join("")).join("");
  const none = !list.length ? `<p class="muted">${pending ? "Checking the week…" : "No rainbow, above-the-fog, fresh-snow, moon-on-the-horizon or aurora moments at well-scoring spots you can reach in the next 7 days."}</p>` : "";
  const wait = list.length && pending ? `<p class="muted" style="font-size:13px">Still checking ${pending} more window${pending > 1 ? "s" : ""} of the week…</p>` : "";
  return `<div class="sect momweek"><h3>Moments this week <span class="prov p-modeled" title="From the forecast and the same reasons the scores use; not yet checked against what happened">modeled</span></h3>${rows}${none}${wait}
    <p class="muted" style="font-size:12px;margin-top:6px">One per kind per day: the best-scoring spot with it (within 70% of that window's top score). Confidence: high within a day, medium to 3 days, low after, one step lower when the weather models disagree about cloud.</p></div>`;
}
const _renderNowMom = renderNow;
renderNow = function () {
  _renderNowMom(); const v = $("#v-now"); if (!v || (typeof __listOk !== "undefined" && !__listOk) || !LOC || !WX) return;
  try { const n = v.querySelector(".scorenote"), h = weekMomentsHtml(); (n || v).insertAdjacentHTML(n ? "afterend" : "beforeend", h); }
  catch (e) { noteErr("week moments", e); }
};
