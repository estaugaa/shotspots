"""Is mid/high cloud a colour canvas? Test the sky formula's canvas curve on each truth source, held out by day.

The formula (app.js skyCalc, camtruth.sky_q) scores canvasFloor at under 10% mid/high cloud, rising to 1 at 50%.
canvasFloor above 1 turns it around (clear scores above partly cloudy); 1 makes 10-70% flat. For each source:
  rho    Spearman of canvas (max(mid, 0.9 high)) with the outcome, all rows and rows with no rain and low cloud < 45%
  fit    canvasFloor chosen on the other days (5 day-folds, tuner.fold_of), held-out Spearman vs the current value, and
         the 5th percentile of the gain over a day bootstrap
Sources: ridge = ALERTCalifornia frames facing the sun (within 50 deg); road = road cameras; photos = rated Commons
sky photos (tuner loaders). Change the curve only if ridge and photos agree.

With the history sets (data/hist, Mar 2024 on) the same test runs on cloud that was MEASURED by satellite (GOES cloud-top
shares in a ~50 km box: low < 2 km, mid 2-6 km, high > 6 km) and on HRRR's day-ahead forecast:
  photos_goes / photos_hrrr  rated Commons sky photos within 50 km of an airport (data/hist/colour), y = vivid sky share
  ridge_goes                 the ridge frames with GOES at the nearest airport within 50 km (same local date and event)
'shape' is the mean percentile of the outcome by canvas bin on calm skies (low < 45%, no rain), and photos_goes is split
by season. Caveat: GOES counts each pixel once by its top, so high cloud hides what is under it, and thin cirrus the height
retrieval skips counts as clear.

    python tools/canvascheck.py        (needs data/ from the data branch)
"""
import csv, gzip, math, datetime as dt, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from pipeline import tuner, archive
from pipeline.common import DATA
from pipeline.camtruth import _spearman

FLOORS = (0.2, 0.32, 0.45, 0.6, 0.8, 1.0, 1.25, 1.5, 2.0)


def canvas(r): return max(r["mid"], r["high"] * 0.9)


BINS = (0, 10, 30, 50, 70, 101)
SEASON = {12: "DJF", 1: "DJF", 2: "DJF", 3: "MAM", 4: "MAM", 5: "MAM", 6: "JJA", 7: "JJA", 8: "JJA", 9: "SON", 10: "SON", 11: "SON"}


def _f(x):
    try: return float(x)
    except (TypeError, ValueError): return None


def _gz(p):
    try: return list(csv.DictReader(gzip.open(p, "rt", encoding="utf-8")))
    except FileNotFoundError: return []


def load_colour(kind):
    """Rated sky photos with GOES ('g') or HRRR day-ahead ('h') low/mid/high; no rain or sun-gap input in this set."""
    rows = []
    for r in _gz(DATA / "hist" / "colour" / "colour.csv.gz"):
        v = {k: _f(r.get(f"{kind}_{k}")) for k in ("low", "mid", "high")}; y = _f(r.get("vivid_sky"))
        if None in v.values() or y is None: continue
        rows.append(dict(v, pop=0, p_low=None, p_mid=None, y=y, day=r["date"], event=r["event"], region=r["sid"]))
    return rows


def _km(a, b, c, d):
    return 6371 * math.hypot(math.radians(c - a), math.radians(d - b) * math.cos(math.radians(a)))


def ridge_goes(ridge, today):
    """Ridge rows with low/mid/high replaced by GOES at the nearest airport (<= 50 km), same local date and event."""
    st = {}
    for r in archive.read("skill", str(today - dt.timedelta(days=40)), "date"):
        if _f(r.get("lat")) is not None and _f(r.get("lon")) is not None: st[r["sid"]] = (float(r["lat"]), float(r["lon"]))
    where = {}
    for a in archive.read("camtruth", str(today - dt.timedelta(days=tuner.WEBCAM_DAYS)), "date"):
        if a.get("src") == "ac" and _f(a.get("lat")) is not None: where[(a["cam"], a.get("h"))] = (float(a["lat"]), float(a["lon"]), a.get("t"))
    goes = {}
    for m in sorted({r["day"][:7] for r in ridge} | {(dt.date.fromisoformat(r["day"]) - dt.timedelta(days=1)).isoformat()[:7] for r in ridge}):
        for g in _gz(DATA / "hist" / "goes" / f"{m}.csv.gz"): goes[(g["date"], g["sid"], g["kind"])] = g
    out = []
    for r in ridge:
        w = where.get((r["cam"], r["h"]))
        if not w or not w[2]: continue
        lat, lon, t = w
        local = (dt.datetime.fromisoformat(t.replace("Z", "+00:00")) + dt.timedelta(hours=lon / 15)).date().isoformat()
        sid, km = min(((s, _km(lat, lon, *p)) for s, p in st.items()), key=lambda x: x[1], default=(None, 99))
        g = goes.get((local, sid, r["event"])) if km <= 50 else None
        if not g or _f(g["low"]) is None: continue
        out.append(dict(r, low=_f(g["low"]), mid=_f(g["mid"]), high=_f(g["high"])))
    return out


