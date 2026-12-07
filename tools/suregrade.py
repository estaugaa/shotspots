"""Grade the "how sure" label (app/sure.js, roadmap 6.1) against what ridge and road cameras actually saw.

For every camera sunrise/sunset that has day-ahead forecasts from several models (data/archive/leadfc, leads 1-3 days)
and a measured sky colour (data/archive/camtruth: the warmest frame of the event, sky_warm), label the event the way
the app does and ask: for events with the same predicted colour score, does the real colour stray less when the label
says "sure"?
  spread  the models' total cloud disagreement (sd <= 10 sure, <= 20 fair, else unsure), as confidence.js
  pick    the sky score recomputed with each model's cloud (best_match layers shifted to that model's total, as
          sure.js pickRobust): range <= 8 sure, <= 16 fair, else unsure
  app     spread, raised to pick when pick is higher (what sure.js shows, before the fog/deck/data-depth markdowns)
Outcome: |colour - expected colour for that predicted score| (expected = mean colour of the predicted-score decile,
all events). Uncertainty: bootstrap over days (events on one day share the weather). Models in the archive are
best_match, ECMWF, GFS (+ HRRR at short range), not the app's GFS/ECMWF/ICON/GEM: the same rule on a close set.
Not graded here: the satellite rule (needs under-3-hour forecasts) and the ensemble rule (leadgrade.json 'ens').

python tools/suregrade.py [leadfc.csv.gz ...] -- [camtruth.csv.gz ...]   (default: data/archive/...)"""
import csv, glob, gzip, random, statistics as st, sys
from collections import defaultdict
sys.path.insert(0, ".")
from pipeline.camtruth import sky_q, _spearman

DEF = {"canvasFloor": 0.32, "lowBroken": 0.85, "lowDeck": 0.4}
WORD = ["unsure", "fair", "sure"]


def num(x):
    try: return float(x)
    except (TypeError, ValueError): return None


def load(lead_files, cam_files):
    fc = defaultdict(dict)   # (cam, date, event, lead) -> model -> (low, mid, high, pop)
    for f in lead_files:
        for r in csv.DictReader(gzip.open(f, "rt")):
            if not r["pt"].startswith("c:"): continue
            v = tuple(num(r[k]) for k in ("low", "mid", "high", "pop"))
            if None in v[:3]: continue
            fc[(r["pt"][2:], r["date"], r["kind"], int(r["lead"]))][r["model"]] = v
    seen = {}   # (cam, date, event) -> warmest frame's sky_warm, sun-facing flag
    for f in cam_files:
        for r in csv.DictReader(gzip.open(f, "rt")):
            w = num(r["sky_warm"]); k = (r["cam"], r["date"], r["event"])
            if w is None: continue
            face = num(r.get("face")); sf = face is not None and face <= 50
            if k not in seen or w > seen[k][0]: seen[k] = (w, sf or (k in seen and seen[k][1]))
    return fc, seen


def label(models):
    b = models.get("best_match")
    ms = [m for m in ("best_match", "ecmwf_ifs025", "gfs_seamless", "gfs_hrrr") if m in models]
    if not b or len(ms) < 3: return None
    cc = {m: max(models[m][:3]) for m in ms}   # total cloud: the largest layer (the archive keeps layers only)
    sd = st.stdev(cc.values()); mean = st.mean(cc.values())
    spread = 2 if sd <= 10 else 1 if sd <= 20 else 0
    base = b[:3]; cb = max(base); qs = []
    for m in ms:
        t = min(100, max(0, cb + cc[m] - mean)); k = t / cb if cb > 0 else 0
        l, mi, h = (min(100, x * k) for x in base) if cb > 0 else (0, t, 0)
        qs.append(sky_q(l, mi, h, b[3] or 0, None, None, DEF))
    rng = max(qs) - min(qs); pick = 2 if rng <= 8 else 1 if rng <= 16 else 0
    return {"pred": sky_q(*base, b[3] or 0, None, None, DEF), "spread": spread, "pick": pick, "app": max(spread, pick), "sd": sd, "rng": rng}


