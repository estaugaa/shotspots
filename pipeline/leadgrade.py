"""Lead-time grading (ROADMAP 2.2): how good is each forecast model 1, 2 and 3 days ahead, by region?

Each night (scheduler, ~6 PM Pacific) this saves the forecasts for every sunrise and sunset in the next 72 h at
  airports  the stations the forecast check (skill.py) pairs with reports (data/archive/skill, last 14 days)
  webcams   sun-facing ridge cameras (ALERTCalifornia, camtruth face <= 50) that showed sky in the last 14 days. Road
            cameras (OR, CA) are left out: their warm-sky share tracks neither the forecast nor the app's score (Dec 6:
            rho about 0 vs -0.35 to -0.44 at ridge cameras)
from several Open-Meteo models: cloud low/mid/high, rain chance, visibility -> data/archive/leadfc/<month>.csv.gz
(one row per point, event, model and lead day; lead day = ceil(hours ahead / 24)).

It then grades every saved forecast whose event is over against what happened (all MEASURED):
  airports  low and mid cloud (< 6,500 ft, 6,500-12,000 ft), visibility and rain/snow reported at the event (skill.py
            archives these); scored as mean absolute error (cloud), Brier score (rain chance), hits/false alarms (fog:
            visibility under 3 km, the app's fog rule)
  webcams   share of grey (overcast) and warm sky in the camera frame near the event (camtruth, current colour measure);
            scored as Spearman rank correlation of forecast TOTAL cloud with warm sky: NEGATIVE is good (more cloud
            forecast, less warm sky seen); rho_grey is kept for reference (twilight clear sky often reads grey)
by model, lead day and region (west/east of 100 W) -> feed/leadgrade.json.

Model choice ("pick"): for a region and lead day, a model replaces the app's default (best_match) only where it had the
lower low-cloud error on the same airport events, by at least 1 point, with 200+ paired events, and a paired bootstrap
(day blocks) puts the gain above zero in 95% of resamples. Otherwise nothing changes. app/modelpick.js reads the picks and
applies each only within the hours ahead its events were graded at (tests[..].hours; forecasts are saved at ~02 UTC, so
day 1 is ~9-24 h ahead: closer in, the hourly HRRR and airport reports are fresher and nothing was tested).
The pick decides on low cloud and then uses the picked model's whole cloud field: airports can't verify mid cloud (they
see to 12,000 ft); ridge-camera grades (warm sky vs total cloud) are the check on the rest.

Calibration (ROADMAP 5.2), per model, region, lead day and layer (low, mid; airports report cloud up to 12,000 ft, so
high cloud has no truth here): forecast in 10% bins -> observed mean, fitted on even days and tested on odd (or the reverse,
whichever is larger). Bins hold the MEDIAN observed value and the gate is mean absolute error (Eric, Dec 7: settles the
MAE-vs-squared-error question; mean bins suit squared error and made MAE worse everywhere). Switched on ("on": true) only
where the held-out MAE falls by at least GATE_MIN with 200+ test pairs; refitted nightly, so it switches itself off again
when it stops helping. app/modelpick.js applies low cloud from here (and no longer from feed/calib.json). Mid cloud is
fitted and reported but never switched on: airports see only its lower half (see MID_WHY), as skill.py already noted.
Blend, calibrated blend and low-deck chance: pipeline/mos.py (out["mos"]).
"""
import csv, datetime as dt, json, math, random, statistics, time, zlib
import requests
from .common import soft_fail, DATA, log, write_json, iso, utcnow
from .sunlite import sun_times
from . import archive

MODELS = ("best_match", "gfs_hrrr", "ecmwf_ifs025", "icon_seamless", "gem_seamless")   # gfs_seamless dropped Dec 7: identical to best_match in the US
VARS = ("cloud_cover_low", "cloud_cover_mid", "cloud_cover_high", "precipitation_probability", "visibility")
FIELDS = ["date", "pt", "kind", "lat", "lon", "hour", "made", "lead", "model", "low", "mid", "high", "pop", "vis"]
MAX_AIR, MAX_CAM, DAYS_PTS = 600, 600, 14
MIN_PAIRS, MIN_GAIN = 200, 1.0
GATE, GATE_MIN, CAL_MIN = "mae", 1.0, 200


