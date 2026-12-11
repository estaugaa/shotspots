"""Dawn fog chance nationwide, one model per region (MODELED), shown only where it has measured skill.

Label (MEASURED): an airport reported fog (visibility <= 1 mile, or FG that isn't patches/shallow/partial) between 1 h before
and 2 h after sunrise. Features: the day-ahead forecast at the station (GFS via Open-Meteo: temperature, dewpoint and their
spread at sunrise, wind, overnight wind, rain in the previous 24 h), the evening's observed spread, wind and sky (02 UTC,
IEM ASOS), fog at the previous dawn, the station's measured share of fog/mist at sunrise for this week of year
(feed/climo, pipeline/climonat.py) and the season.

Phases (job=fognat; chains itself with .more while building; started daily by tools/scheduler.py):
  build    for ~20 stations per region: dawns since 2024-03 with labels, observed and day-ahead forecast features
           (data/fognat/rows/<id>.csv.gz). Open-Meteo's free limit is ~10,000 weighted calls a day and two years at
           one station weigh ~65, so a run stops at the daily budget and the next day's run carries on.
  fit      per region once its stations are built: train on dawns before HOLDOUT, test after. Brier score and AUC vs
           climatology (the better of the station's month fog rate in the training years, or the calibrated climo
           share). Then refit on everything for the live model. Threshold for a yes/no call = best equitable threat
           score (ETS) on the held-out dawns.
  predict  each evening (after 01 UTC): every station in every fitted region, next dawn: model probability, plus the
           app's current rule (forecast visibility under 3 km at sunrise) for comparison. Earlier dawns are scored
           against what each airport reported. data/fognat/log.csv.gz.
A region is LIVE (the app uses it) only when held-out Brier beats climatology AND the live shadow record (>= LIVE_N
station-dawns, >= LIVE_FOG fog dawns) beats climatology on Brier and the visibility rule on ETS. The day-ahead
visibility the rule needs isn't kept in any free archive, so that comparison can only be made live.
Output: feed/fognat.json {regions: per-region skill and status, stations: next-dawn p for LIVE regions only}.
"""
import datetime as dt, hashlib, io, json, math, pickle, time
import numpy as np
from .common import soft_fail, http, write_json, read_json, FEED, DATA, log, utcnow, iso
from .sunlite import sun_times

VERSION = 1
REGIONS = {
    "Northwest": ["WA", "OR", "ID"], "California-Nevada": ["CA", "NV"], "Southwest": ["AZ", "NM", "UT", "CO"],
    "Northern Plains-Rockies": ["MT", "WY", "ND", "SD", "NE"], "Upper Midwest": ["MN", "WI", "MI", "IA"],
    "Ohio Valley": ["IL", "IN", "OH", "KY", "TN", "WV", "MO"], "South": ["KS", "OK", "TX", "AR", "LA", "MS"],
    "Southeast": ["AL", "GA", "FL", "SC", "NC", "VA"], "Northeast": ["PA", "NY", "NJ", "CT", "RI", "MA", "VT", "NH", "ME", "MD", "DE"],
    "Alaska": ["AK"], "Hawaii": ["HI"],
}
PER_REGION = 20
START = dt.date(2024, 3, 1)
HOLDOUT = dt.date(2025, 9, 1)          # test = dawns from here on (a full fog season plus spring/summer 2026)
OM_DAILY = 6500                        # Open-Meteo weighted calls the build allows itself per UTC day (the nightly
                                       # predictions take ~2,500 more; the free limit is 10,000)
LIVE_N, LIVE_FOG = 300, 15
ETS_MARGIN, BRIER_MARGIN = 0.02, 0.98   # a live win must be clear: a tie with the rule (Southeast, Dec 7: 0.295 vs 0.294) isn't one
RULE_VIS_M = 3000
FEAT = ["f_t", "f_td", "f_spread", "f_wind", "f_rain24", "f_night_wind", "o_spread", "o_wind", "o_clear", "o_fog_prev", "climo", "month_sin", "month_cos"]
DIR = DATA / "fognat"
STATE = DIR / "state.json"
MODELS = DIR / "models.pkl"
LOG = DIR / "log.csv.gz"
IEM = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
PREV = "https://previous-runs-api.open-meteo.com/v1/forecast"
FC = "https://api.open-meteo.com/v1/forecast"


