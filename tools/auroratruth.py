"""Aurora visibility by Kp vs where people actually photographed it (roadmap 3.2).

The app says aurora is possible at Kp 5 from about 44 N, and "Washougal needs about Kp 6 on camera" (app/app.js; the
alert default is Kp 6, pipeline/alerts.py). NOAA's OVATION map only publishes the latest nowcast, so it can't be
checked against history. Truth used instead: Commons photos whose names mention night-sky words (flag n: aurora,
northern lights, milky way, stars), taken in the dark (sun 12+ deg down), counted as photographer-nights, and the
GFZ Potsdam Kp record (definitive, since 1932). On nights when aurora is visible somewhere, night-sky photographers
there jump above their usual rate; Milky Way and star photos don't depend on Kp, so they only set the baseline.

For each geomagnetic-latitude band (dipole, IGRF-2020 pole 80.7 N 72.7 W) and each night's max Kp (00-12 UTC):
rate = photographer-nights per night with that Kp, ratio = rate / rate on Kp 0-3 nights. A ratio of 2+ on 10+
photographer-nights marks a Kp at which aurora was being photographed in that band.

    python tools/auroratruth.py   -> ux/auroratruth.txt, ux/auroratruth.json"""
import csv, gzip, json, math, sys, collections, datetime as dt, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.sunlite import tz_for
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rainbowtruth import sun_altaz

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "ux"; OUT.mkdir(exist_ok=True)
KP_URL = "https://kp.gfz-potsdam.de/app/files/Kp_ap_since_1932.txt"
PLAT, PLON = math.radians(80.7), math.radians(-72.7)
BINS = [(0, 3.7, "0-3"), (3.7, 4.7, "4"), (4.7, 5.7, "5"), (5.7, 6.7, "6"), (6.7, 7.7, "7"), (7.7, 10, "8-9")]


def mlat(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    return math.degrees(math.asin(math.sin(la) * math.sin(PLAT) + math.cos(la) * math.cos(PLAT) * math.cos(lo - PLON)))


def kp_nights():
    """{night date (local evening, US): max Kp in 00-12 UTC of the next day}"""
    txt = urllib.request.urlopen(KP_URL, timeout=120).read().decode()
    kp = collections.defaultdict(float)
    for line in txt.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        p = line.split()
        try:
            y, m, d, h, k = int(p[0]), int(p[1]), int(p[2]), float(p[3]), float(p[7])
        except Exception:
            continue
        if y < 2003 or k < 0 or h >= 12:
            continue
        night = dt.date(y, m, d) - dt.timedelta(days=1)
        kp[night] = max(kp[night], k)
    return kp


def kbin(k):
    return next(b[2] for b in BINS if b[0] <= k < b[1])


def main():
    kp = kp_nights()
    idx = json.load(open(ROOT / "data/archive/commons/index.json"))
    seen = set(); tzc = {}
    with gzip.open(ROOT / "data/archive/commons" / idx["file"], "rt", encoding="utf-8") as f:
        for d in csv.DictReader(f):
            if "n" not in d["words"]:
                continue
            try:
                lat, lon = float(d["lat"]), float(d["lon"]); local = dt.datetime.strptime(d["taken"], "%Y-%m-%d %H:%M")
            except Exception:
                continue
            if lat < 24 or lat > 50 or lon < -125 or lon > -66:   # lower 48 (Alaska sits under the oval: a different question)
                continue
            key = (round(lat, 1), round(lon, 1))
            if key not in tzc:
                tzc[key] = ZoneInfo(tz_for({"lat": lat, "lon": lon}))
            utc = local.replace(tzinfo=tzc[key]).astimezone(dt.timezone.utc)
            if sun_altaz(lat, lon, utc)[0] > -12:
                continue
            night = (local - dt.timedelta(hours=12)).date()
            if night not in kp:
                continue
            seen.add((d["who"] or d["pid"], night, int(mlat(lat, lon) // 2 * 2)))
    nights_by_bin = collections.Counter(kbin(k) for n, k in kp.items() if 2005 <= n.year <= dt.date.today().year)
    cnt = collections.Counter((band, kbin(kp[n])) for _, n, band in seen if 2005 <= n.year)
    bands = sorted({b for b, _ in cnt})
    lines = [f"Night-sky photographers by geomagnetic latitude and Kp (Commons, lower 48, 2005-; GFZ Kp). {len(seen)} photographer-nights.",
             "ratio = photographer-nights per night at that Kp / per night at Kp 0-3 (n in brackets). 2+ on 10+ = aurora being photographed.",
             "nights: " + ", ".join(f"Kp {b[2]}: {nights_by_bin[b[2]]}" for b in BINS), ""]
    table = {}
    for band in bands:
        base = cnt[(band, "0-3")] / max(1, nights_by_bin["0-3"])
        row = {}
        for _, _, b in BINS:
            n = cnt[(band, b)]; rate = n / max(1, nights_by_bin[b])
            row[b] = {"n": n, "ratio": round(rate / base, 2) if base else None}
        first = next((b for _, _, b in BINS[1:] if row[b]["n"] >= 10 and (row[b]["ratio"] or 0) >= 2), None)
        table[band] = {"row": row, "first_kp": first}
        lines.append(f"mlat {band}-{band + 2}: " + "  ".join(f"Kp{b} {row[b]['ratio']}({row[b]['n']})" for _, _, b in BINS) + f"   -> first Kp with 2x: {first}")
    for name, la, lo in [("Washougal", 45.58, -122.35), ("Seattle", 47.6, -122.33), ("Bend", 44.06, -121.31), ("Denver", 39.74, -104.99),
                         ("Duluth", 46.79, -92.1), ("Acadia", 44.35, -68.21), ("Chicago", 41.88, -87.63)]:
        lines.append(f"  {name} ({la} N) is at mlat {mlat(la, lo):.1f}")
    (OUT / "auroratruth.txt").write_text("\n".join(lines) + "\n")
    (OUT / "auroratruth.json").write_text(json.dumps({"gen": dt.datetime.utcnow().isoformat() + "Z", "nights": dict(nights_by_bin), "bands": table}, indent=1))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
