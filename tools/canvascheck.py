"""Is mid/high cloud a colour canvas? Test the sky formula's canvas curve on each truth source, held out by day.

The formula (app.js skyCalc, camtruth.sky_q) scores canvasFloor at under 10% mid/high cloud, rising to 1 at 50%.
canvasFloor above 1 turns it around (clear scores above partly cloudy); 1 makes 10-70% flat. For each source:
  rho    Spearman of canvas (max(mid, 0.9 high)) with the outcome, all rows and rows with no rain and low cloud < 45%
  fit    canvasFloor chosen on the other days (5 day-folds, tuner.fold_of), held-out Spearman vs the current value, and
         the 5th percentile of the gain over a day bootstrap
Sources: ridge = ALERTCalifornia frames facing the sun (within 50 deg); road = road cameras; photos = rated Commons
sky photos (tuner loaders). Change the curve only if ridge and photos agree.

    python tools/canvascheck.py        (needs data/ from the data branch)
"""
import datetime as dt, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from pipeline import tuner
from pipeline.camtruth import _spearman

FLOORS = (0.2, 0.32, 0.45, 0.6, 0.8, 1.0, 1.25, 1.5, 2.0)


def canvas(r): return max(r["mid"], r["high"] * 0.9)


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
    sources = {"ridge": [r for r in web if r["region"] == "ac" and r.get("face") is not None and r["face"] <= 50],
               "road": [r for r in web if r["region"] != "ac"], "photos": tuner.load_photos()}
    print(f"current {cur}")
    for k, rows in sources.items():
        o = check(k, rows, cur)
        print(f"\n{k}: {o['n']} rows, {o['days']} days; canvas rho {o.get('rho')} (no rain, low < 45%: {o.get('rho_calm')})")
        if "all_days" in o: print("  Spearman by canvasFloor, all days: " + ", ".join(f"{fl:g}: {v}" for fl, v in o["all_days"].items()))
        if "heldout" in o: print(f"  held out by day: {o['heldout']} vs current {o['current']} (gain 5th pct {o['gain_p05']}); fold picks {o['fold_picks']}")


if __name__ == "__main__":
    main()
