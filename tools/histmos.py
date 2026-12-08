"""Does training on years of history beat the nightly fit's 7+ days? (Eric, Dec 8.) Re-runnable on Actions:
diag.yml with script=histmos.py -> branch diag-histmos (ux/histmos.txt).

History (data/hist, Mar 2024 on): airport reports at every sunrise/sunset (histfc.py, MEASURED) x HRRR low/mid/high
12-40 h ahead (hrrrhist.py; HRRR is the app's default for days 1-2 in the US) x day-ahead TOTAL cloud from ECMWF, GFS,
ICON and GEM (histfc.py; the previous-runs archive keeps no layers) x GOES cloud-top shares (goeshist.py, MEASURED by
satellite, the only truth above 12,000 ft). Day 1, by region (west/east of 100 W). Methods, all as mos.py fits them:
  default         HRRR low as the app shows it
  cal             HRRR low, median-bin calibrated
  blend+cal       weights (0.1 steps, least MAE) over HRRR low and the other models' total cloud, then median bins
  deck            logistic chance of a low deck (>= 70%) from HRRR low/mid and the models' totals
Held out three ways:
  A  by time inside history: fit before the last 12 months, test on them; fitted on years vs on the 7 days just
     before the test year (what the nightly fit has)
  B  on the nightly archive's own days (data/archive/leadfc x skill, from Nov 30): HRRR layers as the app captured them,
     fit on history before Nov 30 only; next to it mos.py's live fit (7-day, even/odd days) on the same events
  C  GOES: HRRR mid and high against the satellite's mid/high top shares (what airports can't see), raw vs calibrated
     on history (median bins, fit before the last 12 months)

    python tools/histmos.py
"""
import csv, datetime as dt, gzip, pathlib, sys
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import archive, mos   # noqa: E402
from pipeline.common import DATA   # noqa: E402

num = archive.num
TOT = ("ecmwf", "gfs", "icon", "gem")


def _csv(p):
    with gzip.open(p, "rt", encoding="utf-8") as f: yield from csv.DictReader(f)


def load():
    pos = {}
    for r in archive.read("skill", "2000-01-01", "date"): pos[r["sid"]] = (num(r["lat"]), num(r["lon"]))
    ev = {}
    for p in sorted((DATA / "hist" / "fc").glob("*.csv.gz")):
        sid = p.name.split(".")[0]
        if sid not in pos: continue
        for r in _csv(p):
            o = num(r["o_low"]); t = {m: num(r[f"f1_{m}"]) for m in TOT}
            if o is None or any(v is None for v in t.values()): continue
            ev[(sid, r["date"], r["kind"])] = {"sid": sid, "date": r["date"], "kind": r["kind"], "reg": "west" if pos[sid][1] < -100 else "east",
                                               "obs": o, "omid": num(r["o_mid"]), "tot": t}
    for p in sorted((DATA / "hist" / "hrrr").glob("*.csv.gz")):
        for r in _csv(p):
            e = ev.get((r["sid"], r["date"], r["kind"]))
            if e is not None and num(r["low"]) is not None: e["h"] = (num(r["low"]), num(r["mid"]) or 0, num(r["high"]) or 0)
    for p in sorted((DATA / "hist" / "goes").glob("*.csv.gz")):
        for r in _csv(p):
            e = ev.get((r["sid"], r["date"], r["kind"]))
            if e is not None and num(r["cloud"]) is not None: e["g"] = (num(r["low"]), num(r["mid"]), num(r["high"]))
    return [e for e in ev.values() if "h" in e]


MODELS = ("hrrr_low",) + TOT


def rows(es):   # mos.py's row shape: f[model] = (low-ish, mid)
    return [{"day": dt.date.fromisoformat(e["date"]).toordinal(), "obs": e["obs"],
             "f": {"hrrr_low": (e["h"][0], e["h"][1]), **{m: (e["tot"][m], 0) for m in TOT}}, "e": e} for e in es]


def feats(r):
    h = r["e"]["h"]; t = r["e"]["tot"]
    return [1, h[0] / 100, h[1] / 100, h[2] / 100] + [t[m] / 100 for m in TOT] + [h[0] / 100 * t["ecmwf"] / 100]


def fit(tr):
    w = mos.blend_fit(tr, MODELS); bins = mos.binfit(mos._blend(tr, MODELS, w), [r["obs"] for r in tr])
    cal = mos.binfit([r["f"]["hrrr_low"][0] for r in tr], [r["obs"] for r in tr])
    coef = mos.logit_fit(np.array([feats(r) for r in tr]), np.array([r["obs"] >= mos.DECK for r in tr], float), it=600)
    return {"w": w, "bins": bins, "cal": cal, "coef": coef, "clim": float(np.mean([r["obs"] >= mos.DECK for r in tr]))}