def _num(v):
    return archive.num(v)


def _ridge(r):
    try: return r.get("face") not in ("", None) and float(r["face"]) <= 50
    except ValueError: return False


def points():
    """Airports from the forecast check's pairs, webcams that showed sky (current colour measure), both last 14 days."""
    since = str(utcnow().date() - dt.timedelta(days=DAYS_PTS))
    air = {}
    for r in archive.read("skill", since, "date"):
        air[r["sid"]] = (_num(r["lat"]), _num(r["lon"]))
    cams = {}
    rows = archive.read("camtruth", since, "date")
    mv = max((r.get("mv") or "" for r in rows), default="")
    for r in rows:
        if (r.get("mv") or "") != mv or not _ridge(r): continue
        if (_num(r.get("sky_blue")) or 0) + (_num(r.get("sky_grey")) or 0) < 25: continue
        if _num(r.get("lat")) is None: continue
        cams[r["cam"]] = (_num(r["lat"]), _num(r["lon"]))
    pick = lambda d, n: {k: d[k] for k in sorted(d, key=lambda x: zlib.crc32(x.encode()))[:n]}   # stable sample
    out = {f"a:{k}": v for k, v in pick(air, MAX_AIR).items()}
    out.update({f"c:{k}": v for k, v in pick(cams, MAX_CAM).items()})
    return out


def _events(lat, lon, now):
    """(kind, event hour 'YYYY-MM-DDTHH', lead day) for each sunrise/sunset 0-72 h ahead."""
    out = []
    for i in range(4):
        st = sun_times(lat, lon, now.date() + dt.timedelta(days=i))
        for kind, ev in zip(("sunrise", "sunset"), st or []):
            if not ev: continue
            h = (ev - now).total_seconds() / 3600
            if 0 < h <= 72:
                hr = ev.replace(minute=0, second=0, microsecond=0) + (dt.timedelta(hours=1) if ev.minute >= 30 else dt.timedelta(0))
                out.append((kind, ev, hr.strftime("%Y-%m-%dT%H"), math.ceil(h / 24)))
    return out


def capture(pts=None, now=None):
    now = now or utcnow()
    pts = pts if pts is not None else points()
    want = {p: _events(lat, lon, now) for p, (lat, lon) in pts.items()}
    ids = [p for p in pts if want[p]]
    rows = []
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        q = {"latitude": ",".join(f"{pts[x][0]:.3f}" for x in chunk), "longitude": ",".join(f"{pts[x][1]:.3f}" for x in chunk),
             "hourly": ",".join(VARS), "models": ",".join(MODELS), "forecast_days": 4, "timezone": "UTC"}
        j = None
        for k in range(3):
            try:
                r = requests.get("https://api.open-meteo.com/v1/forecast", params=q, timeout=90)
                if r.ok: j = r.json(); break
                if r.status_code == 429: time.sleep(61)
                else: log.warning("leadgrade capture: HTTP %s", r.status_code); time.sleep(5)
            except Exception as e:
                soft_fail("leadgrade: forecast request", e); time.sleep(5)
        if not j: continue
        if isinstance(j, dict): j = [j]
        for p, loc in zip(chunk, j):
            h = loc.get("hourly") or {}
            idx = {t[:13]: n for n, t in enumerate(h.get("time", []))}
            for kind, ev, hr, lead in want[p]:
                n = idx.get(hr)
                if n is None: continue
                for m in MODELS:
                    g = lambda v: (h.get(f"{v}_{m}") or [None] * (n + 1))[n]
                    if g("cloud_cover_low") is None: continue   # model doesn't reach this far (HRRR ~48 h) or not here
                    rows.append({"date": ev.date().isoformat(), "pt": p, "kind": kind, "lat": pts[p][0], "lon": pts[p][1], "hour": hr,
                                 "made": now.strftime("%Y-%m-%dT%H:%M"), "lead": lead, "model": m, "low": g("cloud_cover_low"),
                                 "mid": g("cloud_cover_mid"), "high": g("cloud_cover_high"), "pop": g("precipitation_probability"), "vis": g("visibility")})
        time.sleep(2)
    archive.append("leadfc", FIELDS, rows, lambda r: r["date"], lambda r: (r["pt"], r["hour"], r["model"], str(r["lead"])))
    return len(ids), len(rows)


