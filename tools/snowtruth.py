"""Fresh snow on the big peaks vs SNODAS (roadmap 3.2). The app says "fresh snow on <peak>" when Open-Meteo's model
snowfall at the summit adds up to 3+ cm over the last 48 h (app/extras.js freshSnowOn). Truth: NOAA SNODAS daily snow
depth (1 km, CONUS, assimilates station and satellite snow data), median of the 3x3 cells at the summit: a fresh-snow
day is a depth rise of 3+ cm over 48 h.

Model side: Open-Meteo historical-forecast API (the archived forecasts the app would have seen), snowfall summed over the
48 h before 06 UTC. Thresholds 1, 3, 5, 10 cm are compared (hit rate, false-alarm ratio, critical success index).

    python tools/snowtruth.py   -> ux/snowtruth.txt, ux/snowtruth.json   (snow-check on Actions; ~135 SNODAS tars)"""
import gzip, io, json, re, sys, tarfile, time, datetime as dt, urllib.request, urllib.parse, statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "ux"; OUT.mkdir(exist_ok=True)
PEAKS = [("Mt. Hood", 45.3736, -121.6959), ("Mt. St. Helens", 46.1914, -122.1956), ("Mt. Adams", 46.2024, -121.4909), ("Mt. Rainier", 46.8529, -121.7604),
         ("Mt. Jefferson", 44.6744, -121.7997), ("Mt. Baker", 48.7768, -121.8145), ("Glacier Peak", 48.1125, -121.1139), ("Mt. Olympus", 47.8013, -123.7108),
         ("South Sister", 44.1034, -121.7693), ("Mt. Bachelor", 43.979, -121.6884), ("Mt. Shasta", 41.4092, -122.1949), ("Lassen Peak", 40.4882, -121.5049),
         ("Mt. Whitney", 36.5785, -118.2923), ("Grand Teton", 43.7411, -110.8024), ("Longs Peak", 40.2549, -105.6151), ("Pikes Peak", 38.8409, -105.0423),
         ("Mt. Blue Sky", 39.5883, -105.6438), ("Mt. Timpanogos", 40.3908, -111.6458), ("Humphreys Peak", 35.3464, -111.6779), ("Wheeler Peak", 36.5569, -105.4167),
         ("Mt. Washington", 44.2706, -71.3033), ("Mt. Mitchell", 35.7648, -82.2652)]
PERIODS = [(dt.date(2024, 12, 1), dt.date(2025, 2, 28)), (dt.date(2026, 10, 15), dt.date(2026, 11, 27))]
RISE_MM = 30


def get(url, tries=5, timeout=120):
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e
            if getattr(e, "code", None) in (400, 404):
                try:
                    return e.read()   # the API's error text, so the caller can say why
                except Exception:
                    return None
            time.sleep((20 if getattr(e, "code", None) == 429 else 5) * (i + 1))
    print(f"gave up: {url[:100]} ({last})", flush=True)
    return None


def snodas_depths(day):
    """{peak: median depth mm of the 3x3 cells} from the masked SNODAS file for that day, or None."""
    url = f"https://noaadata.apps.nsidc.org/NOAA/G02158/masked/{day:%Y}/{day:%m_%b}/SNODAS_{day:%Y%m%d}.tar"
    raw = get(url)
    if not raw:
        return None
    try:
        tf = tarfile.open(fileobj=io.BytesIO(raw))
    except Exception:
        return None   # an error page, not a tar
    names = tf.getnames()
    dat = next((n for n in names if "ssmv11036" in n and n.endswith(".dat.gz")), None)
    hdr = next((n for n in names if "ssmv11036" in n and (n.endswith(".txt.gz") or n.endswith(".Hdr.gz"))), None)
    if not dat:
        return None
    meta = {}
    if hdr:
        for line in gzip.decompress(tf.extractfile(hdr).read()).decode("latin-1").splitlines():
            if ":" in line:
                k, v = line.split(":", 1); meta[k.strip().lower()] = v.strip()
    ncol = int(meta.get("number of columns", 6935)); nrow = int(meta.get("number of rows", 3351))
    x0 = float(meta.get("minimum x-axis coordinate", -124.733749999999)); y1 = float(meta.get("maximum y-axis coordinate", 52.874583333332))
    res = float(meta.get("x-axis resolution", 0.00833333333333))
    nod = float(meta.get("no data value", -9999))
    buf = gzip.decompress(tf.extractfile(dat).read())
    out = {}
    for name, lat, lon in PEAKS:
        c, r = int((lon - x0) / res), int((y1 - lat) / res)
        vals = []
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                rr, cc = r + dr, c + dc
                if 0 <= rr < nrow and 0 <= cc < ncol:
                    o = 2 * (rr * ncol + cc); v = int.from_bytes(buf[o:o + 2], "big", signed=True)
                    if v != nod and v < 32000:   # 32767 = SNODAS cap on glacier cells (Rainier): no depth change readable
                        vals.append(v)
        out[name] = statistics.median(vals) if vals else None
    return out


