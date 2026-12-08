"""Unified sky/light model (ROADMAP 3.1), SHADOW: one feature model fitted on the truth sets, beside the hand formula.

Instead of skyCalc's hand-written branches (canvas curve, low-deck factors, horizon gap steps, rain cut-off), each input
gets its own fitted step curve and they add up (ridge regression on one-hot bins, plus two interactions the hand formula
already implies: thick low cloud with a high canvas, and rain with clearing). The fitted table (feature, bin, weight) is
small and can later go to the app as a data file.

Inputs used now, because the truth rows carry them:
  low, mid, high cloud; canvas (max(mid, 0.9 high)); cirrus (thin high, little mid); gap toward the sun (cloud at the
  probe point: max(low, 0.6 mid), webcams only; missing is its own bin); rain (pop >= 60 or >= 0.2 mm); clearing (rain in
  the 3 h before, none now; photos only); snow falling; sunrise vs sunset; camera faces the sun (ridge cameras).
Not yet, because no truth row has them: fog vs spot height, fresh snow on the ground, wind for reflections, spot facts
(facing, water, height, forest/waterfall). They are listed in the report under 'missing' so nobody reads them as tested.

Target: each source's outcome turned into a percentile within that source (webcams: colour vs the camera's own median;
image-model vivid share for webcam frames and Commons sky photos; colour: photos near airports with HRRR's day-ahead cloud), sources weighted equally; a per-source intercept is fitted
and dropped (Spearman within a source doesn't see it).
Held out by day (tuner.fold_of: the same day out in every source) and, for webcams, by camera network. Compared with the
app's formula at its current weights on the same rows: Spearman, and the 5th percentile of the gain over a day bootstrap.
It would switch only if better on both truth families (tuner.FAMILY: cameras and photos) with enough days (tuner.MIN_DAYS); until then this is a report:
feed/unified.json and data/unified/log.jsonl. Runs in the weekly tuner job.

    python -m pipeline unified
"""
import json
from .common import utcnow, iso, write_json, DATA
from . import tuner

MISSING = ["fog vs spot height", "fresh snow on the ground", "wind (reflections)", "spot facing", "water", "spot height", "forest/waterfall"]
EDGES = {"low": (10, 30, 45, 60, 75, 90), "mid": (10, 30, 50, 70, 90), "high": (10, 30, 50, 70, 90), "canvas": (10, 20, 35, 50, 70, 85),
         "gap": (15, 30, 45, 60, 80)}
LAMBDA = 0.003   # ridge: a bin holding under ~0.3% of a source's weight is pulled toward 0
D = DATA / "unified"


def _bin(x, edges):
    return sum(x >= e for e in edges)


def features(r):
    """{name: 1} for one row: one bin per curve plus flags; everything here can be computed in the app too."""
    low, mid, high = r["low"], r["mid"], r["high"]
    canvas = max(mid, high * 0.9)
    rain = (r.get("pop") or 0) >= 60
    gap = max(r["p_low"], (r.get("p_mid") or 0) * 0.6) if r.get("p_low") is not None else None
    f = {f"low{_bin(low, EDGES['low'])}": 1, f"mid{_bin(mid, EDGES['mid'])}": 1, f"high{_bin(high, EDGES['high'])}": 1,
         f"canvas{_bin(canvas, EDGES['canvas'])}": 1, "gap_unknown" if gap is None else f"gap{_bin(gap, EDGES['gap'])}": 1}
    if mid < 30 and high >= 70: f["cirrus"] = 1
    if rain: f["rain"] = 1
    if (r.get("prev") or 0) >= 0.5 and not rain: f["clearing"] = 1
    if (r.get("snow") or 0) > 0: f["snowing"] = 1
    if r.get("event") == "sunrise": f["sunrise"] = 1
    if r.get("face") is not None and r["face"] <= 50: f["sun_facing"] = 1
    if low >= 75 and canvas >= 50: f["deck_under_canvas"] = 1
    if rain and (r.get("prev") or 0) >= 0.5: f["rain_after_rain"] = 1
    return f


def _pct(ys):
    o = sorted(range(len(ys)), key=lambda i: ys[i]); p = [0.0] * len(ys)
    for k, i in enumerate(o): p[i] = k / max(1, len(ys) - 1)
    return p


