"""Rainbow rule vs real rainbows (roadmap 3.2). Truth: Commons photos with 'rainbow' in the file name (flag r in
data/archive/commons/photos_*_v3.csv.gz), one per photographer per day. Weather: ERA5 hourly from the Open-Meteo
archive at the spot and 25 km toward / away from the sun, for the photo day +-6 days.

For each rule variant: hit rate = share of rainbow hours where it fires (photo hour, or within 1 h), control rate =
share of the same local hour on the 12 other days at the same place where it fires, lift = hit / control. Days are
split by year parity (even = fit, odd = check) so a chosen variant is judged on photos it wasn't picked on.

Noise kept out, and counted: photos whose sun was not 1-45 deg up at the stated time (rainbows need a low sun; also
catches wrong camera clocks and rainbow-coloured things shot at noon or night), and places with rainbow photos on 6+
days within 1 km (Rainbow Bridge, Rainbow Falls, fountains and spray bows).

    python tools/rainbowtruth.py [max_events]      -> ux/rainbowtruth.txt, ux/rainbowtruth.json
Runs on Actions (rainbow-check.yml on branch pushes); ~3 archive calls per event."""
import csv, gzip, json, math, random, sys, time, datetime as dt, urllib.request, urllib.parse, collections
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.sunlite import tz_for

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "ux"; OUT.mkdir(exist_ok=True)
MAXN = int(sys.argv[1]) if len(sys.argv) > 1 else 700
SPAN = 6
VARS = "precipitation,weather_code,cloud_cover,sunshine_duration"


def sun_altaz(lat, lon, t):
    """Solar altitude and azimuth (deg) at UTC datetime t; NOAA approximation, ~0.5 deg."""
    n = t.timetuple().tm_yday
    hr = t.hour + t.minute / 60
    g = 2 * math.pi / 365 * (n - 1 + (hr - 12) / 24)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = 0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g)
    ha = math.radians((hr * 60 + eq + 4 * lon) / 4 - 180)
    la = math.radians(lat)
    cz = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    alt = math.degrees(math.asin(max(-1, min(1, cz))))
    az = (math.degrees(math.atan2(math.sin(ha), math.cos(ha) * math.sin(la) - math.tan(decl) * math.cos(la))) + 180) % 360
    return alt, az


def dest(lat, lon, az, km):
    d = km / 6371; a = math.radians(az); la = math.radians(lat); lo = math.radians(lon)
    la2 = math.asin(math.sin(la) * math.cos(d) + math.cos(la) * math.sin(d) * math.cos(a))
    lo2 = lo + math.atan2(math.sin(a) * math.sin(d) * math.cos(la), math.cos(d) - math.sin(la) * math.sin(la2))
    return math.degrees(la2), math.degrees(lo2)


def km(a, b):
    return 6371 * math.hypot(math.radians(b[0] - a[0]), math.radians(b[1] - a[1]) * math.cos(math.radians(a[0])))


def events():
    idx = json.load(open(ROOT / "data/archive/commons/index.json"))
    rows = []
    with gzip.open(ROOT / "data/archive/commons" / idx["file"], "rt", encoding="utf-8") as f:
        for d in csv.DictReader(f):
            if "r" in d["words"]:
                rows.append(d)
    seen, ev, drop = set(), [], collections.Counter()
    for d in rows:
        try:
            lat, lon = float(d["lat"]), float(d["lon"])
            local = dt.datetime.strptime(d["taken"], "%Y-%m-%d %H:%M")
        except Exception:
            drop["bad row"] += 1; continue
        if not (1979 <= local.year <= dt.date.today().year - (1 if dt.date.today().month < 3 else 0)):
            drop["year outside ERA5 / camera clock unset"] += 1; continue
        k = (d["who"] or d["pid"], local.date())
        if k in seen:
            drop["same photographer, same day"] += 1; continue
        seen.add(k)
        ev.append({"lat": lat, "lon": lon, "local": local, "who": d["who"]})
    # named places / spray bows: rainbow photos on 6+ different days within ~1 km
    cells = collections.defaultdict(set)
    for e in ev:
        cells[(round(e["lat"] * 100), round(e["lon"] * 100))].add(e["local"].date())
    busy = {c for c, days in cells.items() if len(days) >= 6}
    out = []
    for e in ev:
        c = (round(e["lat"] * 100), round(e["lon"] * 100))
        if any((c[0] + i, c[1] + j) in busy for i in (-1, 0, 1) for j in (-1, 0, 1)):
            drop["place with rainbow photos on 6+ days (named place / spray)"] += 1; continue
        tz = ZoneInfo(tz_for({"lat": e["lat"], "lon": e["lon"]}))
        utc = e["local"].replace(tzinfo=tz).astimezone(dt.timezone.utc)
        alt, az = sun_altaz(e["lat"], e["lon"], utc)
        if not (1 <= alt <= 45):
            drop["sun not 1-45 deg up at the photo time"] += 1; continue
        e.update(utc=utc, tz=tz, alt=alt, az=az); out.append(e)
    return out, drop, len(rows)


