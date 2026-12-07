"""Forecast post-processing for low cloud (ROADMAP 2.2/5.2; Eric approved Dec 7), fitted nightly inside job=leadgrade on
the airport pairs (data/archive/leadfc forecasts x skill.py's airport reports), per region (west/east of 100 W) and lead
day, held out by day (fit on even days, test on odd, then the reverse; pooled):

  blend   weights over the independent models (best_match = GFS/HRRR, ECMWF, ICON, GEM once each has 200+ events
          there) chosen on the fit half to minimise mean absolute error, in steps of 0.1
  cal     median-bin calibration of the blend (10% bins, 15+ pairs a bin, else unchanged): the median, not the mean, is
          what minimises absolute error (mean bins made MAE worse everywhere, which is why calibration never switched on)
  deck    chance of a low deck (observed >= 70%: broken or overcast below 6,500 ft) by logistic regression on GFS and
          ECMWF low and mid cloud

Each switches on only where held-out results beat the app's default (best_match raw): blend+cal by 1+ point of MAE,
deck by 0.01+ Brier against both climatology and a yes/no deck from the default; with 400+ held-out events over 7+ days.
Refitted nightly, so it switches itself off when it stops helping. Applied by app/modelpick.js only within the hours
ahead the events were graded at. The experiment that chose these (Dec 7, 6,170 events) re-runs as tools/mosexp.py.
"""
import itertools
import numpy as np

BLEND = ("best_match", "ecmwf_ifs025", "icon_seamless", "gem_seamless")
MIN_N, MIN_DAYS, MIN_GAIN, MIN_BRIER = 400, 7, 1.0, 0.01
DECK = 70


def binfit(x, y):
    b = {}
    for xi, yi in zip(x, y): b.setdefault(min(9, int(xi // 10)), []).append(yi)
    return {k: float(np.median(v)) for k, v in b.items() if len(v) >= 15}


def binapply(m, x):
    return [m.get(min(9, int(xi // 10)), xi) for xi in x]


def blend_fit(rows, models):
    """Weights (sum 1, steps of 0.1) minimising MAE of the blend's low cloud on rows."""
    obs = np.array([r["obs"] for r in rows]); X = np.array([[r["f"][m][0] for m in models] for r in rows])
    best, bw = None, None
    for c in itertools.product(range(11), repeat=len(models)):
        if sum(c) != 10: continue
        w = np.array(c) / 10; e = float(np.mean(np.abs(X @ w - obs)))
        if best is None or e < best - 1e-9: best, bw = e, w
    return [round(float(x), 1) for x in bw]


def _blend(rows, models, w):
    return [float(sum(wi * r["f"][m][0] for wi, m in zip(w, models))) for r in rows]


def _feats(r):
    g, e = r["f"]["best_match"], r["f"]["ecmwf_ifs025"]
    return [1, e[0] / 100, g[0] / 100, e[1] / 100, g[1] / 100, e[0] / 100 * g[0] / 100]


def logit_fit(X, y, it=300, lr=0.1, l2=1e-3):
    w = np.zeros(X.shape[1])
    for _ in range(it):
        p = 1 / (1 + np.exp(-(X @ w))); w -= lr * (X.T @ (p - y) / len(y) + l2 * w)
    return w


def fit(events, hours=None):
    """events: [{"day": ordinal, "obs": observed low, "f": {model: (low, mid)}}] for one region and lead day.
    -> {"models", "weights", "bins", "deck": {"coef"}, "test": {...}, "on": {"blend": bool, "deck": bool}}"""
    days = {r["day"] for r in events}
    cover = {m: sum(1 for r in events if m in r["f"]) for m in BLEND}
    models = [m for m in BLEND if cover[m] >= MIN_N / 2]
    out = {"n": len(events), "days": len(days), "cover": cover, "on": {"blend": False, "deck": False}}
    if "best_match" not in models or "ecmwf_ifs025" not in models: return {**out, "why": "needs GFS and ECMWF"}
    rows = [r for r in events if all(m in r["f"] for m in models)]
    acc = {"default": [], "blend": [], "blend+cal": [], "obs": [], "p": [], "p_clim": [], "p_yesno": [], "deck": []}
    for par in (0, 1):
        tr = [r for r in rows if r["day"] % 2 == par]; te = [r for r in rows if r["day"] % 2 != par]
        if len(tr) < 50 or len(te) < 50: continue
        w = blend_fit(tr, models); bt, be = _blend(tr, models, w), _blend(te, models, w)
        m = binfit(bt, [r["obs"] for r in tr])
        acc["default"] += [r["f"]["best_match"][0] for r in te]; acc["blend"] += be; acc["blend+cal"] += binapply(m, be)
        acc["obs"] += [r["obs"] for r in te]
        ytr = np.array([r["obs"] >= DECK for r in tr], float)
        cw = logit_fit(np.array([_feats(r) for r in tr]), ytr)
        acc["p"] += list(1 / (1 + np.exp(-(np.array([_feats(r) for r in te]) @ cw))))
        acc["p_clim"] += [float(ytr.mean())] * len(te); acc["p_yesno"] += [float(r["f"]["best_match"][0] >= 75) for r in te]
        acc["deck"] += [float(r["obs"] >= DECK) for r in te]
    n = len(acc["obs"])
    if n:
        o = np.array(acc["obs"]); mae = lambda k: round(float(np.mean(np.abs(np.array(acc[k]) - o))), 2)
        y = np.array(acc["deck"]); br = lambda k: round(float(np.mean((np.array(acc[k]) - y) ** 2)), 4)
        t = {"n_test": n, "mae_default": mae("default"), "mae_blend": mae("blend"), "mae_blend_cal": mae("blend+cal"),
             "brier_deck": br("p"), "brier_clim": br("p_clim"), "brier_default_yesno": br("p_yesno"), "deck_rate": round(float(y.mean()), 3)}
        out["test"] = t
        ok = n >= MIN_N and len(days) >= MIN_DAYS
        out["on"]["blend"] = bool(ok and t["mae_blend_cal"] <= t["mae_default"] - MIN_GAIN)
        out["on"]["deck"] = bool(ok and t["brier_deck"] <= min(t["brier_clim"], t["brier_default_yesno"]) - MIN_BRIER)
    # what the app uses: refitted on every day
    if len(rows) >= 50:
        w = blend_fit(rows, models)
        out.update({"models": models, "weights": w, "bins": {str(k): round(v, 1) for k, v in sorted(binfit(_blend(rows, models, w), [r["obs"] for r in rows]).items())},
                    "deck": {"coef": [round(float(x), 4) for x in logit_fit(np.array([_feats(r) for r in rows]), np.array([r["obs"] >= DECK for r in rows], float))],
                             "features": "1, ecmwf low, gfs low, ecmwf mid, gfs mid, ecmwf low x gfs low (all /100)", "threshold": DECK}})
    if hours: out["hours"] = hours
    return out
