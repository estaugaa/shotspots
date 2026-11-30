/* Quick outing rating: after a sunrise or sunset has passed, ask "How was it at <spot>?" for a spot the user opened that day
   (before or around the window) or has saved: colour none/some/great + fog yes/no. Taps are kept on this device as a draft;
   nothing is sent until the user taps Send, which queues a normal outing log (OUTQ -> flushOutcomes -> forms Worker "outcome"
   -> pipeline/verify.py outcomes()). The prediction sent with it is the one the app showed when the spot was opened
   (pred.when = "open"); for a saved spot never opened, it is read after the window (pred.when = "after", score left out, and the
   HRRR odds only when that run started before the window). Keepers are sent blank (unknown), so verify.py's keeper check skips it. */
"use strict";
const RO_KEEP_D = 3, RO_AFTER_MIN = 10, RO_UNTIL_H = 16, RO_OPEN_LATE_H = 3, RO_SAVED_KM = 120;
let RO_OPEN = store.get("rateOpen", {}), RO_PRED = store.get("ratePred", {}), RO_DRAFT = store.get("rateDraft", {}), RO_DONE = store.get("rateDone", []);
function roSave() { store.set("rateOpen", RO_OPEN); store.set("ratePred", RO_PRED); store.set("rateDraft", RO_DRAFT); store.set("rateDone", RO_DONE.slice(-300)); }
function roPrune() {
  const cut = addDays(laYMD(new Date()), -RO_KEEP_D), old = k => (k.split("|")[1] || "") < cut;
  for (const o of [RO_OPEN, RO_PRED, RO_DRAFT]) for (const k of Object.keys(o)) if (old(k)) delete o[k];
}
function roBundle(s, w, when) {
  const h = hrrrRow(s.id, w.peak), H = fd("hrrr"); let f = null;
  if (when === "open") { try { f = fitFor(s, w); } catch (e) { noteErr("rateout: score", e); } }
  const lead = H ? Math.round((w.peak - new Date(H.run)) / 36e5) : null, ok = h && lead != null && lead > 0;   // never a forecast issued after the window
  return { kind: w.kind, when, score: f ? f.n : null, p_clear: ok ? h.p_clear : null, p_fog: ok ? h.p_fog : null, p_color: ok ? h.p_color : null,
    hrrr_run: H ? H.run : null, lead_h: lead, at: Date.now() };
}
/* record the open, and what the app predicts for this spot's coming sunrise/sunset (kept until the window starts) */
function roNoteOpen(s) {
  const now = Date.now(), k = s.id + "|" + laYMD(new Date());
  if (!RO_OPEN[k]) RO_OPEN[k] = now;
  try {
    for (const w of allWindows(s, 40)) {
      if (!GOLDK.has(w.kind) || w.start.getTime() <= now) continue;
      RO_PRED[s.id + "|" + laYMD(w.peak) + "|" + w.kind] = roBundle(s, w, "open");
    }
  } catch (e) { noteErr("rateout: prediction", e); }
  roPrune(); roSave();
}
/* passed sunrise/sunset windows for a spot, newest first */
function roWindows(s) {
  const now = Date.now(), out = [], today = laYMD(new Date());
  for (const ymd of [today, addDays(today, -1)]) {
    const e = dayEvents(s, ymd); if (!e) continue;
    for (const kind of ["sunset", "sunrise"]) {
      const t = e[kind]; if (!t) continue; const age = now - t.getTime();
      if (age >= RO_AFTER_MIN * 6e4 && age <= RO_UNTIL_H * 36e5) out.push({ kind, peak: t, ymd, key: s.id + "|" + ymd + "|" + kind });
    }
  }
  return out.sort((a, b) => b.peak - a.peak);
}
/* what to ask about: [{s, w, why}] for the newest passed window that has an opened or saved spot, opened ones first */
function roCands(onlyId) {
  const ids = new Set(); for (const k of Object.keys(RO_OPEN)) ids.add(k.split("|")[0]);
  for (const id of Object.keys(SAVED)) { const s = byId[id]; if (s && (!LOC || km(LOC, s) <= RO_SAVED_KM)) ids.add(id); }
  const all = [];
  for (const id of ids) {
    if (onlyId && id !== onlyId) continue; const s = byId[id]; if (!s) continue;
    for (const w of roWindows(s)) {
      if (RO_DONE.includes(w.key)) continue;
      const op = RO_OPEN[id + "|" + w.ymd], opened = op && op <= w.peak.getTime() + RO_OPEN_LATE_H * 36e5;
      if (opened || SAVED[id]) all.push({ s, w, why: opened ? "opened" : "saved", op: op || 0 });
    }
  }
  if (!all.length) return [];
  const top = all.reduce((a, c) => c.w.peak > a.w.peak ? c : a);
  return all.filter(c => c.w.ymd === top.w.ymd && c.w.kind === top.w.kind)
    .sort((a, b) => (a.why === b.why ? 0 : a.why === "opened" ? -1 : 1) || b.op - a.op || (LOC ? km(LOC, a.s) - km(LOC, b.s) : 0)).slice(0, 8);
}
function roChips(name, opts, sel) {
  return `<div class="chips" data-group-name="${name}" data-multi="0" role="group">${opts.map(([v, l]) => `<button type="button" class="chip" data-opt="${v}" aria-pressed="${sel === v}">${l}</button>`).join("")}</div>`;
}
function roCardInner(c, cands) {
  const d = RO_DRAFT[c.w.key] || {}, ev = c.w.kind === "sunrise" ? "sunrise" : "sunset", day = c.w.ymd === laYMD(new Date()) ? "" : " yesterday";
  const pick = cands.length > 1 ? `<select data-rospot aria-label="Which spot">${cands.map(x => `<option value="${esc(x.s.id)}"${x.s.id === c.s.id ? " selected" : ""}>${esc(x.s.name)}</option>`).join("")}</select>` : `<b>${esc(c.s.name)}</b>`;
  return `<p><b>How was ${ev}${day} at</b> ${pick}? <button type="button" class="iconbtn rodis" data-rodis aria-label="Not now">✕</button></p>
    <div class="rorow"><span class="label">Colour</span>${roChips("rocolor", [["none", "None"], ["some", "Some"], ["strong", "Great"]], d.color)}</div>
    <div class="rorow"><span class="label">Fog</span>${roChips("rofog", [["yes", "Yes"], ["no", "No"]], d.fog)}</div>
    <p class="rosend"><button type="button" class="chip" data-rosend${d.color ? "" : " disabled"}>Send</button> <small class="muted">Kept on this device until you tap Send; checked against satellite and airport records.</small></p>`;
}
function roCardHtml(cands) {
  if (!cands.length) return ""; const c = cands[0];
  return `<div class="quicklog rateout" data-rk="${esc(c.w.key)}" data-ro-ids="${esc(cands.map(x => x.s.id).join(","))}">${roCardInner(c, cands)}</div>`;
}
function roFind(box) {
  const ids = (box.dataset.roIds || "").split(","), key = box.dataset.rk, cands = roCands().filter(c => ids.includes(c.s.id) && key.split("|").slice(1).join("|") === c.w.key.split("|").slice(1).join("|"));
  return { cands, c: cands.find(c => c.w.key === key) };
}