# ---------- pure helpers (unit-tested) ----------
def region_of(state):
    return next((r for r, sts in REGIONS.items() if state in sts), None)


def pick(stations, n=PER_REGION):
    """A fixed spread of training stations per region: those with a climo record, ordered by a hash of the id."""
    out = {}
    for r in REGIONS:
        c = [s for s in stations if s["region"] == r and s.get("climo_r")]
        out[r] = sorted(c, key=lambda s: hashlib.sha1(s["id"].encode()).hexdigest())[:n]
    return out


def fog_report(vsby, wx):
    wx = wx if isinstance(wx, str) else ""
    words = [w for w in wx.replace("+", " ").replace("-", " ").split() if w not in ("M", "")]
    fgw = any("FG" in w and not w.startswith(("BC", "MI", "PR")) for w in words)
    try:
        v = float(vsby)
        if math.isnan(v):
            v = None
    except (TypeError, ValueError):
        v = None
    return (v is not None and v <= 1.0) or fgw


def climo_share(st, day):
    """Measured share of fog/mist near sunrise for this week of year (+-1 week) at the station (feed/climo counts)."""
    r = st.get("climo_r")
    if not r:
        return None
    w0 = min(51, (day.timetuple().tm_yday - 1) // 7)
    n = f = 0
    for w in (w0 - 1, w0, w0 + 1):
        i = (w % 52) * 5
        n += r[i]
        f += r[i + 4]
    return f / n if n >= 20 else None


def ets(p, y, thr):
    """Equitable threat score of yes/no calls p >= thr against outcomes y (1 = fog)."""
    p, y = np.asarray(p) >= thr, np.asarray(y).astype(bool)
    h, fa, mi = int((p & y).sum()), int((p & ~y).sum()), int((~p & y).sum())
    n = len(y)
    if n == 0 or h + fa + mi == 0:
        return 0.0
    hr = (h + fa) * (h + mi) / n
    d = h + fa + mi - hr
    return float((h - hr) / d) if d else 0.0


def best_threshold(p, y):
    grid = np.round(np.arange(0.05, 0.81, 0.025), 3)
    s = [ets(p, y, t) for t in grid]
    i = int(np.argmax(s))
    return float(grid[i]), float(s[i])


def brier(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(((p - y) ** 2).mean()) if len(y) else None


def auc(p, y):
    y = np.asarray(y).astype(int)
    if y.min() == y.max():
        return None
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(y, p))


def region_live(reg):
    """The gate: held-out Brier beats climatology and the live record beats climatology (Brier) and the rule (ETS)."""
    h, lv = reg.get("heldout") or {}, reg.get("live") or {}
    if not h or h.get("brier_model") is None or h["brier_model"] >= h["brier_clim"]:
        return False, "held-out: no better than climatology" if h else "not fitted yet"
    if lv.get("n", 0) < LIVE_N or lv.get("fog", 0) < LIVE_FOG:
        return False, f"shadow: {lv.get('n', 0)}/{LIVE_N} dawns, {lv.get('fog', 0)}/{LIVE_FOG} with fog"
    if lv["brier_model"] > lv["brier_clim"] * BRIER_MARGIN:
        return False, "live: no better than climatology"
    if lv["ets_model"] < lv["ets_rule"] + ETS_MARGIN:
        return False, "live: no better than the visibility rule"
    return True, "beats climatology and the visibility rule"


# ---------- data ----------
def _read(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default
    except Exception as e:
        soft_fail(f"fognat: {path.name} unreadable", e)
        return default


def _write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, separators=(",", ":")))
    tmp.replace(path)


def read_rows(p):
    """A cached CSV, or None if it is missing, empty or unreadable (an empty file once failed the whole run, Dec 3)."""
    import pandas as pd
    if not p.exists():
        return None
    try:
        d = pd.read_csv(p)
        return d if len(d.columns) else None
    except pd.errors.EmptyDataError:
        return None
    except Exception as e:
        soft_fail(f"fognat: {p.name} unreadable", e)
        return None