def _total(lo, mi, hi):
    """Total cloud as the app combines layers (app/nowcast.js)."""
    return min(100, max(lo, mi, hi * 0.8, lo + (100 - lo) * mi / 100 * 0.6))


def truth(since):
    """Airport truth by (sid, date, kind) from skill.py's archive; webcam frames by (cam, kind) with times."""
    air = {}
    for r in archive.read("skill", since, "date"):
        if r.get("model") != "best_match": continue   # the same report is stored once per model
        air[(r["sid"], r["date"], r["kind"])] = {"low": _num(r["o_low"]), "mid": _num(r["o_mid"]),
                                                 "vis": _num(r.get("o_vis")), "wet": _num(r.get("o_wet"))}
    cam = {}
    rows = archive.read("camtruth", since, "date")
    mv = max((r.get("mv") or "" for r in rows), default="")
    for r in rows:
        if (r.get("mv") or "") != mv or not r.get("t") or not _ridge(r): continue
        b, g, w = _num(r.get("sky_blue")) or 0, _num(r.get("sky_grey")) or 0, _num(r.get("sky_warm"))
        if b + g < 25 or w is None: continue
        t = dt.datetime.fromisoformat(r["t"][:19]).replace(tzinfo=dt.timezone.utc)
        cam.setdefault((r["cam"], r["event"]), []).append((t, g / (b + g) * 100, w))
    return air, cam


def spearman(a, b):
    if len(a) < 3: return None
    def rk(x):
        o = sorted(range(len(x)), key=lambda i: x[i]); r = [0.0] * len(x); i = 0
        while i < len(o):
            j = i
            while j + 1 < len(o) and x[o[j + 1]] == x[o[i]]: j += 1
            for k in range(i, j + 1): r[o[k]] = (i + j) / 2
            i = j + 1
        return r
    ra, rb = rk(a), rk(b); ma, mb = statistics.fmean(ra), statistics.fmean(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb)); va = sum((x - ma) ** 2 for x in ra); vb = sum((y - mb) ** 2 for y in rb)
    return round(cov / math.sqrt(va * vb), 3) if va and vb else None


def _pct(v, q):
    v = sorted(v); return v[min(len(v) - 1, int(len(v) * q / 100))]


def _region(lon):
    return "west" if lon < -100 else "east"


