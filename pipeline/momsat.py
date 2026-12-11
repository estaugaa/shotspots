"""Satellite truth for moments with no airport near (roadmap 4.1, hit rates per kind). MEASURED by GOES.

For every past moment in the lower 48 (lat 24-50, lon -125 to -66) this job reads, from NOAA's public GOES archive on AWS,
the cloud-top-height scan (ABI-L2-ACHAC, CONUS, ~10 km pixels) nearest the moment's time: GOES-18 west of 105 W, GOES-19
east of it (as goes.py and goeshist.py). In a 3 x 3 pixel box (~30 km) around the moment's place:
  cloud   share of pixels with a retrieved cloud top (none = clear; thin cloud the retrieval skips counts as clear)
  low2    share with tops below 2 km
  low4    share with tops below 4 km (the layer that blocks a low sun: goes.py's d9)
  high    share with tops at 6 km or higher
Saved per moment in data/moments/sat.json (the scans stay on AWS, but reading them is the slow part), with the sun's
altitude at the moment so day and night can be judged apart. moments.grade() uses them: an airport report first; the
satellite only where none is near, and only for a class (day: sun above -6 deg; night) whose satellite-vs-airport
agreement where both exist passes AGREE_MIN with at least AGREE_PAIRS pairs (published in grades.json).
Chains itself (.more) while moments are left.

    python -m pipeline momsat
"""
import datetime as dt, json, math, re, time
from .common import http, soft_fail, utcnow, DATA
from . import archive

CACHE = DATA / "moments" / "sat.json"
BOX = (24.0, 50.0, -125.0, -66.0)
SPLIT_LON = -105.0
WEST, EAST = "https://noaa-goes18.s3.amazonaws.com", "https://noaa-goes19.s3.amazonaws.com"
MAX_OFF_MIN = 20          # the scan must be within this of the moment
BUDGET_MIN = 40
DAYS = 45
KEYS = ("cloud", "low2", "low4", "high", "sun", "off")


def mkey(r):
    return "|".join([r["tile"], r["kind"], r["t"], str(r.get("spot")), r["title"].split(" (")[0]])


def place(r):
    if r.get("lat") is not None: return r["lat"], r["lon"]
    la, lo = map(int, r["tile"].split("_")); return la + 0.5, lo + 0.5


def in_box(lat, lon):
    return BOX[0] <= lat <= BOX[1] and BOX[2] <= lon <= BOX[3]


def sun_alt(lat, lon, t):
    """Solar altitude (deg), NOAA's short formula (good to ~0.5 deg)."""
    d = t.timetuple().tm_yday; h = t.hour + t.minute / 60 + t.second / 3600
    g = 2 * math.pi / 365 * (d - 1 + (h - 12) / 24)
    decl = 0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    ha = math.radians((h * 60 + eqt + 4 * lon) / 4 - 180)
    la = math.radians(lat)
    return math.degrees(math.asin(math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)))


def is_day(v):
    return v["sun"] >= -6


def _scan_time(key):
    m = re.search(r"_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})", key)
    y, j, H, M, S = map(int, m.groups())
    return dt.datetime(y, 1, 1, H, M, S, tzinfo=dt.timezone.utc) + dt.timedelta(days=j - 1)


def _hour_keys(bucket, hour, memo):
    k = (bucket, hour)
    if k not in memo:
        pre = f"ABI-L2-ACHAC/{hour:%Y}/{hour.timetuple().tm_yday:03d}/{hour:%H}/"
        memo[k] = re.findall(r"<Key>([^<]+\.nc)</Key>", http(bucket + "/", params={"list-type": 2, "prefix": pre}, timeout=60).text)
    return memo[k]


def nearest_scan(bucket, t, memo):
    best = None
    for hour in (t.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=d) for d in (-1, 0, 1)):
        for key in _hour_keys(bucket, hour, memo):
            off = abs((_scan_time(key) - t).total_seconds()) / 60
            if best is None or off < best[0]: best = (off, key)
    return best if best and best[0] <= MAX_OFF_MIN else None