def station_list(state):
    """Every station with a climo record (feed/climo tiles), with its state from the IEM network lists. Refreshed weekly."""
    cache = _read(DIR / "stations.json", {})
    if cache.get("at", "") > (utcnow() - dt.timedelta(days=7)).isoformat() and cache.get("stations"):
        return cache["stations"]
    from . import climonat
    tiles = {}
    for p in (FEED / "climo").glob("*_*.json"):
        tiles.update(_read(p, {}).get("stations", {}))
    out = []
    for stt in climonat.STATES:
        reg = region_of(stt)
        if not reg:
            continue
        try:
            for s in climonat.stations(stt):
                t = tiles.get(s["id"])
                if t:
                    out.append({"id": s["id"], "lat": s["lat"], "lon": s["lon"], "state": stt, "region": reg, "climo_r": t["r"]})
        except Exception as e:
            soft_fail(f"fognat: {stt} station list", e)
    if out:
        _write(DIR / "stations.json", {"at": iso(utcnow()), "stations": out})
    return out or cache.get("stations", [])


def asos(ids, d0, d1):
    """Reports (routine + specials) for several stations: t (UTC), station, tmpf, dwpf, sknt, vsby, wxcodes, skyc1."""
    import pandas as pd
    params = [("station", i) for i in ids] + [("data", x) for x in ("tmpf", "dwpf", "sknt", "vsby", "wxcodes", "skyc1")] + [
        ("year1", d0.year), ("month1", d0.month), ("day1", d0.day), ("year2", d1.year), ("month2", d1.month), ("day2", d1.day),
        ("tz", "Etc/UTC"), ("format", "onlycomma"), ("latlon", "no"), ("missing", "empty"), ("trace", "empty"), ("direct", "no"),
        ("report_type", 3), ("report_type", 4)]
    txt = http(IEM, params=params, timeout=600).text
    a = pd.read_csv(io.StringIO(txt), na_values=["", "M"], low_memory=False)
    if not len(a):
        return a
    a["t"] = pd.to_datetime(a["valid"], utc=True)
    a["fog"] = [fog_report(v, w) for v, w in zip(a["vsby"], a["wxcodes"])]
    return a


def sunrise(lat, lon, d):
    """UTC sunrise on the local solar date d (pandas Timestamp), or None (polar day/night)."""
    import pandas as pd
    s, _ = sun_times(lat, lon, d)
    return pd.Timestamp(s) if s is not None else None


def dawn_rows(st, a, f, days):
    """One row per dawn: label + features. a = this station's reports; f = hourly forecast frame indexed by UTC time
    with columns temperature_2m, dew_point_2m, wind_speed_10m, precipitation (and optionally visibility)."""
    import pandas as pd
    rows = []
    for d in days:
        sr = sunrise(st["lat"], st["lon"], d)
        if sr is None:
            continue
        w = a[(a.t >= sr - pd.Timedelta(hours=1)) & (a.t <= sr + pd.Timedelta(hours=2))]
        eve = pd.Timestamp(dt.datetime.combine(sr.date(), dt.time(2, 0)), tz="UTC")
        if eve > sr - pd.Timedelta(hours=3):   # (far-west dawns before 05 UTC: use the previous evening)
            eve -= pd.Timedelta(days=1)
        ev = a[(a.t >= eve - pd.Timedelta(hours=1.5)) & (a.t <= eve)]
        prv = sunrise(st["lat"], st["lon"], d - dt.timedelta(days=1))
        pw = a[(a.t >= prv - pd.Timedelta(hours=1)) & (a.t <= prv + pd.Timedelta(hours=2))] if prv is not None else a.iloc[:0]
        x = row_features(st, d, sr, eve, ev, pw, f)
        if x is None:
            continue
        x["y"] = int(w.fog.any()) if len(w) >= 2 else None
        x["st"], x["dawn"] = st["id"], d.isoformat()
        rows.append(x)
    return rows


