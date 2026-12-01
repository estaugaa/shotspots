"""Night sky: how often the sky was actually clear for a given forecast (roadmap 3.3, Night scoring onto measured truth).

Truth (MEASURED): airport reports (IEM ASOS) through each night's dark hours (sunset + 90 min to sunrise - 90 min): the
share of routine reports with nothing but CLR/SKC/FEW. Automated stations see cloud only below 12,000 ft, so this is
"clear of low and mid cloud"; high cloud is invisible to them.
Forecast: Open-Meteo's same-day GFS runs (the archive keeps low/mid/high only for the same day, which is how the app plans
tonight): per night, the mean over those hours of max(low, mid) cloud ("lowmid") and of high cloud.
Fit: observed clear share against forecast lowmid, isotonic (more forecast cloud never means clearer), per region and
nationally; trained on nights before HOLDOUT, tested after, and compared with the app's old rule (its step function of
cloud cover) applied to the same lowmid forecast. The app uses the measured curve only if it beats the old rule on the
held-out nights ("live": true); high cloud keeps the old step (forecast only, ESTIMATED).
Run monthly by the scheduler (job=nightcal); training rows are cached in data/nightcal/rows/.
Output: feed/nightcal.json {curve: [[lowmid %, clear share], ...] national, regions: {...}, heldout, live}.
"""
import datetime as dt, hashlib, io, time
import numpy as np
from .common import soft_fail, http, write_json, DATA, log, utcnow, iso
from .sunlite import sun_times

VERSION = 1
START = dt.date(2025, 3, 1)
HOLDOUT = dt.date(2026, 3, 1)
PER_REGION = 8
GRID = list(range(0, 101, 10))
DIR = DATA / "nightcal"
PREV = "https://previous-runs-api.open-meteo.com/v1/forecast"
CLEAR = ("CLR", "SKC", "FEW", "NSC", "NCD")


def old_clear(cc):
    """The app's night rule until Dec 2026 (app/sky.js): forecast cloud cover -> clear factor."""
    return 1.0 if cc <= 10 else 0.8 if cc <= 30 else 0.5 if cc <= 50 else 0.25 if cc <= 70 else 0.06


def report_clear(row):
    """True / False for one report's sky (layers 1-3), None if not reported."""
    cov = [row.get(f"skyc{i}") for i in (1, 2, 3)]
    cov = [c.strip() for c in cov if isinstance(c, str)]
    cov = [c for c in cov if c and c != "M"]
    return None if not cov else all(c in CLEAR for c in cov)


def night_window(lat, lon, d):
    """(start, end) UTC datetimes of the dark hours after sunset on local solar date d, or None."""
    s0, ss = sun_times(lat, lon, d)
    r1, _ = sun_times(lat, lon, d + dt.timedelta(days=1))
    if ss is None or r1 is None:
        return None
    a, b = ss + dt.timedelta(minutes=90), r1 - dt.timedelta(minutes=90)
    return (a, b) if b - a >= dt.timedelta(hours=2) else None


def fit_curve(x, y, grid=GRID):
    """Isotonic (non-increasing) fit of y on x, read off at grid points."""
    from sklearn.isotonic import IsotonicRegression
    ir = IsotonicRegression(increasing=False, y_min=0, y_max=1, out_of_bounds="clip").fit(x, y)
    return [[g, round(float(v), 3)] for g, v in zip(grid, ir.predict(grid))]


def interp(curve, x):
    xs, ys = [c[0] for c in curve], [c[1] for c in curve]
    return float(np.interp(x, xs, ys))


def nights(st, a, f, days):
    """Rows per night: observed clear share, forecast lowmid / high / total means. a: reports with t; f: hourly frame."""
    import pandas as pd
    out = []
    for d in days:
        w = night_window(st["lat"], st["lon"], d)
        if not w:
            continue
        t0, t1 = pd.Timestamp(w[0]), pd.Timestamp(w[1])
        r = a[(a.t >= t0) & (a.t <= t1)]
        obs = [report_clear(x) for x in r.to_dict("records")]
        obs = [o for o in obs if o is not None]
        fw = f[(f.index >= t0.floor("h")) & (f.index <= t1.ceil("h"))]
        if len(obs) < 4 or len(fw) < 3:
            continue
        out.append({"st": st["id"], "region": st["region"], "night": d.isoformat(), "clear": round(sum(obs) / len(obs), 3), "n_obs": len(obs),
                    "lowmid": round(float(np.maximum(fw.cloud_cover_low, fw.cloud_cover_mid).mean()), 1),
                    "high": round(float(fw.cloud_cover_high.mean()), 1), "cc": round(float(fw.cloud_cover.mean()), 1)})
    return out


