"""Historical training set #4 (MEASURED photos x MODELED day-ahead forecasts): how colourful real golden-hour skies looked,
next to what the forecasts said the day before, in the same setting the app forecasts in.

Photos: Wikimedia Commons golden-hour photos rated by imagerate.py (CLIP 'vivid colourful sky' share of the sky answers,
LAION aesthetic), taken since 2024-03 (when the previous-runs archive starts) within 50 km of an airport in the forecast
set. imagerate.py puts these first in its usual 3,000-photo, 150-minute run; nothing extra is fetched here.
Joined on the airport's sunrise/sunset (local date + event, the key all three sets use):
  data/hist/fc/<sid>.csv.gz      1- and 2-day-ahead total cloud from ECMWF, GFS, ICON, GEM + what the airport reported
  data/hist/hrrr/<YYYY-MM>.csv.gz HRRR low / mid / high / total cloud from the 12 UTC run of the day before
  data/hist/goes/<YYYY-MM>.csv.gz GOES cloud share, low / mid / high tops, median top height at the event
Columns stay blank where a set hasn't reached that airport or month yet; the file is rebuilt after every rating run.
Caveat (as imagerate.py): people post their best skies, so 'vivid' reads high; use it to rank and compare, not as odds.

Output: data/hist/colour/colour.csv.gz (one row per rated sky photo) and data/hist/colour/summary.json.

    python -m pipeline colourhist
"""
import csv, gzip, json, math, datetime as dt
from .common import soft_fail, log, utcnow, iso, DATA
from . import imagerate, histfc, hrrrhist, goeshist, commonsphotos, photoweather

OUT = DATA / "hist" / "colour"
START = histfc.START
MAX_KM = 50
FC_COLS = [c for c in histfc.COLS if c not in ("date", "kind", "hour")]
H_COLS = ["lead", "low", "mid", "high", "tcc"]
G_COLS = ["sat", "cloud", "low", "mid", "high", "top"]
COLS = (["pid", "date", "event", "lat", "lon", "sid", "km", "vivid_sky", "vivid", "aes", "plain", "dull", "fog", "words"]
        + FC_COLS + [f"h_{c}" for c in H_COLS] + [f"g_{c}" for c in G_COLS])
EV = {"r": "sunrise", "s": "sunset"}


def _km(a, b, c, d):
    return 6371 * math.hypot(math.radians(c - a), math.radians(d - b) * math.cos(math.radians(a)))


def _csv(path):
    try:
        return list(csv.DictReader(gzip.open(path, "rt")))
    except FileNotFoundError:
        return []
    except Exception as e:
        soft_fail(f"colourhist: read {path.name}", e); return []


def _positions(pids):
    """pid -> (lat, lon) from the Commons photo file, for ratings saved before imagerate kept positions."""
    if not pids:
        return {}
    idx = photoweather._read(commonsphotos.OUT / "index.json", {})
    out = {}
    try:
        for r in csv.DictReader(gzip.open(commonsphotos.OUT / idx.get("file", ""), "rt")):
            if r["pid"] in pids:
                out[r["pid"]] = (float(r["lat"]), float(r["lon"]))
    except Exception as e:
        soft_fail("colourhist: photo positions", e)
    return out


def nearest_station(st, lat, lon):
    best = None
    for sid, (a, b) in st.items():
        if abs(a - lat) > 0.6:
            continue
        k = _km(lat, lon, a, b)
        if k <= MAX_KM and (best is None or k < best[1]):
            best = (sid, k)
    return best


def build(st=None):
    st = st if st is not None else histfc.stations()
    rated = [r for r in imagerate._rated().values() if r.get("date", "") >= str(START) and r.get("event") in EV and r.get("plain") not in (None, "")]
    need = {r["pid"] for r in rated if not r.get("lat")}
    pos = _positions(need)
    fc, hr, gs = {}, {}, {}
    def fc_row(sid, d, k):
        if sid not in fc:
            fc[sid] = {(r["date"], r["kind"]): r for r in _csv(histfc.OUT / f"{sid}.csv.gz")}
        return fc[sid].get((d, k))
    def month_row(cache, base, d, sid, k):
        m = d[:7]
        if m not in cache:
            rows = {}
            for r in _csv(base / f"{m}.csv.gz"):
                key = (r["date"], r["sid"], r["kind"])
                if key not in rows or (r.get("lead") and rows[key].get("lead") and abs(float(r["lead"]) - 24) < abs(float(rows[key]["lead"]) - 24)):
                    rows[key] = r   # HRRR: the lead nearest a day ahead
            cache[m] = rows
        return cache[m].get((d, sid, k))
    out = []
    for r in rated:
        try:
            lat, lon = (float(r["lat"]), float(r["lon"])) if r.get("lat") else pos.get(r["pid"], (None, None))
        except ValueError:
            lat = lon = None
        if lat is None:
            continue
        skyp = sum(float(r[k]) for k in ("vivid", "plain", "dull", "fog"))
        if skyp < imagerate.SKY_MIN and "s" not in (r.get("words") or ""):
            continue   # sky photos only, as imagerate.analyse
        ns = nearest_station(st, lat, lon)
        if not ns:
            continue
        sid, km = ns; kind = EV[r["event"]]
        row = {"pid": r["pid"], "date": r["date"], "event": kind, "lat": round(lat, 4), "lon": round(lon, 4), "sid": sid, "km": round(km, 1),
               "vivid_sky": round(float(r["vivid"]) / max(skyp, 1e-6), 3), **{k: r.get(k) for k in ("vivid", "aes", "plain", "dull", "fog", "words")}}
        f = fc_row(sid, r["date"], kind) or {}
        row.update({c: f.get(c) for c in FC_COLS})
        h = month_row(hr, hrrrhist.OUT, r["date"], sid, kind) or {}
        row.update({f"h_{c}": h.get(c) for c in H_COLS})
        g = month_row(gs, goeshist.OUT, r["date"], sid, kind) or {}
        row.update({f"g_{c}": g.get(c) for c in G_COLS})
        out.append(row)
    OUT.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT / "colour.csv.gz", "wt", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, extrasaction="ignore"); w.writeheader(); w.writerows(out)
    has = lambda r, cols: any(r.get(c) not in (None, "") for c in cols)
    summ = {"gen": iso(utcnow()), "rows": len(out), "rated_since_start": len(rated),
            "with_fc": sum(has(r, [c for c in FC_COLS if c.startswith("f")]) for r in out),
            "with_airport_obs": sum(has(r, ["o_max"]) for r in out),
            "with_hrrr": sum(has(r, ["h_tcc"]) for r in out), "with_goes": sum(has(r, ["g_cloud"]) for r in out),
            "airports": len({r["sid"] for r in out}), "by_year": {}, "by_event": {},
            "bytes": (OUT / "colour.csv.gz").stat().st_size}
    for r in out:
        summ["by_year"][r["date"][:4]] = summ["by_year"].get(r["date"][:4], 0) + 1
        summ["by_event"][r["event"]] = summ["by_event"].get(r["event"], 0) + 1
    json.dump(summ, open(OUT / "summary.json", "w"), indent=1)
    log.info("colourhist: %s", summ)
    return (f"{summ['rows']} rated sky photos within {MAX_KM} km of {summ['airports']} airports since {START}: "
            f"{summ['with_fc']} with day-ahead forecasts, {summ['with_hrrr']} with HRRR, {summ['with_goes']} with GOES ({summ['bytes'] // 1024} KB)")


def run():
    return build()