def measure(ds, pts):
    """{id: (cloud, low2, low4, high)} in % of a 3x3 pixel box."""
    import numpy as np
    from . import goes as G
    ht = ds["HT"].values
    iy, ix = G.to_index(ds, [p[1] for p in pts], [p[2] for p in pts])
    out = {}
    for (i, _, _), y, x in zip(pts, iy, ix):
        b = ht[max(0, y - 1):y + 2, max(0, x - 1):x + 2].astype(float)
        if not b.size: continue
        ok = np.isfinite(b); n = b.size; c = b[ok]
        out[i] = (round(100 * ok.sum() / n), round(100 * (c < 2000).sum() / n), round(100 * (c < 4000).sum() / n), round(100 * (c >= 6000).sum() / n))
    return out


def load():
    try: return json.loads(CACHE.read_text())
    except FileNotFoundError: return {}
    except Exception as e: soft_fail("momsat: cache unreadable", e); return {}


def save(c):
    CACHE.parent.mkdir(parents=True, exist_ok=True); CACHE.write_text(json.dumps(c, separators=(",", ":")))


def pending(recs, cache, now):
    """Past moments (latest prediction of each) in the box with no satellite value yet, oldest first."""
    last = {}
    for r in recs:
        k = mkey(r)
        if k not in last or r["made"] > last[k]["made"]: last[k] = r
    out = []
    for k, r in last.items():
        if k in cache: continue
        t = dt.datetime.fromisoformat(r["t"].replace("Z", "+00:00"))
        if not (now - dt.timedelta(days=DAYS) <= t <= now - dt.timedelta(hours=1)): continue
        lat, lon = place(r)
        if in_box(lat, lon): out.append((t, k, lat, lon))
    return sorted(out)


def run(budget_min=BUDGET_MIN):
    t0 = time.time(); now = utcnow(); cache = load(); memo = {}
    recs = archive.read_jsonl("moments", since=(now - dt.timedelta(days=DAYS + 1)).strftime("%Y-%m"))
    todo = pending(recs, cache, now)
    groups = {}   # scan key -> [(k, lat, lon, t, off)]
    for t, k, lat, lon in todo:
        if (time.time() - t0) / 60 > budget_min / 3: break   # listing is cheap but not free
        bucket = WEST if lon < SPLIT_LON else EAST
        try: s = nearest_scan(bucket, t, memo)
        except Exception as e: soft_fail("momsat: list scans", e); continue
        if not s: cache[k] = None; continue   # no scan near that time: ungradable by satellite
        groups.setdefault((bucket, s[1]), []).append((k, lat, lon, t, s[0]))
    from . import goes as G
    scans = done = 0
    for (bucket, key), who in sorted(groups.items(), key=lambda kv: kv[0][1]):
        if (time.time() - t0) / 60 > budget_min: break
        try:
            ds = G.open_nc(key, bucket); scans += 1
            m = measure(ds, [(k, lat, lon) for k, lat, lon, _, _ in who])
        except Exception as e: soft_fail("momsat: scan", e); continue
        for k, lat, lon, t, off in who:
            if k in m:
                cache[k] = dict(zip(KEYS, (*m[k], round(sun_alt(lat, lon, t), 1), round(off, 1)))); done += 1
            else: cache[k] = None
    cutoff = (now - dt.timedelta(days=DAYS + 5)).isoformat()
    cache = {k: v for k, v in cache.items() if k.split("|")[2] >= cutoff}
    save(cache)
    left = len(pending(recs, cache, now))
    if left: open(".more", "w").write("1")
    from . import moments
    try: g = moments.grade()
    except Exception as e: soft_fail("momsat: regrade", e); g = "regrade failed"
    return f"{done} moments measured from {scans} GOES scans; {left} left; graded: {g}"