def model_snow(d0, d1):
    """{peak: {date: cm of snowfall in the 48 h before 06 UTC that day}} from the historical-forecast API, one peak a call
    (one call for all 22 failed on Actions for Oct-Nov 2026: empty answer). Peaks that still fail are left out and counted."""
    out, failed = {}, []
    for name, lat, lon in PEAKS:
        q = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "start_date": (d0 - dt.timedelta(days=3)).isoformat(),
                                    "end_date": d1.isoformat(), "hourly": "snowfall", "timezone": "GMT"})
        raw = get("https://historical-forecast-api.open-meteo.com/v1/forecast?" + q, timeout=120)
        time.sleep(1)
        try:
            x = json.loads(raw)
            t, sf = x["hourly"]["time"], x["hourly"]["snowfall"]
        except Exception as e:
            failed.append(f"{name}: {type(e).__name__} {(raw or b'')[:120]!r}"); out[name] = {}; continue
        idx = {v: i for i, v in enumerate(t)}
        m, d = {}, d0
        while d <= d1:
            i = idx.get(f"{d.isoformat()}T06:00")
            if i is not None and i >= 48:
                w = [v for v in sf[i - 48:i] if v is not None]
                m[d] = sum(w) if len(w) >= 40 else None
            d += dt.timedelta(days=1)
        out[name] = m
    if failed:
        print(f"model snowfall missing for {len(failed)} peaks {d0}..{d1}: " + "; ".join(failed[:5]), flush=True)
    return out


def main():
    pairs = []   # (peak, day, model cm, depth rise mm)
    for d0, d1 in PERIODS:
        ms = model_snow(d0, d1)
        depth, d = {}, d0 - dt.timedelta(days=2)
        while d <= d1:
            depth[d] = snodas_depths(d)
            print(d, "ok" if depth[d] else "missing", flush=True)
            d += dt.timedelta(days=1)
        d = d0
        while d <= d1:
            a, b = depth.get(d), depth.get(d - dt.timedelta(days=2))
            if a and b:
                for name, _, _ in PEAKS:
                    m = ms[name].get(d)
                    if m is not None and a.get(name) is not None and b.get(name) is not None:
                        pairs.append((name, d.isoformat(), m, a[name] - b[name]))
            d += dt.timedelta(days=1)
    n = len(pairs); ev = sum(1 for p in pairs if p[3] >= RISE_MM)
    lines = [f"Fresh snow on {len(PEAKS)} peaks: model snowfall (48 h, Open-Meteo archived forecasts) vs SNODAS depth rise >= {RISE_MM / 10:.0f} cm in 48 h",
             f"periods: {', '.join(f'{a}..{b}' for a, b in PERIODS)}; peak-days {n}; SNODAS fresh-snow days {ev} ({ev / max(1, n):.0%})", ""]
    out = {"gen": dt.datetime.utcnow().isoformat() + "Z", "n": n, "events": ev, "rise_mm": RISE_MM, "thresholds": {}}
    for th in (1, 3, 5, 10):
        h = sum(1 for p in pairs if p[2] >= th and p[3] >= RISE_MM); fa = sum(1 for p in pairs if p[2] >= th and p[3] < RISE_MM)
        mi = sum(1 for p in pairs if p[2] < th and p[3] >= RISE_MM)
        r = {"hits": h, "false_alarms": fa, "misses": mi, "hit_rate": round(h / max(1, h + mi), 3), "far": round(fa / max(1, h + fa), 3),
             "csi": round(h / max(1, h + fa + mi), 3), "precision": round(h / max(1, h + fa), 3)}
        out["thresholds"][th] = r
        lines.append(f">= {th} cm{' (app)' if th == 3 else ''}: hit rate {r['hit_rate']}, precision {r['precision']} (false alarms {r['far']}), CSI {r['csi']}  [{h} hits, {fa} false, {mi} missed]")
    by = {}
    for p in pairs:
        b = by.setdefault(p[0], [0, 0, 0]); b[0] += p[2] >= 3 and p[3] >= RISE_MM; b[1] += p[2] >= 3; b[2] += p[3] >= RISE_MM
    lines += ["", "by peak (app rule): hits / rule fired / SNODAS events"] + [f"  {k}: {v[0]} / {v[1]} / {v[2]}" for k, v in by.items()]
    out["by_peak"] = by
    (OUT / "snowtruth.txt").write_text("\n".join(lines) + "\n")
    (OUT / "snowtruth.json").write_text(json.dumps(out, indent=1))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