def grade(days=60, now=None):
    now = now or utcnow()
    since = str(now.date() - dt.timedelta(days=days))
    fc = [r for r in archive.read("leadfc", since, "date")
          if dt.datetime.strptime(r["hour"], "%Y-%m-%dT%H").replace(tzinfo=dt.timezone.utc) < now - dt.timedelta(hours=3)]
    air, cam = truth(since)
    stats, paired, calp, span, mosev = {}, {}, {}, {}, {}
    for r in fc:
        lo, mi, hi = _num(r["low"]), _num(r["mid"]), _num(r["high"])
        if lo is None: continue
        typ, pid = r["pt"].split(":", 1)
        reg = _region(_num(r["lon"])) if typ == "a" else "ridge"
        key = f"{r['model']}|{reg}|{r['lead']}"
        s = stats.setdefault(key, {"n": 0, "low": [], "mid": [], "brier": [], "fog": [0, 0, 0], "cam": []})
        if typ == "a":
            o = air.get((pid, r["date"], r["kind"]))
            if not o or o["low"] is None: continue
            s["n"] += 1; s["low"].append(abs(lo - o["low"]))
            calp.setdefault(f"{r['model']}|{reg}|{r['lead']}|low", []).append((lo, o["low"], r["date"]))
            if mi is not None and o["mid"] is not None:
                s["mid"].append(abs(mi - o["mid"])); calp.setdefault(f"{r['model']}|{reg}|{r['lead']}|mid", []).append((mi, o["mid"], r["date"]))
            pop = _num(r["pop"])
            if pop is not None and o["wet"] is not None: s["brier"].append((pop / 100 - o["wet"]) ** 2)
            v = _num(r["vis"])
            if v is not None and o["vis"] is not None:
                f, ob = v < 3000, o["vis"] < 1.86   # 3 km in statute miles
                s["fog"][0] += f and ob; s["fog"][1] += f and not ob; s["fog"][2] += ob
            paired.setdefault((reg, r["lead"]), {}).setdefault((pid, r["date"], r["kind"]), {})[r["model"]] = abs(lo - o["low"])
            hh = (dt.datetime.strptime(r["hour"], "%Y-%m-%dT%H") - dt.datetime.strptime(r["made"][:13], "%Y-%m-%dT%H")).total_seconds() / 3600
            span.setdefault((reg, r["lead"]), []).append(hh)
            e = mosev.setdefault((reg, r["lead"]), {}).setdefault((pid, r["date"], r["kind"]),
                                                                {"day": dt.date.fromisoformat(r["date"]).toordinal(), "obs": o["low"], "f": {}})
            e["f"][r["model"]] = (lo, mi if mi is not None else 0)
        else:
            ev = dt.datetime.strptime(r["hour"], "%Y-%m-%dT%H").replace(tzinfo=dt.timezone.utc)
            fr = [(g, w) for t, g, w in cam.get((pid, r["kind"]), []) if abs((t - ev).total_seconds()) <= 5400]
            if not fr: continue
            s["n"] += 1
            s["cam"].append((_total(lo, mi or 0, hi or 0), statistics.fmean(g for g, _ in fr), statistics.fmean(w for _, w in fr)))
    out = {"gen": iso(now), "days": days, "kind": "MEASURED truth vs MODELED forecasts",
           "note": "error of forecasts made 1, 2, 3 days ahead at airports (by region) and webcams (OR/CA road cameras)",
           "grades": {}, "pick": {}, "tests": {}, "cal": {k: calibrate(v, eligible=k.endswith("|low")) for k, v in sorted(calp.items())},
           "gate": {"metric": GATE, "min_gain": GATE_MIN, "min_test": CAL_MIN}}
    for key, s in sorted(stats.items()):
        if not s["n"]: continue
        g = {"n": s["n"]}
        if s["low"]: g["mae_low"] = round(statistics.fmean(s["low"]), 1)
        if s["mid"]: g["mae_mid"] = round(statistics.fmean(s["mid"]), 1)
        if s["brier"]: g["brier_rain"] = round(statistics.fmean(s["brier"]), 3)
        hit, fa, obs = s["fog"]
        if obs or fa: g["fog"] = {"observed": obs, "hits": hit, "false_alarms": fa}
        if s["cam"]:
            c = s["cam"]
            g["rho_grey"] = spearman([x[0] for x in c], [x[1] for x in c]); g["rho_warm"] = spearman([x[0] for x in c], [x[2] for x in c])
        out["grades"][key] = g
    span = {k: [round(float(x)) for x in (_pct(v, 5), _pct(v, 95))] for k, v in span.items()}   # most graded events: a few odd capture times don't widen it
    try:
        from . import mos
        out["mos"] = {f"{reg}|{lead}": mos.fit(list(ev.values()), span.get((reg, lead), [0, 0]))
                      for (reg, lead), ev in sorted(mosev.items())}
    except Exception as e:
        soft_fail("leadgrade: blend/calibration/deck fit", e)
    try:
        from . import ensemble
        out["ens"] = ensemble.grade(cam, since, now)
    except Exception as e:
        soft_fail("leadgrade: ensemble grading", e)
    for (reg, lead), ev in sorted(paired.items()):
        t = choose(ev)
        t["hours"] = span.get((reg, lead), [0, 0])   # hours ahead the graded events were; a pick applies only there
        out["tests"][f"{reg}|{lead}"] = t
        if t.get("pick"): out["pick"][f"{reg}|{lead}"] = t["pick"]
    write_json("leadgrade.json", out)
    return out


def _err(ps, g, metric):
    if metric == "rmse": return math.sqrt(sum((g(f) - o) ** 2 for f, o in ps) / len(ps))
    return sum(abs(g(f) - o) for f, o in ps) / len(ps)


MID_WHY = ("report only: airports see cloud up to 12,000 ft, about the lower half of the forecast's mid layer (to ~26,000 ft), "
           "so fitting mid to them erases real mid cloud (Dec 6: it switched on with 'error' 32.7 -> 8.9)")