/* Now tab: this card replaces the location-based "How was sunset near you?" check-in while there is a spot to ask about */
const _quickLogHtmlRO = quickLogHtml;
quickLogHtml = function () { return roCands().length ? "" : _quickLogHtmlRO(); };
const _renderNowRO = renderNow;
renderNow = function () {
  const r = _renderNowRO.apply(this, arguments), v = $("#v-now");
  try { if (v && !v.querySelector(".rateout")) { const h = roCardHtml(roCands()); if (h) v.insertAdjacentHTML("afterbegin", h); } } catch (e) { noteErr("rateout: now", e); }
  return r;
};
/* spot page: note the open (and the prediction shown), and ask about this spot if one of its windows is waiting */
const _openSpotRO = openSpot;
openSpot = function (id) {
  const r = _openSpotRO.apply(this, arguments), s = byId[id]; if (!s) return r;
  roNoteOpen(s);
  try { const b = $("#sheetBody"), h = roCardHtml(roCands(id)); if (b && h && !b.querySelector(".rateout")) { const row = b.querySelector("#outcomeBtn"); row && row.parentElement !== b ? row.parentElement.insertAdjacentHTML("afterend", h) : b.insertAdjacentHTML("afterbegin", h); } } catch (e) { noteErr("rateout: spot", e); }
  return r;
};

function roClose(keys) { for (const k of keys) { if (!RO_DONE.includes(k)) RO_DONE.push(k); delete RO_DRAFT[k]; } roSave(); document.querySelectorAll(".rateout").forEach(x => keys.includes(x.dataset.rk) && x.remove()); }
document.addEventListener("click", async e => {
  const box = e.target.closest(".rateout"); if (!box) return;
  const t = e.target.closest("[data-opt],[data-rodis],[data-rosend]"); if (!t) return;
  const key = box.dataset.rk;
  if (t.dataset.opt != null) {   // shots.js has already toggled the chip; keep the draft on the device
    const d = RO_DRAFT[key] || (RO_DRAFT[key] = {}), g = t.closest("[data-group-name]").dataset.groupName, on = t.getAttribute("aria-pressed") === "true";
    d[g === "rocolor" ? "color" : "fog"] = on ? t.dataset.opt : ""; roSave();
    const sb = box.querySelector("[data-rosend]"); if (sb) sb.disabled = !d.color; return;
  }
  const { cands, c } = roFind(box);
  if (t.hasAttribute("data-rodis")) { roClose(cands.length ? cands.map(x => x.w.key) : [key]); return; }   // not now: this window, every spot offered
  if (!c) { roClose([key]); return; }
  const d = RO_DRAFT[key] || {}; if (!d.color) return;
  const pred = RO_PRED[key] || roBundle(c.s, c.w, "after");
  const o = { spot: c.s.id, t: String(c.w.peak.getTime()), kind: c.w.kind, rating: "", keepers: "", sky: "", fog: d.fog || "", color: d.color, species: "", ebird: "", sqm: "",
    notes: `quick rating (spot ${c.why} that day)`, pred: JSON.stringify(pred) };
  OUTQ.push(o); store.set("outq", OUTQ);
  LOG.unshift({ id: c.s.id, t: c.w.peak.getTime(), c: `${c.w.kind}: colour ${d.color === "strong" ? "great" : d.color}${d.fog ? ", fog " + d.fog : ""}` }); store.set("log", LOG.slice(0, 300));
  roClose(cands.length ? cands.map(x => x.w.key) : [key]); haptic();
  const left = await flushOutcomes(); toast(left ? "Saved; will send when online" : "Thanks: sent for checking");
});
document.addEventListener("change", e => {
  const sel = e.target.closest("[data-rospot]"); if (!sel) return; const box = sel.closest(".rateout");
  const ids = (box.dataset.roIds || "").split(","), cands = roCands().filter(c => ids.includes(c.s.id)), c = cands.find(x => x.s.id === sel.value);
  if (!c) return; box.dataset.rk = c.w.key; box.innerHTML = roCardInner(c, cands);
});
roPrune();