def grade(rows, key, boot=500, seed=1):
    out = {}
    for lv in (2, 1, 0):
        g = [r for r in rows if r[key] == lv]
        if len(g) < 15: out[WORD[lv]] = {"n": len(g)}; continue
        out[WORD[lv]] = {"n": len(g), "days": len({r["date"] for r in g}), "mean_abs_resid": round(st.mean(abs(r["res"]) for r in g), 2),
                         "rho": round(_spearman([r["pred"] for r in g], [r["obs"] for r in g]), 3)}
    s, u = [r for r in rows if r[key] == 2], [r for r in rows if r[key] == 0]
    if len(s) >= 15 and len(u) >= 15:   # sure minus unsure, mean |residual|, bootstrapped by day
        days = sorted({r["date"] for r in rows}); by = defaultdict(list)
        for r in rows: by[r["date"]].append(r)
        rnd = random.Random(seed); ds, dr = [], []
        for _ in range(boot):
            pick = [r for d in (rnd.choice(days) for _ in days) for r in by[d]]
            A = [r for r in pick if r[key] == 2]; B = [r for r in pick if r[key] == 0]
            if len(A) >= 10 and len(B) >= 10:
                ds.append(st.mean(abs(r["res"]) for r in A) - st.mean(abs(r["res"]) for r in B))
                dr.append(_spearman([r["pred"] for r in A], [r["obs"] for r in A]) - _spearman([r["pred"] for r in B], [r["obs"] for r in B]))
        ds.sort(); dr.sort()
        out["rho_sure_minus_unsure_ci90"] = [round(dr[int(0.05 * len(dr))], 3), round(dr[int(0.95 * len(dr)) - 1], 3)]
        out["sure_minus_unsure"] = {"diff": round(st.mean(abs(r["res"]) for r in s) - st.mean(abs(r["res"]) for r in u), 2),
                                    "ci90": [round(ds[int(0.05 * len(ds))], 2), round(ds[int(0.95 * len(ds)) - 1], 2)]}
    return out


def main(a):
    if "--" in a: i = a.index("--"); lf, cf = a[:i], a[i + 1:]
    else: lf, cf = sorted(glob.glob("data/archive/leadfc/*.csv.gz")), sorted(glob.glob("data/archive/camtruth/*.csv.gz"))
    fc, seen = load(lf, cf)
    rows = []
    for (cam, date, ev, lead), models in fc.items():
        o = seen.get((cam, date, ev)); L = label(models)
        if o is None or L is None: continue
        rows.append({**L, "obs": o[0], "face": o[1], "lead": lead, "date": date})
    if len(rows) < 50: print(f"only {len(rows)} graded events: too few"); return
    q = sorted(r["pred"] for r in rows); cut = [q[int(len(q) * k / 10)] for k in range(1, 10)]
    dec = lambda p: sum(p > c for c in cut); mean_by = defaultdict(list)
    for r in rows: mean_by[dec(r["pred"])].append(r["obs"])
    for r in rows: r["res"] = r["obs"] - st.mean(mean_by[dec(r["pred"])])
    print(f"{len(rows)} camera events with day-ahead forecasts and measured colour, {len({r['date'] for r in rows})} days; "
          f"colour vs predicted score rho {_spearman([r['pred'] for r in rows], [r['obs'] for r in rows]):.3f}")
    for name, sub in [("all leads", rows), ("lead 1 day", [r for r in rows if r["lead"] == 1]), ("sun-facing cameras", [r for r in rows if r["face"]])]:
        print(f"\n== {name} ({len(sub)} events)")
        for key in ("spread", "pick", "app"):
            print(f"  {key:7s}", grade(sub, key))
    print("\nshare labelled sure/fair/unsure:", {k: [round(sum(r[k] == lv for r in rows) / len(rows), 2) for lv in (2, 1, 0)] for k in ("spread", "pick", "app")})
    print("reading: 'sure' should mean the score ranks real colour better (rho_sure_minus_unsure_ci90 above 0) and/or colour strays less "
          "for the same score (sure_minus_unsure ci90 below 0).")


if __name__ == "__main__":
    main(sys.argv[1:])
