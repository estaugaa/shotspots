/* Weekly review (pipeline/review.py -> feed/review.json): one page with accuracy by truth source, what changed and what
   is stale. Opened from Settings > Weekly review, or the link #review. The staleness list (pipeline/staleness.py ->
   feed/staleness.json) also shows by the problem-report button in Settings. */
"use strict";
function rvVal(s, v) {
  if (v == null || v === "") return "–";
  if (typeof v === "number" && s.id === "fog_lowcloud") return Math.round(v * 100) + "%";
  return esc(String(v));
}
function rvProbs(list) {
  if (!list || !list.length) return `<p class="muted">Every data job is on schedule, ok, and has no repeating skipped errors.</p>`;
  return `<ul class="plain status">${list.map(p => `<li class="bad">✗ <b>${esc(p.job)}</b> ${esc(p.problem)}<br><small class="muted">${esc(p.note || "")}${p.rerun ? " · re-started if its workflow has not run in 12 h" : ""}</small></li>`).join("")}</ul>`;
}
function reviewHtml(r) {
  if (!r) return `<p class="muted">No weekly review yet. The first one is written on Monday's weekly run.</p>`;
  const day = t => new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  let h = `<p class="muted">Week ${esc(day(r.week_from))} to ${esc(day(r.gen))}. Numbers are what the data shows; a source with nothing new says so.</p>`;
  h += `<p class="label">Needs a look</p>${r.attention && r.attention.length ? `<ul class="plain">${r.attention.map(a => `<li>${esc(a)}</li>`).join("")}</ul>` : `<p class="muted">Nothing this week.</p>`}`;
  h += `<p class="label">Accuracy by truth source</p><ul class="plain rvsrc">${(r.sources || []).map(s => `<li><b>${esc(s.title)}</b> <span class="prov p-${esc((s.kind || "").toLowerCase())}">${esc(KIND_TAG[s.kind] || s.kind || "")}</span><br>
    <b>${rvVal(s, s.value)}</b> ${esc(s.unit || "")}${s.prev != null ? ` <span class="muted">(last week ${rvVal(s, s.prev)})</span>` : ""}${s.n != null ? ` <span class="muted">· n=${esc(String(s.n))}</span>` : ""}
    ${s.extra ? `<br><small class="muted">${esc(s.extra)}</small>` : ""}</li>`).join("")}</ul>`;
  h += `<p class="label">What changed</p>${r.decisions && r.decisions.length ? `<ul class="plain">${r.decisions.map(d => `<li><small class="muted">${esc(d.date)}</small> ${esc(d.text)}</li>`).join("")}</ul>` : `<p class="muted">No decisions logged this week.</p>`}`;
  h += r.tuner && r.tuner.length ? `<ul class="plain">${r.tuner.map(t => `<li><small class="muted">${esc(t.at || "")}</small> ${t.rollback ? "<b>Rolled back:</b> " : ""}Tuner: ${esc(t.change || "")}</li>`).join("")}</ul>` : `<p class="muted">${esc(r.tuner_note || "")}</p>`;
  h += `<p class="label">Stale or failing</p>${rvProbs(r.stale)}`;
  return h;
}
async function openReview() {
  const el = ensureSheet("reviewSheet", "Weekly review"), b = el.querySelector(".sheetbody");
  b.innerHTML = `<p class="muted">Loading…</p>`; el.hidden = false;
  try { b.innerHTML = reviewHtml(await feedGet("review")); } catch (e) { noteErr("review: open", e); b.innerHTML = `<p class="muted">Couldn't load the weekly review.</p>`; }
}
{ const _rsRV = renderSettings; renderSettings = function () {
    const r = _rsRV.apply(this, arguments);
    const put = async () => {
      const b = $("#setBody"); if (!b) return;
      if (!b.querySelector(".rvbox")) {
        const rv = await feedGet("review").catch(() => null); if (b.querySelector(".rvbox")) return;
        const n = rv && rv.attention ? rv.attention.length : 0;
        b.insertAdjacentHTML("afterbegin", `<div class="rvbox"><button class="btn wide" id="rvOpen">📋 Weekly review${rv ? ` <small class="muted">${n ? n + " to look at" : "nothing to look at"}</small>` : ""}</button></div>`);
      }
      const d = b.querySelector(".dbgbox");
      if (d && !d.querySelector(".stalebox")) { const st = await feedGet("staleness").catch(() => null); if (st && !d.querySelector(".stalebox")) d.insertAdjacentHTML("afterbegin", `<div class="stalebox"><p class="label">Data jobs</p>${rvProbs(st.problems)}</div>`); }
    };
    put(); setTimeout(put, 700); return r; }; }
document.addEventListener("click", e => { if (e.target.closest("#rvOpen")) openReview(); });
(function () { if (/^#review\b/.test(location.hash)) { history.replaceState(null, "", location.pathname); const go = n => FEED.m ? openReview() : n > 0 && setTimeout(() => go(n - 1), 500); setTimeout(() => go(30), 300); } })();
