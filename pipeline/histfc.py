"""Historical training set #1 (MEASURED truth x MODELED forecasts): real day-ahead forecasts paired with what airports
reported at every sunrise and sunset since March 2024, so the blend / calibration / deck-probability work (leadgrade.py)
can be fitted on years instead of the days the nightly capture has saved.

Forecasts: Open-Meteo's archive of earlier runs (previous-runs API): total cloud 1 and 2 days ahead from ECMWF IFS,
GFS, ICON and GEM (the archive starts about 2024-03; it keeps total cloud and humidity but no cloud layers, checked
Dec 7). Truth: the same airports' routine reports from the Iowa Mesonet ASOS archive, the report nearest each sunrise
and sunset within 45 min: low (< 6,500 ft) and mid (6,500-12,000 ft) cover as skill.py reads them, the most cover below
12,000 ft, and visibility. Airports see nothing above 12,000 ft: high cloud is in goeshist.py (GOES truth).
Airports: the forecast check's stations (data/archive/skill, last 14 days), up to MAX_ST in a stable order.
Output: data/hist/fc/<station>.csv.gz, one row per sunrise/sunset. Open-Meteo's free limit (~10,000 units a day) allows
~110 airports a day; the job records what it used and stops for the day; the scheduler starts it daily until all are in.

    python -m pipeline histfc
"""
import csv, gzip, io, json, time, zlib, datetime as dt
from .common import http, soft_fail, log, utcnow, iso, DATA
from .sunlite import sun_times
from . import archive
from .climonat import fetch as iem_fetch
from .skill import _layers

OUT = DATA / "hist" / "fc"
STATE = DATA / "hist" / "histfc_state.json"
API = "https://previous-runs-api.open-meteo.com/v1/forecast"
MODELS = ("ecmwf_ifs025", "gfs_seamless", "icon_seamless", "gem_seamless")
START = dt.date(2024, 3, 1)
MAX_ST, DAY_UNITS, BUDGET_MIN = 600, 8500, 300
COLS = ["date", "kind", "hour"] + [f"f{d}_{m.split('_')[0]}" for d in (1, 2) for m in MODELS] + ["o_low", "o_mid", "o_max", "o_vis"]


def _units(days):   # Open-Meteo counts 14 days and 10 variables as one unit; 4 models x 2 leads = 8 variables
    return -(-days // 14) * -(-len(MODELS) * 2 // 10)


def _read_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {}


def stations():
    since = str(utcnow().date() - dt.timedelta(days=14)); st = {}
    for r in archive.read("skill", since, "date"):
        try:
            st[r["sid"]] = (float(r["lat"]), float(r["lon"]))
        except (TypeError, ValueError):
            pass
    return dict(sorted(st.items(), key=lambda kv: zlib.crc32(kv[0].encode()))[:MAX_ST])


def forecasts(lat, lon, end):
    """{unix hour: {col: value}} for 1- and 2-day-ahead total cloud from each model."""
    j = http(API, params={"latitude": lat, "longitude": lon, "start_date": str(START), "end_date": str(end), "timezone": "GMT",
                          "timeformat": "unixtime", "models": ",".join(MODELS),
                          "hourly": "cloud_cover_previous_day1,cloud_cover_previous_day2"}, timeout=180, tries=3).json()
    h = j["hourly"]; out = {}
    for i, t in enumerate(h["time"]):
        row = {}
        for d in (1, 2):
            for m in MODELS:
                v = h.get(f"cloud_cover_previous_day{d}_{m}")
                row[f"f{d}_{m.split('_')[0]}"] = v[i] if v else None
        out[t] = row
    return out


def truth(sid, end):
    """Routine reports: list of (utc datetime, low, mid, visibility)."""
    out = []
    for r in iem_fetch(sid, START, end):
        try:
            t = dt.datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc)
        except (KeyError, ValueError):
            continue
        lm = _layers(r)
        if lm is None:
            continue
        try:
            vis = float(r.get("vsby"))
        except (TypeError, ValueError):
            vis = None
        out.append((t, lm[0], lm[1], vis))
    return out


def pair(sid, lat, lon, fc, obs):
    rows, i = [], 0
    obs.sort(key=lambda x: x[0])
    day = START
    while day <= max((o[0].date() for o in obs), default=START):
        for kind, t in zip(("sunrise", "sunset"), sun_times(lat, lon, day) or (None, None)):
            if not t:
                continue
            while i < len(obs) and obs[i][0] < t - dt.timedelta(minutes=45):
                i += 1
            near = [o for o in obs[i:i + 4] if abs((o[0] - t).total_seconds()) <= 2700]
            hour = int(round(t.timestamp() / 3600) * 3600)
            f = fc.get(hour)
            if not near or not f or all(v is None for v in f.values()):
                continue
            o = min(near, key=lambda x: abs((x[0] - t).total_seconds()))
            rows.append({"date": str(day), "kind": kind, "hour": dt.datetime.fromtimestamp(hour, dt.timezone.utc).strftime("%Y-%m-%dT%H"),
                         **f, "o_low": o[1], "o_mid": o[2], "o_max": max(o[1], o[2]), "o_vis": o[3]})
        day += dt.timedelta(days=1)
    return rows


def run():
    t0 = time.time(); left = lambda: BUDGET_MIN - (time.time() - t0) / 60
    st = stations(); state = _read_state(); today = utcnow().date().isoformat()
    used = state.get("units", 0) if state.get("day") == today else 0
    end = utcnow().date() - dt.timedelta(days=3)
    done = set(state.get("done", [])); todo = [s for s in st if s not in done]
    OUT.mkdir(parents=True, exist_ok=True); got = rows_n = 0
    cost = _units((end - START).days + 1)
    for sid in todo:
        if used + cost > DAY_UNITS or left() < 10:
            break
        lat, lon = st[sid]
        try:
            fc = forecasts(lat, lon, end); used += cost
            obs = truth(sid, end)
            rows = pair(sid, lat, lon, fc, obs)
        except Exception as e:
            soft_fail("histfc: station", e)
            if "429" in str(e):
                break
            continue
        with gzip.open(OUT / f"{sid}.csv.gz", "wt", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
        done.add(sid); got += 1; rows_n += len(rows)
        time.sleep(1)   # be gentle with the Iowa Mesonet
    STATE.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"day": today, "units": used, "done": sorted(done), "stations": len(st), "start": str(START), "end": str(end)}, open(STATE, "w"))
    left_n = len([s for s in st if s not in done])
    return f"{got} airports added this run ({rows_n:,} sunrise/sunset pairs), {len(done)} of {len(st)} done, {left_n} left; {used} Open-Meteo units today"