def fit(sources, keep=lambda r: True):
    """Ridge on the features; returns {feature: weight}. Each source: percentile target, equal total weight, own intercept."""
    import numpy as np
    rows, ys, ws, src = [], [], [], []
    for name, rs in sources.items():
        rs = [r for r in rs if keep(r)]
        if not rs: continue
        rows += rs; ys += _pct([r["y"] for r in rs]); ws += [1 / len(rs)] * len(rs); src += [name] * len(rs)
    if not rows: return None
    names = sorted({k for r in rows for k in features(r)} | {f"src:{s}" for s in set(src)})
    ix = {k: i for i, k in enumerate(names)}
    X = np.zeros((len(rows), len(names)))
    for j, (r, s) in enumerate(zip(rows, src)):
        for k in features(r): X[j, ix[k]] = 1
        X[j, ix[f"src:{s}"]] = 1
    w = np.array(ws); y = np.array(ys)   # each source's weights sum to 1
    pen = np.array([1e-9 if k.startswith("src:") else LAMBDA for k in names])   # intercepts (almost) unpenalised
    beta = np.linalg.solve(X.T @ (X * w[:, None]) + np.diag(pen), X.T @ (w * y))
    return {k: round(float(b), 4) for k, b in zip(names, beta) if not k.startswith("src:")}


def predict(model, r):
    return sum(model.get(k, 0.0) for k in features(r))


def evaluate(sources, cur):
    usable = {k: v for k, v in sources.items() if len({r["day"] for r in v}) >= tuner.MIN_DAYS and len(v) >= tuner.MIN_ROWS}
    out = {"sources": {k: {"n": len(v), "days": len({r["day"] for r in v})} for k, v in sources.items()}}
    for k in sources:
        if k not in usable: out["sources"][k]["note"] = f"not enough yet (needs {tuner.MIN_DAYS}+ days and {tuner.MIN_ROWS}+ rows)"
    if not usable:
        out["better_on"] = []; return out
    models = {f: fit(usable, lambda r, f=f: tuner.fold_of(r["day"]) != f) for f in range(tuner.FOLDS)}
    better = []
    for k, rows in usable.items():
        qa = [predict(models[tuner.fold_of(r["day"])], r) for r in rows]; qb = [tuner._q(r, cur) for r in rows]
        y = [r["y"] for r in rows]
        a, b = tuner._spearman(qa, y), tuner._spearman(qb, y)
        lo = tuner._boot_gain(rows, qa, qb, seed="u" + k)
        out["sources"][k].update(heldout=a, formula=b, gain=round(a - b, 3) if a is not None and b is not None else None, gain_p05=lo)
        if lo is not None and lo > 0: better.append(k)
    out["better_on"] = better
    if "webcams" in usable:
        reg = {}
        for name in sorted({r["region"] for r in usable["webcams"]}):
            test = [r for r in usable["webcams"] if r["region"] == name]
            if len(test) < tuner.MIN_ROWS: continue
            m = fit({"webcams": usable["webcams"]}, lambda r, name=name: r["region"] != name)
            reg[name] = {"n": len(test), "model": tuner._spearman([predict(m, r) for r in test], [r["y"] for r in test]),
                         "formula": tuner._sp(test, cur)}
        out["webcam_regions"] = reg
    out["model"] = fit(usable)
    return out


def run():
    today = utcnow().date(); cur = tuner.current_weights()
    sources = {"webcams": tuner.load_webcams(today), "camvivid": tuner.load_camvivid(today), "photos": tuner.load_photos(),
               "colour": tuner.load_colour()}
    ev = evaluate(sources, cur)
    fam = tuner.families(ev)
    verdict = "would switch" if len(fam) >= 2 else f"keep the formula (model better held-out on {', '.join(ev['better_on']) or 'no source'}: {len(fam)} truth family; needs cameras and photos)"
    rec = {"at": iso(utcnow()), "shadow": True, "verdict": verdict, "formula_weights": cur, "missing": MISSING,
           "outcomes": tuner.outcomes_tracking(), **ev}
    D.mkdir(parents=True, exist_ok=True)
    with open(D / "log.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(rec, separators=(",", ":")) + "\n")
    write_json("unified.json", rec, compact=False)
    return f"{verdict}; " + "; ".join(f"{k} model {v.get('heldout', '-')} vs formula {v.get('formula', '-')} ({v['days']} days)" for k, v in ev["sources"].items())