def score(m, te):
    o = np.array([r["obs"] for r in te], float); y = (o >= mos.DECK).astype(float)
    d = np.array([r["f"]["hrrr_low"][0] for r in te], float)
    b = np.array(mos.binapply(m["bins"], mos._blend(te, MODELS, m["w"])), float)
    c = np.array(mos.binapply(m["cal"], list(d)), float)
    p = 1 / (1 + np.exp(-(np.array([feats(r) for r in te]) @ m["coef"])))
    mae = lambda x: round(float(np.mean(np.abs(x - o))), 1); br = lambda x: round(float(np.mean((x - y) ** 2)), 4)
    return {"n": len(te), "default": mae(d), "cal": mae(c), "blend+cal": mae(b), "brier_deck": br(p),
            "brier_clim": br(np.full_like(y, m["clim"])), "brier_yesno": br((d >= 75).astype(float)), "rate": round(float(y.mean()), 3)}


def line(k, s):
    return (f"  {k:34s} n {s['n']:6d}  low-cloud MAE: default {s['default']:5.1f}  cal {s['cal']:5.1f}  blend+cal {s['blend+cal']:5.1f}"
            f"   deck Brier {s['brier_deck']:.4f} (clim {s['brier_clim']:.4f}, yes/no {s['brier_yesno']:.4f}, rate {s['rate']})")


def nightly():
    """Nightly archive day-1 airport events: best_match (HRRR) layers as captured, models' totals from history's same
    dates (the live capture saves layers, not totals; the same previous-runs forecasts the app could fetch)."""
    since = "2026-11-30"
    air = {(r["sid"], r["date"], r["kind"]): num(r["o_low"]) for r in archive.read("skill", since, "date") if r.get("model") == "best_match"}
    out = {}
    for r in archive.read("leadfc", since, "date"):
        typ, pid = r["pt"].split(":", 1)
        if typ != "a" or r["lead"] != "1" or air.get((pid, r["date"], r["kind"])) is None: continue
        k = (pid, r["date"], r["kind"]); e = out.setdefault(k, {"obs": air[k], "f": {}, "lon": num(r["lon"])})
        e["f"][r["model"]] = (num(r["low"]), num(r["mid"]) or 0, num(r["high"]) or 0)
    return out


def livepred(live, keys):
    """mos.py's live method (even/odd days of the nightly archive) scored on the given events only."""
    models = [m for m in mos.BLEND if sum(1 for r in live if m in r["f"]) >= mos.MIN_N / 2]
    rows_ = [r for r in live if all(m in r["f"] for m in models)]; P = []
    for par in (0, 1):
        tr = [r for r in rows_ if r["day"] % 2 == par]; te = [r for r in rows_ if r["day"] % 2 != par and r["key"] in keys]
        if len(tr) < 50 or not te: continue
        w = mos.blend_fit(tr, models); b = mos.binapply(mos.binfit(mos._blend(tr, models, w), [r["obs"] for r in tr]), mos._blend(te, models, w))
        cw = mos.logit_fit(np.array([mos._feats(r) for r in tr]), np.array([r["obs"] >= mos.DECK for r in tr], float))
        p = 1 / (1 + np.exp(-(np.array([mos._feats(r) for r in te]) @ cw)))
        P += [(r["obs"], r["f"]["best_match"][0], bi, pi) for r, bi, pi in zip(te, b, p)]
    if not P: return None
    o, d, b, p = (np.array(x, float) for x in zip(*P)); y = (o >= mos.DECK).astype(float)
    return {"n": len(o), "default": round(float(np.mean(np.abs(d - o))), 1), "blend+cal": round(float(np.mean(np.abs(b - o))), 1),
            "brier_deck": round(float(np.mean((p - y) ** 2)), 4)}


