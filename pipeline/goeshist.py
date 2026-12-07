"""Historical training set #3 (MEASURED by satellite): what the cloud really was, including the high cloud airports can't
see (they report only up to 12,000 ft), at every airport sunrise and sunset since March 2024.

From NOAA's GOES archive on AWS (public): the cloud-top height product (ABI-L2-ACHAC, CONUS, ~10 km, 0.3 MB a scan),
the scan nearest the top of the event hour. GOES-West (GOES-18) for airports west of 105 W; GOES-East east of it:
GOES-16 until 2025-04-07, then GOES-19 (it replaced GOES-16 that week, checked Dec 7). In a 5 x 5 pixel box (~50 km)
around each airport:
  cloud   share of pixels with a retrieved cloud top (no retrieval = clear; the cloud mask product is 10x larger, so it is
          left out: this undercounts thin cloud the height retrieval skips)
  low / mid / high   share of pixels with tops below 2 km / 2-6 km / above 6 km (high: cirrus, the colour canvas)
  top     median cloud-top height of the cloudy pixels (m)
Output: data/hist/goes/<YYYY-MM>.csv.gz (date, sid, kind, sat, cloud, low, mid, high, top). Chains itself (.more);
~20 scans (6 MB) a day.

    python -m pipeline goeshist
"""
import csv, io, json, re, time, datetime as dt
from .common import http, soft_fail, log, utcnow, DATA
from .histfc import stations, START
from .hrrrhist import events
from . import goes as G

OUT = DATA / "hist" / "goes"
STATE = DATA / "hist" / "goeshist_state.json"
COLS = ["date", "sid", "kind", "sat", "cloud", "low", "mid", "high", "top"]
SPLIT_LON, EAST_SWITCH = -105.0, dt.date(2025, 4, 7)
BUDGET_MIN = 300


def sat_for(lon, day):
    if lon < SPLIT_LON:
        return "https://noaa-goes18.s3.amazonaws.com"
    return "https://noaa-goes16.s3.amazonaws.com" if day < EAST_SWITCH else "https://noaa-goes19.s3.amazonaws.com"


def scan_key(bucket, hour):
    pre = f"ABI-L2-ACHAC/{hour:%Y}/{hour.timetuple().tm_yday:03d}/{hour:%H}/"
    keys = re.findall(r"<Key>([^<]+\.nc)</Key>", http(bucket + "/", params={"list-type": 2, "prefix": pre}, timeout=60).text)
    return sorted(keys)[0] if keys else None


def measure(ds, pts):
    """{sid: (cloud, low, mid, high, top)} from one cloud-top-height scan."""
    import numpy as np
    ht = ds["HT"].values
    iy, ix = G.to_index(ds, [p[1] for p in pts], [p[2] for p in pts])
    out = {}
    for (sid, _, _), y, x in zip(pts, iy, ix):
        b = ht[max(0, y - 2):y + 3, max(0, x - 2):x + 3].astype(float)
        if not b.size:
            continue
        ok = np.isfinite(b); n = b.size; c = b[ok]
        out[sid] = (round(100 * ok.sum() / n), round(100 * (c < 2000).sum() / n), round(100 * ((c >= 2000) & (c < 6000)).sum() / n),
                    round(100 * (c >= 6000).sum() / n), int(np.median(c)) if c.size else None)
    return out


def run():
    t0 = time.time(); left = lambda: BUDGET_MIN - (time.time() - t0) / 60
    st = stations()
    try:
        state = json.load(open(STATE))
    except Exception:
        state = {}
    day = dt.date.fromisoformat(state["next"]) if state.get("next") else START
    end = utcnow().date() - dt.timedelta(days=3)
    buf, days, scans = {}, 0, 0
    while day <= end and left() > 15:
        groups = {}
        for sid, kind, hour in events(st, day):
            lat, lon = st[sid]
            groups.setdefault((sat_for(lon, day), hour), []).append((sid, kind, lat, lon))
        rows = []
        for (bucket, hour), who in sorted(groups.items(), key=lambda kv: kv[0][1]):
            try:
                key = scan_key(bucket, hour)
                if not key:
                    continue
                ds = G.open_nc(key, bucket); scans += 1
                m = measure(ds, [(sid, lat, lon) for sid, _, lat, lon in who])
                sat = re.search(r"_(G\d\d)_", key).group(1)
                for sid, kind, _, _ in who:
                    if sid in m:
                        c, lo, mi, hi, top = m[sid]
                        rows.append({"date": str(day), "sid": sid, "kind": kind, "sat": sat, "cloud": c, "low": lo, "mid": mi, "high": hi, "top": top})
            except Exception as e:
                soft_fail("goeshist: scan", e)
        buf.setdefault(day.strftime("%Y-%m"), []).extend(rows)
        day += dt.timedelta(days=1); days += 1
        if day.day == 1 or day > end or left() <= 15:
            for mth, rs in buf.items():
                _write_goes(mth, rs)
            buf = {}
            STATE.parent.mkdir(parents=True, exist_ok=True)
            json.dump({"next": str(day), "end": str(end), "stations": len(st)}, open(STATE, "w"))
    for mth, rs in buf.items():
        _write_goes(mth, rs)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"next": str(day), "end": str(end), "stations": len(st)}, open(STATE, "w"))
    if day <= end:
        open(".more", "w").write("1")
    return f"{days} days added this run ({scans} scans), up to {day - dt.timedelta(days=1)}; {'more to do' if day <= end else 'complete'} ({len(st)} airports)"


def _write_goes(month, rows):
    import gzip
    OUT.mkdir(parents=True, exist_ok=True); p = OUT / f"{month}.csv.gz"; old = []
    if p.exists():
        old = list(csv.DictReader(gzip.open(p, "rt")))
    seen = {(r["date"], r["sid"], r["kind"]) for r in rows}
    old = [r for r in old if (r["date"], r["sid"], r["kind"]) not in seen]
    with gzip.open(p, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS); w.writeheader(); w.writerows(old + rows)