def _bins(pairs):
    """Median-bin calibration, 10% bins: [[centre, median observed, n]] (skill.py's format; it used means, which minimise
    squared error, not the absolute error this is gated on: Dec 7, mean bins made MAE worse everywhere)."""
    b = [[] for _ in range(11)]
    for f, o in pairs: b[min(10, int(f // 10))].append(o)
    return [[k * 10 + (5 if k < 10 else 0), round(statistics.median(v), 1) if v else None, len(v)] for k, v in enumerate(b)]


def calibrate(pairs, metric=None, eligible=True):
    """pairs: [(forecast, observed, date)]. Bins from the larger half of the days (even/odd day of month), error tested on
    the other half; then refitted on all pairs for use. On only where it clearly lowers the held-out error."""
    from .skill import _apply
    metric = metric or GATE
    even = [(f, o) for f, o, d in pairs if int(d[-2:]) % 2 == 0]; odd = [(f, o) for f, o, d in pairs if int(d[-2:]) % 2 == 1]
    tr, te = (even, odd) if len(even) >= len(odd) else (odd, even)
    out = {"n": len(pairs), "n_test": len(te), "metric": metric, "on": False}
    if not te or not tr: return out
    cal = _bins(tr)
    raw, fit = _err(te, lambda f: f, metric), _err(te, lambda f: _apply(cal, f), metric)
    out.update({"err_raw": round(raw, 1), "err_cal": round(fit, 1), "bins": _bins([(f, o) for f, o, _ in pairs]),
                "on": eligible and len(te) >= CAL_MIN and fit <= raw - GATE_MIN})
    if not eligible: out["why"] = MID_WHY
    return out


def choose(ev, base="best_match", boots=1000, seed=1):
    """Paired test on the same airport events: which model has the lower low-cloud error than `base`, if any, clearly.
    ev: {(sid, date, kind): {model: abs error}}. Resamples whole days (errors on one day share the weather)."""
    best = None
    res = {}
    for m in MODELS:
        if m == base: continue
        d = [(k[1], e[base] - e[m]) for k, e in ev.items() if base in e and m in e]
        if not d: continue
        gain = statistics.fmean(x for _, x in d)
        byday = {}
        for day, x in d: byday.setdefault(day, []).append(x)
        days = list(byday); rnd = random.Random(seed); ok = 0
        for _ in range(boots):
            sm = n = 0
            for _ in days:
                xs = byday[rnd.choice(days)]; sm += sum(xs); n += len(xs)
            ok += sm / n > 0
        r = {"n": len(d), "days": len(days), "gain": round(gain, 2), "p_better": round(ok / boots, 3)}
        res[m] = r
        if len(d) >= MIN_PAIRS and len(days) >= 7 and gain >= MIN_GAIN and ok / boots >= 0.95 and (best is None or gain > res[best]["gain"]):
            best = m
    return {"vs_" + base: res, "pick": best}


def run():
    pts = points()
    n_pts, n_rows = capture(pts)
    ens = ""
    try:
        from . import ensemble
        nc, ne = ensemble.capture({k[2:]: v for k, v in pts.items() if k.startswith("c:")})
        ens = f"; ensemble: {ne} camera windows from {nc} cameras"
    except Exception as e:
        soft_fail("leadgrade: ensemble capture", e)
    out = grade()
    log.info("leadgrade: %d points, %d forecasts saved", n_pts, n_rows)
    g = out["grades"]
    def line(m, reg):
        xs = [f"{L}d {g[k]['mae_low']}" for L in (1, 2, 3) for k in [f"{m}|{reg}|{L}"] if k in g and "mae_low" in g[k]]
        return f"{m}/{reg} low-cloud MAE " + ", ".join(xs) if xs else ""
    parts = [x for x in (line("best_match", "west"), line("best_match", "east")) if x]
    pk = ", ".join(f"{k}: {v}" for k, v in out["pick"].items()) or "none (default model everywhere)"
    on = [k for k, c in out["cal"].items() if c.get("on")]
    return (f"{n_pts} points, {n_rows} forecasts saved; graded: {'; '.join(parts) or 'nothing over yet'}; picks: {pk}; "
            f"calibration on: {', '.join(on) if on else 'none'} of {len(out['cal'])}{ens}"
            + (f"; ensemble colour graded n={out['ens']['all']['n']}, use={out['ens']['use']}" if out.get("ens") else ""))