def row_features(st, d, sr, eve, ev, pw, f):
    import pandas as pd
    if not len(ev) or f is None or not len(f):
        return None
    m = f[(f.index >= sr.floor("h") - pd.Timedelta(hours=1)) & (f.index <= sr.ceil("h"))].mean(numeric_only=True)
    f24 = f[(f.index > eve - pd.Timedelta(hours=24)) & (f.index <= eve)]
    fn = f[(f.index > eve) & (f.index <= sr)]
    if m.isna().all():
        return None
    cs = climo_share(st, d)
    vis = None
    if "visibility" in f:
        v = f[(f.index >= sr.floor("h")) & (f.index <= sr.ceil("h"))]["visibility"].dropna()
        vis = float(v.min()) if len(v) else None
    return {"f_t": m.get("temperature_2m"), "f_td": m.get("dew_point_2m"), "f_spread": m.get("temperature_2m") - m.get("dew_point_2m"),
            "f_wind": m.get("wind_speed_10m"), "f_rain24": float(f24.precipitation.sum()) if "precipitation" in f24 else np.nan,
            "f_night_wind": float(fn.wind_speed_10m.mean()) if len(fn) else np.nan,
            "o_spread": float(((ev.tmpf - ev.dwpf) * 5 / 9).mean()), "o_wind": float(ev.sknt.mean()),
            "o_clear": float(ev.skyc1.fillna("").isin(["CLR", "SKC", "FEW"]).mean()),
            "o_fog_prev": float(pw.fog.any()) if len(pw) else np.nan, "climo": cs if cs is not None else np.nan,
            "month_sin": math.sin(2 * math.pi * d.month / 12), "month_cos": math.cos(2 * math.pi * d.month / 12), "vis_fc": vis}


def _frame(h, suffix=""):
    import pandas as pd
    if not h or "time" not in h:
        return None
    f = pd.DataFrame(h)
    f["t"] = pd.to_datetime(f.time, utc=True)
    f = f.set_index("t").drop(columns=["time"])
    f.columns = [c.replace(suffix, "") for c in f.columns]
    return f


def om_weight(days, nvars, nloc=1):
    return nloc * max(1.0, nvars / 10) * max(1.0, days / 14)


# ---------- phases ----------
def build(state, stations, t_end):
    """Training rows for the picked stations, within the time and Open-Meteo budgets. Returns "time" (out of run time:
    chain another run now), "budget" (today's Open-Meteo allowance used: tomorrow's scheduled run carries on) or None (done)."""
    import pandas as pd
    today = utcnow().date()
    d1 = today - dt.timedelta(days=2)
    if state.get("om_day") != today.isoformat():
        state["om_day"], state["om_used"] = today.isoformat(), 0.0
    for reg, sts in pick(stations).items():
        for st in sts:
            p = DIR / "rows" / f"{st['id']}.csv.gz"
            if st["id"] in state.get("failed", {}):
                continue
            if p.exists():
                if read_rows(p) is not None:
                    continue
                p.unlink()                                   # an empty file from before Dec 3: no usable dawns
                state.setdefault("failed", {})[st["id"]] = "no dawns with a label"
                continue
            w = om_weight((d1 - START).days, 4)
            if time.time() > t_end:
                return "time"
            if state["om_used"] + w > OM_DAILY:
                return "budget"
            try:
                a = asos([st["id"]], START, d1 + dt.timedelta(days=1))
                parts, y0 = [], START
                while y0 <= d1:
                    y1 = min(d1, dt.date(y0.year, 12, 31))
                    h = http(PREV, params={"latitude": st["lat"], "longitude": st["lon"], "start_date": y0.isoformat(), "end_date": y1.isoformat(),
                                           "hourly": "temperature_2m_previous_day1,dew_point_2m_previous_day1,wind_speed_10m_previous_day1,precipitation_previous_day1",
                                           "models": "gfs_seamless", "timezone": "UTC", "wind_speed_unit": "kmh"}, timeout=300).json().get("hourly")
                    fr = _frame(h, "_previous_day1")
                    if fr is not None:
                        parts.append(fr)
                    y0 = y1 + dt.timedelta(days=1)
                    time.sleep(2)
                state["om_used"] += w
                if not parts or not len(a):
                    state.setdefault("failed", {})[st["id"]] = "no data"
                    continue
                f = pd.concat(parts)
                days = [START + dt.timedelta(days=i) for i in range(1, (d1 - START).days)]
                rows = [r for r in dawn_rows(st, a[a.station == st["id"]] if "station" in a else a, f, days) if r["y"] is not None]
                if not rows:
                    state.setdefault("failed", {})[st["id"]] = "no dawns with a label"
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                pd.DataFrame(rows).to_csv(p, index=False, compression="gzip")
                log.info("fognat: %s %s: %d dawns, fog %.3f", reg, st["id"], len(rows), np.mean([r["y"] for r in rows]) if rows else 0)
            except Exception as e:
                msg = str(e)
                if "429" in msg or "limit" in msg.lower():
                    state["om_used"] = OM_DAILY   # rate-limited: stop for today
                    return "budget"
                soft_fail(f"fognat: build {st['id']}", e)
                tries = state.setdefault("tries", {})
                tries[st["id"]] = tries.get(st["id"], 0) + 1
                if tries[st["id"]] >= 3:                     # network trouble is retried on later runs; give up after 3
                    state.setdefault("failed", {})[st["id"]] = msg[:120]
            _write(STATE, state)
    return None