def score(curve, rows):
    p_new = np.array([interp(curve, x) for x in rows.lowmid])
    p_old = np.array([old_clear(x) for x in rows.lowmid])
    y = rows.clear.to_numpy()
    return {"n": int(len(rows)), "mae_measured": round(float(np.abs(p_new - y).mean()), 4), "mae_old_rule": round(float(np.abs(p_old - y).mean()), 4),
            "brier_measured": round(float(((p_new - y) ** 2).mean()), 4), "brier_old_rule": round(float(((p_old - y) ** 2).mean()), 4)}


def run(budget_min=300):
    import pandas as pd
    from . import fognat
    t_end = time.time() + budget_min * 60
    stations = fognat.station_list({})
    pick = {r: sorted([s for s in stations if s["region"] == r], key=lambda s: hashlib.sha1(("n" + s["id"]).encode()).hexdigest())[:PER_REGION]
            for r in fognat.REGIONS}
    end = utcnow().date() - dt.timedelta(days=2)
    rows_dir = DIR / "rows"
    rows_dir.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for reg, sts in pick.items():
        for st in sts:
            p = rows_dir / f"{st['id']}.csv.gz"
            if p.exists() and (time.time() - p.stat().st_mtime) < 25 * 86400:
                continue
            if time.time() > t_end:
                open(".more", "w").write("1")
                break
            try:
                ra = http(fognat.IEM, params=[("station", st["id"]), ("data", "skyc1"), ("data", "skyc2"), ("data", "skyc3"),
                                              ("year1", START.year), ("month1", START.month), ("day1", START.day), ("year2", end.year), ("month2", end.month), ("day2", end.day),
                                              ("tz", "Etc/UTC"), ("format", "onlycomma"), ("latlon", "no"), ("missing", "M"), ("direct", "no"), ("report_type", 3)], timeout=600).text
                sky = pd.read_csv(io.StringIO(ra), na_values=["M"], keep_default_na=False)
                sky["t"] = pd.to_datetime(sky["valid"], utc=True)
                parts, y0 = [], START
                while y0 <= end:
                    y1 = min(end, dt.date(y0.year, 12, 31))
                    h = http(PREV, params={"latitude": st["lat"], "longitude": st["lon"], "start_date": y0.isoformat(), "end_date": y1.isoformat(),
                                           "hourly": "cloud_cover,cloud_cover_low,cloud_cover_mid,cloud_cover_high", "models": "gfs_seamless", "timezone": "UTC"}, timeout=300).json().get("hourly")
                    fr = fognat._frame(h)
                    if fr is not None:
                        parts.append(fr)
                    y0 = y1 + dt.timedelta(days=1)
                    time.sleep(2)
                if not parts:
                    continue
                days = [START + dt.timedelta(days=i) for i in range((end - START).days)]
                pd.DataFrame(nights(st, sky, pd.concat(parts), days)).to_csv(p, index=False, compression="gzip")
                fetched += 1
            except Exception as e:
                if "429" in str(e):
                    break
                soft_fail(f"nightcal: {st['id']}", e)
    files = list(rows_dir.glob("*.csv.gz"))
    D = pd.concat([pd.read_csv(p) for p in files], ignore_index=True) if files else pd.DataFrame()
    if len(D) < 2000:
        write_json("nightcal.json", {"gen": iso(utcnow()), "v": VERSION, "live": False, "note": f"building ({len(D)} nights so far)"})
        return f"building: {len(D)} nights from {len(files)} stations ({fetched} fetched this run)"
    D["night_d"] = pd.to_datetime(D.night).dt.date
    tr, te = D[D.night_d < HOLDOUT], D[D.night_d >= HOLDOUT]
    curve = fit_curve(tr.lowmid, tr.clear)
    held = score(curve, te)
    regions = {}
    for reg, g in D.groupby("region"):
        gtr, gte = g[g.night_d < HOLDOUT], g[g.night_d >= HOLDOUT]
        if len(gtr) >= 300 and len(gte) >= 100:
            regions[reg] = {"curve": fit_curve(gtr.lowmid, gtr.clear), "heldout": score(fit_curve(gtr.lowmid, gtr.clear), gte), "stations": int(g.st.nunique())}
    live = held["brier_measured"] < held["brier_old_rule"]
    write_json("nightcal.json", {"gen": iso(utcnow()), "v": VERSION, "live": bool(live), "curve": fit_curve(D.lowmid, D.clear), "heldout": held,
                                 "train": {"nights": int(len(tr)), "stations": int(D.st.nunique()), "from": START.isoformat(), "holdout_from": HOLDOUT.isoformat()},
                                 "regions": regions,
                                 "note": "share of airport reports clear below 12,000 ft through the dark hours, by forecast low/mid cloud (same-day GFS); high cloud is forecast only"})
    return (f"{len(D)} nights, {D.st.nunique()} stations; held-out Brier measured {held['brier_measured']} vs old rule {held['brier_old_rule']}"
            f" -> {'live' if live else 'old rule kept'}")