def fetch(pts, d0, d1, tries=6):
    q = urllib.parse.urlencode({"latitude": ",".join(f"{p[0]:.3f}" for p in pts), "longitude": ",".join(f"{p[1]:.3f}" for p in pts),
                                "start_date": d0.isoformat(), "end_date": d1.isoformat(), "hourly": VARS, "timezone": "GMT"})
    for i in range(tries):
        try:
            with urllib.request.urlopen("https://archive-api.open-meteo.com/v1/archive?" + q, timeout=60) as r:
                j = json.load(r)
            return j if isinstance(j, list) else [j]
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(20 * (i + 1)); continue
            if e.code == 400:
                return None
            time.sleep(3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    return None


def at(h, t):
    """row of hourly values at the hour starting at t (UTC, floored)"""
    key = t.replace(minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")
    try:
        i = h["time"].index(key)
    except ValueError:
        return None
    return {k: h[k][i] for k in VARS.split(",")}


# rule variants. here/away/toward: hourly rows at the spot, 25 km opposite the sun, 25 km toward the sun.
def showers_app(c, lo=0.1, hi=4.0):
    return c["weather_code"] in (80, 81, 82, 95) or (c["precipitation"] is not None and lo <= c["precipitation"] < hi)


def sunny(c, secs=600):
    return c["sunshine_duration"] is not None and c["sunshine_duration"] >= secs


RULES = {
    # app/extras.js rainbowAt (beyond the 25 km 15-minute ring): sun on the spot, showers opposite the sun (no rain-chance in ERA5)
    "app: sun here + showers 25 km opposite": lambda h, a, t, alt: 3 <= alt <= 42 and sunny(h) and showers_app(a),
    # app/app.js sky layer (fitFor): showery at the spot itself and sun breaks, sun under 42
    "app: showery + sun breaks at the spot": lambda h, a, t, alt: -1 < alt < 42 and sunny(h) and (h["weather_code"] in (80, 81, 82, 95) or (h["precipitation"] or 0) > 0),
    # variants (judged on held-out years)
    "sun here (>=20 min) + showers opposite": lambda h, a, t, alt: 3 <= alt <= 42 and sunny(h, 1200) and showers_app(a),
    "sun here (>=5 min) + showers opposite": lambda h, a, t, alt: 3 <= alt <= 42 and sunny(h, 300) and showers_app(a),
    "sun here + any rain opposite (>=0.05 mm)": lambda h, a, t, alt: 3 <= alt <= 42 and sunny(h) and (a["precipitation"] or 0) >= 0.05,
    "sun here + rain opposite + dry toward the sun": lambda h, a, t, alt: 3 <= alt <= 42 and sunny(h) and showers_app(a) and (t["precipitation"] or 0) < 0.1,
    "sun here + rain here or opposite": lambda h, a, t, alt: 3 <= alt <= 42 and sunny(h) and (showers_app(a) or (h["precipitation"] or 0) >= 0.1),
}


def main():
    ev, drop, nraw = events()
    random.seed(7); random.shuffle(ev); ev = ev[:MAXN]
    res = {k: {"fit": [0, 0, 0, 0], "check": [0, 0, 0, 0]} for k in RULES}   # hits, events, control fires, controls
    near = {k: 0 for k in RULES}
    done = miss = 0
    for n, e in enumerate(ev):
        here = (e["lat"], e["lon"]); away = dest(*here, (e["az"] + 180) % 360, 25); tow = dest(*here, e["az"], 25)
        d = e["utc"].date()
        j = fetch([here, away, tow], d - dt.timedelta(days=SPAN), d + dt.timedelta(days=SPAN))
        time.sleep(0.4)
        if not j or len(j) < 3:
            miss += 1; continue
        H, A, T = (x["hourly"] for x in j)
        part = "fit" if e["local"].year % 2 == 0 else "check"
        def fires(rule, t):
            h, a, w = at(H, t), at(A, t), at(T, t)
            if not h or not a or not w or h["sunshine_duration"] is None:
                return None
            alt, _ = sun_altaz(e["lat"], e["lon"], t)
            return bool(RULES[rule](h, a, w, alt))
        for k in RULES:
            f0 = fires(k, e["utc"])
            if f0 is None:
                continue
            r = res[k][part]; r[1] += 1; r[0] += f0
            if f0 or fires(k, e["utc"] - dt.timedelta(hours=1)) or fires(k, e["utc"] + dt.timedelta(hours=1)):
                near[k] += 1
            for dd in range(-SPAN, SPAN + 1):
                if dd == 0:
                    continue
                c = fires(k, e["utc"] + dt.timedelta(days=dd))
                if c is not None:
                    r[3] += 1; r[2] += c
        done += 1
        if n % 50 == 0:
            print(f"{n}/{len(ev)} events, {miss} without weather", flush=True)
    lines = [f"Rainbow rule vs Commons rainbow photos ({dt.datetime.utcnow():%Y-%m-%d}; ERA5 hourly via the Open-Meteo archive)",
             f"Photos flagged rainbow: {nraw}. Dropped:", *[f"  {v}: {k}" for k, v in drop.most_common()],
             f"Events checked (random sample of the rest, max {MAXN}): {len(ev)}; ERA5 found for {done}, missing {miss}.",
             "hit = rule fires at the photo hour; ctrl = fires at the same hour on the 12 surrounding days at the same place.",
             "lift = hit / ctrl. fit = even years, check = odd years (a variant is chosen on fit and judged on check).", ""]
    out = {"gen": dt.datetime.utcnow().isoformat() + "Z", "n_photos": nraw, "dropped": dict(drop), "events": done, "rules": {}}
    for k, v in res.items():
        row = {}
        for part in ("fit", "check"):
            h, n_, c, nc = v[part]
            hr, cr = (h / n_ if n_ else None), (c / nc if nc else None)
            row[part] = {"hit": round(hr, 3) if hr is not None else None, "ctrl": round(cr, 4) if cr is not None else None,
                         "lift": round(hr / cr, 2) if hr and cr else None, "n": n_}
        tot = [v["fit"][i] + v["check"][i] for i in range(4)]
        row["all"] = {"hit": round(tot[0] / tot[1], 3) if tot[1] else None, "within_1h": round(near[k] / tot[1], 3) if tot[1] else None,
                      "ctrl": round(tot[2] / tot[3], 4) if tot[3] else None, "lift": round((tot[0] / tot[1]) / (tot[2] / tot[3]), 2) if tot[1] and tot[2] and tot[0] else None, "n": tot[1]}
        out["rules"][k] = row
        a = row["all"]
        lines.append(f"{k}\n  all: hit {a['hit']} (within 1 h {a['within_1h']}), ctrl {a['ctrl']}, lift {a['lift']}, n={a['n']}"
                     f"\n  fit: {row['fit']}\n  check: {row['check']}")
    (OUT / "rainbowtruth.txt").write_text("\n".join(lines) + "\n")
    (OUT / "rainbowtruth.json").write_text(json.dumps(out, indent=1))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