def main():
    es = load(); txt = [f"History vs the nightly fit, day 1. MEASURED truth (airports; GOES for mid/high). {len(es)} events with HRRR, "
                       f"{len({e['sid'] for e in es})} airports, {min(e['date'] for e in es)} to {max(e['date'] for e in es)}."]
    split = str(dt.date.fromisoformat(max(e["date"] for e in es)) - dt.timedelta(days=365))
    night = nightly()
    for reg in ("west", "east"):
        R = rows([e for e in es if e["reg"] == reg])
        txt.append(f"\n{reg.upper()}: {len(R)} events, {len({r['e']['sid'] for r in R})} airports")
        tr = [r for r in R if r["e"]["date"] < split]; te = [r for r in R if split <= r["e"]["date"] < "2026-11-30"]
        days = sorted({r["day"] for r in tr})[-7:]; tr7 = [r for r in tr if r["day"] in days]
        if len(tr) < 500 or len(te) < 500: txt.append("  too few"); continue
        m = fit(tr)
        txt.append(f" A. test {split} to 2026-11-29 (held out by time)")
        txt.append(line(f"fitted on years (to {split})", score(m, te)))
        txt.append(line("fitted on the 7 days before", score(fit(tr7), te)))
        txt.append(f"  years' weights {dict(zip(MODELS, m['w']))}; HRRR median bins {dict(sorted(m['cal'].items()))}")
        # B: nightly days. History fitted before them; the live fit (mos.py, best_match/ECMWF low layers) on the same events
        mh = fit([r for r in R if r["e"]["date"] < "2026-11-30"])
        hk = {(r["e"]["sid"], r["e"]["date"], r["e"]["kind"]): r for r in R}
        live, te2 = [], []
        for (sid, d, kind), n in night.items():
            if (n["lon"] < -100) != (reg == "west") or "best_match" not in n["f"]: continue
            day = dt.date.fromisoformat(d).toordinal()
            live.append({"day": day, "obs": n["obs"], "f": {k: v[:2] for k, v in n["f"].items()}, "key": (sid, d, kind)})
            r = hk.get((sid, d, kind)); bm = n["f"]["best_match"]
            if r: te2.append({"day": day, "obs": n["obs"], "f": {"hrrr_low": bm[:2], **{x: (r["e"]["tot"][x], 0) for x in TOT}}, "e": {**r["e"], "h": bm}})
        txt.append(f" B. nightly archive days (from 2026-11-30): {len(live)} day-1 airport events, {len(te2)} with history's model totals")
        lf = mos.fit(live); lt = lf.get("test") or {}
        if lt: txt.append(f"  {'live fit, 7-day even/odd (mos.py)':34s} n {lt['n_test']:6d}  low-cloud MAE: default {lt['mae_default']:5.1f}  blend+cal {lt['mae_blend_cal']:5.1f}"
                          f"   deck Brier {lt['brier_deck']:.4f} (clim {lt['brier_clim']:.4f}, yes/no {lt['brier_default_yesno']:.4f})")
        if len(te2) >= 100:
            keys = {(r["e"]["sid"], r["e"]["date"], r["e"]["kind"]) for r in te2}
            lp = livepred(live, keys)
            if lp: txt.append(f"  {'same events: live fit (7-day)':34s} n {lp['n']:6d}  low-cloud MAE: default {lp['default']:5.1f}  blend+cal {lp['blend+cal']:5.1f}"
                              f"   deck Brier {lp['brier_deck']:.4f}")
            txt.append(line("same events: fitted on history", score(mh, te2)))
        else: txt.append(f"  history-fitted: only {len(te2)} of these events have history's totals yet")
        # C: GOES
        g = [r for r in R if "g" in r["e"]]
        gtr = [r for r in g if r["e"]["date"] < split]; gte = [r for r in g if split <= r["e"]["date"] < "2026-11-30"]
        txt.append(f" C. GOES (top shares in ~50 km): {len(g)} events")
        for i, lay, sub in ((1, "mid", None), (1, "mid", "clear above"), (2, "high", None)):
            keep = (lambda r: r["e"]["h"][2] < 10 and r["e"]["g"][2] < 10) if sub else (lambda r: True)
            gtr_, gte_ = [r for r in gtr if keep(r)], [r for r in gte if keep(r)]
            fx = lambda rs: np.array([r["e"]["h"][i] for r in rs], float); gx = lambda rs: np.array([r["e"]["g"][i] for r in rs], float)
            bins = mos.binfit(list(fx(gtr_)), list(gx(gtr_))); c = np.array(mos.binapply(bins, list(fx(gte_))), float)
            rho = np.corrcoef(np.argsort(np.argsort(fx(gte_))), np.argsort(np.argsort(gx(gte_))))[0, 1]
            txt.append(f"  HRRR {lay:4s} vs GOES {lay}{' (' + sub + ', n ' + str(len(gte_)) + ')' if sub else ''}: MAE raw {np.mean(np.abs(fx(gte_) - gx(gte_))):5.1f}, median-bin calibrated {np.mean(np.abs(c - gx(gte_))):5.1f}; "
                       f"rank corr {rho:.2f}; mean forecast {fx(gte_).mean():4.1f} vs GOES {gx(gte_).mean():4.1f}; bins {dict(sorted(bins.items()))}")
    text = "\n".join(txt); print(text)
    d = ROOT / "ux"; d.mkdir(exist_ok=True); (d / "histmos.txt").write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