def shape(rows):
    """Mean percentile of y per canvas bin, calm skies only: {bin label: (n, mean pct)}."""
    calm = [r for r in rows if (r.get("pop") or 0) < 60 and r["low"] < 45]
    if len(calm) < 30: return {}
    o = sorted(range(len(calm)), key=lambda i: calm[i]["y"]); pct = [0.0] * len(calm)
    for k, i in enumerate(o): pct[i] = k / (len(calm) - 1)
    out = {}
    for lo, hi in zip(BINS, BINS[1:]):
        p = [pct[i] for i, r in enumerate(calm) if lo <= canvas(r) < hi]
        out[f"{lo}-{min(hi, 100)}"] = (len(p), round(sum(p) / len(p), 2) if p else None)
    return out


def check(name, rows, cur):
    days = len({r["day"] for r in rows})
    out = {"n": len(rows), "days": days}
    if len(rows) < 30: return out
    out["rho"] = _spearman([canvas(r) for r in rows], [r["y"] for r in rows])
    calm = [r for r in rows if (r.get("pop") or 0) < 60 and r["low"] < 45]
    out["rho_calm"] = _spearman([canvas(r) for r in calm], [r["y"] for r in calm]) if len(calm) >= 30 else None
    prm = lambda fl: dict(cur, canvasFloor=fl)
    out["all_days"] = {fl: tuner._sp(rows, prm(fl)) for fl in FLOORS}
    if days < 5: return out
    pick = {}
    for f in range(tuner.FOLDS):
        train = [r for r in rows if tuner.fold_of(r["day"]) != f]
        sc = {fl: tuner._sp(train, prm(fl)) for fl in FLOORS}
        pick[f] = max(FLOORS, key=lambda fl: (sc[fl] if sc[fl] is not None else -9, -abs(fl - cur["canvasFloor"])))
    qa = [tuner._q(r, prm(pick[tuner.fold_of(r["day"])])) for r in rows]; qb = [tuner._q(r, cur) for r in rows]
    y = [r["y"] for r in rows]
    out.update(fold_picks=sorted(pick.values()), heldout=_spearman(qa, y), current=_spearman(qb, y), gain_p05=tuner._boot_gain(rows, qa, qb, seed=name))
    return out


def main():
    today = dt.datetime.now(dt.timezone.utc).date(); cur = tuner.current_weights()
    web = tuner.load_webcams(today)
    ridge = [r for r in web if r["region"] == "ac" and r.get("face") is not None and r["face"] <= 50]
    sources = {"ridge": ridge, "road": [r for r in web if r["region"] != "ac"], "photos": tuner.load_photos(),
               "ridge_goes": ridge_goes(ridge, today), "photos_goes": load_colour("g"), "photos_hrrr": load_colour("h")}
    print(f"current {cur}")
    for k, rows in sources.items():
        o = check(k, rows, cur)
        print(f"\n{k}: {o['n']} rows, {o['days']} days; canvas rho {o.get('rho')} (no rain, low < 45%: {o.get('rho_calm')})")
        if "all_days" in o: print("  Spearman by canvasFloor, all days: " + ", ".join(f"{fl:g}: {v}" for fl, v in o["all_days"].items()))
        if "heldout" in o: print(f"  held out by day: {o['heldout']} vs current {o['current']} (gain 5th pct {o['gain_p05']}); fold picks {o['fold_picks']}")
        sh = shape(rows)
        if sh: print("  shape (calm skies, canvas bin: n, mean percentile): " + ", ".join(f"{k}: {n}, {m}" for k, (n, m) in sh.items()))
    for s in ("DJF", "MAM", "JJA", "SON"):
        rows = [r for r in sources["photos_goes"] if SEASON[int(r["day"][5:7])] == s]
        o = check("pg" + s, rows, cur)
        best = max(o["all_days"], key=lambda fl: o["all_days"][fl] or -9) if "all_days" in o else None
        print(f"photos_goes {s}: {o['n']} rows, {o['days']} days; canvas rho {o.get('rho')} (calm {o.get('rho_calm')}); "
              f"best floor on all days {best}; held out {o.get('heldout')} vs current {o.get('current')} (gain 5th pct {o.get('gain_p05')})")


if __name__ == "__main__":
    main()