def fit(state, stations, models):
    """Fit each region whose picked stations are all built (or failed). Returns the names fitted this run."""
    import pandas as pd
    from sklearn.ensemble import HistGradientBoostingClassifier
    done = []
    for reg, sts in pick(stations).items():
        try:
            files = [DIR / "rows" / f"{s['id']}.csv.gz" for s in sts]
            if not sts or any(not p.exists() and s["id"] not in state.get("failed", {}) for p, s in zip(files, sts)):
                continue
            if reg in models and models[reg].get("v") == VERSION:
                continue
            parts = [d for d in (read_rows(p) for p in files) if d is not None]
            D = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
            res = {"v": VERSION, "stations": int(D.st.nunique()) if len(D) else 0, "at": iso(utcnow())}
            if len(D) < 500 or D.y.sum() < 30:
                res["note"] = f"too little data ({len(D)} dawns, {int(D.y.sum()) if len(D) else 0} with fog)"
                models[reg] = res
                done.append(reg)
                continue
            D["dawn_d"] = pd.to_datetime(D.dawn).dt.date
            D["month"] = pd.to_datetime(D.dawn).dt.month
            tr, te = D[D.dawn_d < HOLDOUT], D[D.dawn_d >= HOLDOUT]
            if len(te) < 200 or te.y.sum() < 10 or len(tr) < 300:
                res["note"] = f"too little data to hold out ({len(tr)} train, {len(te)} test dawns, {int(te.y.sum())} with fog)"
                models[reg] = res
                done.append(reg)
                continue
            gb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=31, l2_regularization=1.0, random_state=0)
            gb.fit(tr[FEAT], tr.y)
            pm = gb.predict_proba(te[FEAT])[:, 1]
            # climatology: station-month rate from the training years, or the climo share scaled to this label on the training years
            sm = tr.groupby(["st", "month"]).y.mean().to_dict()
            c1 = np.array([sm.get((s, m), tr.y.mean()) for s, m in zip(te.st, te.month)])
            k = tr.y.mean() / max(1e-6, tr.climo.mean())
            c2 = np.clip(te.climo.fillna(tr.climo.mean()).to_numpy() * k, 0, 1)
            b1, b2 = brier(c1, te.y), brier(c2, te.y)
            pc = c1 if b1 <= b2 else c2
            thr, e = best_threshold(pm, te.y)
            res["heldout"] = {"n": int(len(te)), "fog": int(te.y.sum()), "rate": round(float(te.y.mean()), 4), "train_n": int(len(tr)),
                              "brier_model": round(brier(pm, te.y), 4), "brier_clim": round(min(b1, b2), 4),
                              "auc_model": round(auc(pm, te.y) or 0, 3), "auc_clim": round(auc(pc, te.y) or 0, 3),
                              "thr": thr, "ets_model": round(e, 3), "clim_kind": "station-month rate" if b1 <= b2 else "climo share"}
            res["model"] = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=31, l2_regularization=1.0, random_state=0).fit(D[FEAT], D.y)
            res["clim_k"] = float(D.y.mean() / max(1e-6, D.climo.mean()))
            res["thr"] = thr
            models[reg] = res
            done.append(reg)
            log.info("fognat fit %s: %s", reg, res["heldout"])
        except Exception as e:   # one region's failure must not stop the others or the nightly file
            soft_fail(f"fognat: fit {reg}", e)
    return done


def predict(stations, models):
    """Tonight's predictions for the next dawn at every station of every fitted region; score earlier dawns."""
    import pandas as pd
    now = utcnow()
    today = now.date()
    fitted = {r: m for r, m in models.items() if m.get("model") is not None}
    sts = [s for s in stations if s["region"] in fitted]
    if not sts:
        return None
    L = read_rows(LOG)
    if L is None:
        L = pd.DataFrame(columns=["st", "region", "dawn", "p", "clim", "rule", "y"])
    new = []
    for i in range(0, len(sts), 100):
        ch = sts[i:i + 100]
        try:
            a = asos([s["id"] for s in ch], today - dt.timedelta(days=3), today + dt.timedelta(days=1))
            h = http(FC, params={"latitude": ",".join(str(s["lat"]) for s in ch), "longitude": ",".join(str(s["lon"]) for s in ch),
                                 "hourly": "temperature_2m,dew_point_2m,wind_speed_10m,precipitation,visibility", "models": "gfs_seamless",
                                 "past_days": 2, "forecast_days": 2, "timezone": "UTC", "wind_speed_unit": "kmh"}, timeout=120).json()
            hs = h if isinstance(h, list) else [h]
        except Exception as e:
            soft_fail("fognat: predict batch", e)
            continue
        for st, hh in zip(ch, hs):
            try:
                aa = a[a.station == st["id"]] if len(a) else a
                if not len(aa):
                    continue
                # score the dawns already logged for this station
                for j in L.index[(L.st == st["id"]) & L.y.isna()]:
                    d = dt.date.fromisoformat(str(L.at[j, "dawn"]))
                    sr = sunrise(st["lat"], st["lon"], d)
                    if sr is None or sr + pd.Timedelta(hours=2) > pd.Timestamp(now):
                        continue
                    w = aa[(aa.t >= sr - pd.Timedelta(hours=1)) & (aa.t <= sr + pd.Timedelta(hours=2))]
                    if len(w) >= 2:
                        L.at[j, "y"] = int(w.fog.any())
                # next dawn more than 1 h away
                f = _frame(hh.get("hourly"))
                for d in (today, today + dt.timedelta(days=1)):
                    sr = sunrise(st["lat"], st["lon"], d)
                    if sr is None or sr < pd.Timestamp(now) + pd.Timedelta(hours=1):
                        continue
                    if ((L.st == st["id"]) & (L.dawn == d.isoformat())).any():
                        break
                    eve = pd.Timestamp(dt.datetime.combine(sr.date(), dt.time(2, 0)), tz="UTC")
                    if eve > sr - pd.Timedelta(hours=3):
                        eve -= pd.Timedelta(days=1)
                    ev = aa[(aa.t >= eve - pd.Timedelta(hours=1.5)) & (aa.t <= eve)]
                    prv = sunrise(st["lat"], st["lon"], d - dt.timedelta(days=1))
                    pw = aa[(aa.t >= prv - pd.Timedelta(hours=1)) & (aa.t <= prv + pd.Timedelta(hours=2))] if prv is not None else aa.iloc[:0]
                    x = row_features(st, d, sr, eve, ev, pw, f)
                    if x is None:
                        break
                    m = fitted[st["region"]]
                    p = float(m["model"].predict_proba(pd.DataFrame([x])[FEAT])[0, 1])
                    c = x["climo"] * m.get("clim_k", 1) if x["climo"] == x["climo"] else None
                    new.append({"st": st["id"], "region": st["region"], "dawn": d.isoformat(), "p": round(p, 4), "clim": round(min(1, c), 4) if c is not None else None,
                                "rule": int(x["vis_fc"] is not None and x["vis_fc"] < RULE_VIS_M) if x["vis_fc"] is not None else None, "y": None,
                                "lat": st["lat"], "lon": st["lon"], "sr": iso(sr.to_pydatetime())})
                    break
            except Exception as e:
                soft_fail(f"fognat: predict {st['id']}", e)
        time.sleep(2)
    if new:
        L = pd.concat([L, pd.DataFrame(new)], ignore_index=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    L.to_csv(LOG, index=False, compression="gzip")
    return L, new


def live_stats(L, reg, thr):
    d = L[(L.region == reg) & L.y.notna() & L.clim.notna() & L.rule.notna()]
    if not len(d):
        return {"n": 0, "fog": 0}
    y = d.y.astype(int)
    return {"n": int(len(d)), "fog": int(y.sum()), "brier_model": round(brier(d.p, y), 4), "brier_clim": round(brier(d.clim, y), 4),
            "ets_model": round(ets(d.p, y, thr), 3), "ets_rule": round(ets(d.rule, y, 0.5), 3)}


def run(budget_min=300):
    import pandas as pd
    t_end = time.time() + budget_min * 60
    DIR.mkdir(parents=True, exist_ok=True)
    state = _read(STATE, {})
    if state.get("v") != VERSION:
        state = {"v": VERSION}
    if not state.get("fix1"):   # Dec 3: network errors used to mark a station failed for good; let them retry
        state["failed"] = {k: v for k, v in state.get("failed", {}).items() if v in ("no data", "no dawns with a label")}
        state["fix1"] = True
    stations = station_list(state)
    if not stations:
        return "no stations (feed/climo missing?)"
    models = pickle.loads(MODELS.read_bytes()) if MODELS.exists() else {}
    L, new = None, []
    # tonight's predictions first (eastern dawns are ~9 h after the 03 UTC start), then training data and fits
    if 1 <= utcnow().hour <= 9 and state.get("predicted") != utcnow().date().isoformat():
        try:
            res = predict(stations, models)
        except Exception as e:
            soft_fail("fognat: predict", e)
            res = None
        if res:
            L, new = res
            state["predicted"] = utcnow().date().isoformat()
            _write(STATE, state)
    more = build(state, stations, t_end)
    _write(STATE, state)
    if fit(state, stations, models):
        MODELS.write_bytes(pickle.dumps(models))
    out = {"gen": iso(utcnow()), "v": VERSION, "regions": {}, "stations": {}}
    if L is None and LOG.exists():
        L = read_rows(LOG)
    picked = pick(stations)
    for reg in REGIONS:
        m = models.get(reg, {})
        r = {"stations_all": sum(1 for s in stations if s["region"] == reg), "stations_trained": m.get("stations", 0),
             "built": sum(1 for s in picked[reg] if (DIR / "rows" / f"{s['id']}.csv.gz").exists())}
        if m.get("note"):
            r["note"] = m["note"]
        if m.get("heldout"):
            r["heldout"], r["thr"] = m["heldout"], m["thr"]
            if L is not None:
                r["live"] = live_stats(L, reg, m["thr"])
        ok, why = region_live(r)
        r["status"], r["why"] = ("live" if ok else "shadow"), why
        out["regions"][reg] = r
    if L is not None and len(L):   # upcoming dawns (any run of the day republishes them), LIVE regions only
        up = L[L.y.isna() & (L.sr > iso(utcnow()))]
        for x in up.itertuples():
            if out["regions"].get(x.region, {}).get("status") == "live":
                out["stations"][x.st] = [x.lat, x.lon, x.p, x.sr, x.region]
    _write(STATE, state)
    write_json("fognat.json", out)
    fogm = ""
    if out["stations"]:   # above-the-fog moments for the dawns just predicted (pipeline/winter.py)
        try:
            from . import winter
            fogm = "; moments: " + winter.fog_publish()
        except Exception as e:
            soft_fail("fognat: above-the-fog moments", e)
    if more == "time":
        open(".more", "w").write("1")
    live = [r for r, v in out["regions"].items() if v["status"] == "live"]
    fit_n = sum(1 for v in out["regions"].values() if v.get("heldout"))
    beats = [r for r, v in out["regions"].items() if v.get("heldout") and v["heldout"]["brier_model"] < v["heldout"]["brier_clim"]]
    return (f"{fit_n}/{len(REGIONS)} regions fitted ({len(beats)} beat climatology held-out), live: {', '.join(live) or 'none yet'}; "
            f"{len(new)} predictions tonight; Open-Meteo {int(state.get('om_used', 0))}/{OM_DAILY} today{'; building (' + more + ')' if more else ''}{fogm}")
