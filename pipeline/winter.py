"""Winter moments for the moments engine (roadmap 4.1): above-the-fog sunrises and fresh snow then clearing.

Above the fog ('fog'): an airport in a LIVE region of the fog model (feed/fognat.json, pipeline/fognat.py: shown only where
it beats climatology and the visibility rule) whose next-dawn fog chance is at or above that region's yes/no threshold,
and a researched summit or viewpoint within FOG_KM that stands at least FOG_TOP_M above the airport (terrain height from
its horizon card, the airport's from Open-Meteo's elevation API). Valley and radiation fog is usually a few hundred
metres deep: FOG_TOP_M is an ESTIMATE of its top, not a measurement. Kept only if mid and high cloud stay under
CLOUD_MAX % at the spot at sunrise (moments.cloud_check, mode 'above'). Graded: did the airport report fog at that dawn
(the fog model's own log, data/fognat/log.csv.gz). The fog's top and the sky above it are not graded.

Fresh snow then clearing ('snow'): a summit (1,800 m or higher) on the skyline of a researched spot where Open-Meteo's
snowfall at the summit's height adds up to SNOW_CM+ over the 48 h before a sunrise or sunset in the next 3 days, the snow
has stopped (under 0.2 cm in the 6 h before) and summit cloud is under CLEAR_MAX %. The 3 cm / 48 h rule is the app's
(app/extras.js freshSnowOn), checked against SNODAS: catches 83% of fresh-snow days, 69% of calls confirmed (Dec 1).
Graded: SNODAS snow depth at the summit rose 3+ cm over those 48 h (MEASURED, 1 km, lower 48), and the sky at the nearest
airport as for alignments (moments.grade).
"""
import csv, datetime as dt, gzip, io, json, math, statistics, tarfile, time
from .common import http, read_json, soft_fail, km, iso, FEED, DATA

FOG_KM, FOG_TOP_M = 30.0, 300
SNOW_MIN_ELE, SNOW_CM, SNOW_STOP_CM, CLEAR_MAX, SNOW_H = 1800, 3.0, 0.2, 30, 72
SNOW_PER_TILE = 2   # per tile and sunrise/sunset: the most photographed spot's highest summits (Dec 11: 115 rows from 6 Rockies/Cascades tiles uncapped)
RISE_MM = 30
FOG_KINDS = {"peak", "viewpoint"}
OM = "https://api.open-meteo.com/v1/forecast"
STELEV = DATA / "moments" / "stelev.json"
SNODAS_CACHE = DATA / "moments" / "snodas.json"
FOG_LOG = DATA / "fognat" / "log.csv.gz"
SNODAS_MAX_DAYS = 12      # SNODAS tars fetched per run (the rest wait for the next run)


def _save(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(obj, separators=(",", ":")))


def station_elev(stations):
    """{sid: m} from Open-Meteo's elevation API (90 m DEM), cached."""
    c = read_json(STELEV, {}) or {}
    need = [(s, v) for s, v in stations.items() if s not in c]
    for i in range(0, len(need), 100):
        ch = need[i:i + 100]
        try:
            j = http("https://api.open-meteo.com/v1/elevation", params={"latitude": ",".join(f"{v[0]:.4f}" for _, v in ch),
                                                                         "longitude": ",".join(f"{v[1]:.4f}" for _, v in ch)}, timeout=60).json()
            for (s, _), e in zip(ch, j.get("elevation", [])):
                if e is not None: c[s] = round(e)
        except Exception as e:
            soft_fail("winter: station elevations", e)
    if need: _save(STELEV, c)
    return c


def _fog_spots(tiles):
    """{tile: [(id, name, lat, lon, el)]}: researched summits and viewpoints with a horizon card (its terrain height)."""
    out = {}
    for k in tiles:
        cards = (read_json(FEED / "deep" / f"{k}.json", {}) or {}).get("spots") or {}
        if not cards: continue
        for s in (read_json(FEED / "seed" / f"{k}.json", {}) or {}).get("spots", []):
            c = cards.get(s["id"])
            if c and c.get("el") is not None and s.get("kind") in FOG_KINDS: out.setdefault(k, []).append((s["id"], s["name"], s["lat"], s["lon"], c["el"]))
    return out


def fog_moments(photos, now):
    """Returns ({tile: [moment]}, summary), one per foggy airport (its best vantage), dawns still ahead."""
    fj = read_json(FEED / "fognat.json", {}) or {}
    regions = fj.get("regions") or {}
    sts = {s: v for s, v in (fj.get("stations") or {}).items()
           if (regions.get(v[4]) or {}).get("status") == "live" and v[2] is not None and v[2] >= (regions[v[4]].get("thr") or 1)}
    sts = {s: v for s, v in sts.items() if v[3] and v[3] > iso(now)}
    if not sts: return {}, "fog: no airport over its region's threshold in a live region"
    elev = station_elev(sts)
    fog_spots = _fog_spots({f"{math.floor(v[0]) + a}_{math.floor(v[1]) + b}" for v in sts.values() for a in (-1, 0, 1) for b in (-1, 0, 1)})
    out, n = {}, 0
    for sid, (lat, lon, p, sr, reg) in sts.items():
        if sid not in elev: continue
        best = None
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                for sp in fog_spots.get(f"{math.floor(lat) + a}_{math.floor(lon) + b}", []):
                    i, name, la, lo, el = sp
                    d = km(lat, lon, la, lo)
                    if d > FOG_KM or el < elev[sid] + FOG_TOP_M: continue
                    rank = ((photos.get(i) or [0])[0], el)
                    if best is None or rank > best[0]: best = (rank, sp, d)
        if not best: continue
        i, name, la, lo, el = best[1]
        out.setdefault(f"{math.floor(la)}_{math.floor(lo)}", []).append({
            "kind": "fog", "t": sr, "spot": i, "title": f"Above-the-fog sunrise possible from {name} (fog chance {round(p * 100)}% at {sid})",
            "detail": f"{name} is {el - elev[sid]} m above {sid} ({round(best[2])} km); fog chance from the fog model, live in the {reg}; fog tops are usually under {FOG_TOP_M} m (ESTIMATED)",
            "chance": None, "station": sid, "dawn": sr[:10], "fog_p": round(p, 3), "lat": la, "lon": lo, "ev": "r",
            "grade": f"fog reported at {sid} at that dawn (the fog's top and the sky above it are not graded)", "_cc": "above"})
        n += 1
    return out, f"fog {n} of {len(sts)} foggy airports have a vantage {FOG_TOP_M} m above"


def _sun_alt(lat, lon, t):
    from .momsat import sun_alt
    return sun_alt(lat, lon, t)


def sun_events(lat, lon, t0, hours):
    """[(datetime, 'r'|'s')] sunrise/sunset times (to the minute) between t0 and t0 + hours."""
    out, prev = [], None
    for h in range(hours + 1):
        t = t0 + dt.timedelta(hours=h); a = _sun_alt(lat, lon, t)
        if prev is not None and (prev[1] < -0.833) != (a < -0.833):
            f = (-0.833 - prev[1]) / (a - prev[1])
            out.append((prev[0] + dt.timedelta(minutes=round(60 * f)), "r" if a > prev[1] else "s"))
        prev = (t, a)
    return out


def snow_moments(cands, now, climo, clear_chance):
    """cands: {peak id: (peak dict, spot id, spot name, spot lat, spot lon[, photographers])}. Returns ({tile: [moment]}, summary)."""
    items = list(cands.values()); out, n = {}, 0
    t0 = now.replace(minute=0, second=0, microsecond=0)
    for i in range(0, len(items), 50):
        ch = items[i:i + 50]
        try:
            j = http(OM, params={"latitude": ",".join(f"{c[0]['lat']:.4f}" for c in ch), "longitude": ",".join(f"{c[0]['lon']:.4f}" for c in ch),
                                 "elevation": ",".join(str(round(c[0]["ele"])) for c in ch), "hourly": "snowfall,cloud_cover",
                                 "past_days": 2, "forecast_days": 4, "timezone": "UTC"}, timeout=90).json()
        except Exception as e:
            soft_fail("winter: summit snow forecast", e); continue
        for (pk, sid, sname, sla, slo, *w), loc in zip(ch, j if isinstance(j, list) else [j]):
            h = loc.get("hourly") or {}
            idx = {t[:13]: k for k, t in enumerate(h.get("time", []))}
            sf, cc = h.get("snowfall") or [], h.get("cloud_cover") or []
            for when, ev in sun_events(pk["lat"], pk["lon"], t0, SNOW_H):
                k = idx.get(when.strftime("%Y-%m-%dT%H"))
                if k is None or k < 48: continue
                snow = sum(v or 0 for v in sf[k - 48:k]); recent = sum(v or 0 for v in sf[k - 6:k])
                c = cc[k] if k < len(cc) else None
                if snow < SNOW_CM or recent >= SNOW_STOP_CM or c is None or c >= CLEAR_MAX: continue
                ch_, st = clear_chance(climo, sla, slo, when, ev)
                out.setdefault(f"{math.floor(sla)}_{math.floor(slo)}", []).append({
                    "kind": "snow", "t": iso(when), "spot": sid, "title": f"Fresh snow on {pk['name']}, then clear ({snow:.0f} cm in 48 h)",
                    "detail": f"from {sname}: {'sunrise' if ev == 'r' else 'sunset'} with {c}% cloud forecast at the summit, the snow stopped by then (modeled; this snow rule was confirmed by SNODAS 69% of the time)",
                    "chance": ch_, "station": st, "peak": pk["name"], "plat": pk["lat"], "plon": pk["lon"], "snow_cm": round(snow, 1), "cloud": c,
                    "lat": sla, "lon": slo, "ev": ev, "grade": "SNODAS depth at the summit up 3+ cm over those 48 h, and the airport sky at that sunrise/sunset",
                    "_rank": ((w or [0])[0], pk["ele"])})
                n += 1
                break   # the first clear light after the snow
    for k, ms in out.items():   # at most SNOW_PER_TILE per tile and event
        groups = {}
        for m in ms: groups.setdefault((m["t"][:13], m["ev"]), []).append(m)
        out[k] = [m for g in groups.values() for m in sorted(g, key=lambda m: m["_rank"], reverse=True)[:SNOW_PER_TILE]]
        for m in out[k]: m.pop("_rank")
    return out, f"snow {sum(len(v) for v in out.values())} kept of {n} on {len(items)} high summits"


# ---- grading ----

def fog_grader():
    """r -> True (fog reported at the airport that dawn) / False / reason."""
    rows = {}
    try:
        with gzip.open(FOG_LOG, "rt") as f:
            for x in csv.DictReader(f):
                if x.get("y") not in ("", None): rows[(x["st"], x["dawn"])] = float(x["y"]) >= 0.5
    except FileNotFoundError: pass
    except Exception as e: soft_fail("winter: fog log", e)

    def g(r):
        y = rows.get((r.get("station"), r.get("dawn")))
        return "no fog report scored yet" if y is None else y
    return g


def snodas_depths(day, pts):
    """{key: median depth mm of the 3x3 cells} for [(key, lat, lon)] from NOAA SNODAS (masked, lower 48) that day; None if
    the day's file can't be read. Same reading as tools/snowtruth.py."""
    raw = http(f"https://noaadata.apps.nsidc.org/NOAA/G02158/masked/{day:%Y}/{day:%m_%b}/SNODAS_{day:%Y%m%d}.tar", timeout=180, tries=2).content
    try: tf = tarfile.open(fileobj=io.BytesIO(raw))
    except Exception: return None
    names = tf.getnames()
    dat = next((n for n in names if "ssmv11036" in n and n.endswith(".dat.gz")), None)
    hdr = next((n for n in names if "ssmv11036" in n and (n.endswith(".txt.gz") or n.endswith(".Hdr.gz"))), None)
    if not dat: return None
    meta = {}
    if hdr:
        for line in gzip.decompress(tf.extractfile(hdr).read()).decode("latin-1").splitlines():
            if ":" in line: k, v = line.split(":", 1); meta[k.strip().lower()] = v.strip()
    ncol = int(meta.get("number of columns", 6935)); nrow = int(meta.get("number of rows", 3351))
    x0 = float(meta.get("minimum x-axis coordinate", -124.733749999999)); y1 = float(meta.get("maximum y-axis coordinate", 52.874583333332))
    res = float(meta.get("x-axis resolution", 0.00833333333333)); nod = float(meta.get("no data value", -9999))
    buf = gzip.decompress(tf.extractfile(dat).read()); out = {}
    for key, lat, lon in pts:
        c, r = int((lon - x0) / res), int((y1 - lat) / res); vals = []
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                rr, cc = r + dr, c + dc
                if 0 <= rr < nrow and 0 <= cc < ncol:
                    o = 2 * (rr * ncol + cc); v = int.from_bytes(buf[o:o + 2], "big", signed=True)
                    if v != nod and v < 32000: vals.append(v)
        out[key] = statistics.median(vals) if vals else None
    return out


def snow_grader(recs, now):
    """Fetch the SNODAS days the snow moments need (cached per summit and day) and return r -> True / False / reason."""
    cache = read_json(SNODAS_CACHE, {}) or {}
    need = {}
    for r in recs:
        if r.get("kind") != "snow" or r.get("plat") is None: continue
        d = (dt.datetime.fromisoformat(r["t"].replace("Z", "+00:00")) + dt.timedelta(hours=r["plon"] / 15)).date()
        if (now.date() - d).days < 2: continue   # SNODAS posts a day or so late
        for day in (d, d - dt.timedelta(days=2)):
            pk = f"{r['plat']:.3f},{r['plon']:.3f}"
            if f"{pk}|{day}" not in cache: need.setdefault(day, set()).add((pk, r["plat"], r["plon"]))
    fetched = 0
    for day in sorted(need)[:SNODAS_MAX_DAYS]:
        try: dep = snodas_depths(day, [(k, la, lo) for k, la, lo in need[day]]); fetched += 1
        except Exception as e: soft_fail("winter: SNODAS", e); continue
        for k, _, _ in need[day]: cache[f"{k}|{day}"] = None if dep is None else dep.get(k)
    if need: _save(SNODAS_CACHE, {k: v for k, v in cache.items() if k.split("|")[1] >= str(now.date() - dt.timedelta(days=60))})

    def g(r):
        d = (dt.datetime.fromisoformat(r["t"].replace("Z", "+00:00")) + dt.timedelta(hours=r["plon"] / 15)).date()
        pk = f"{r['plat']:.3f},{r['plon']:.3f}"
        a, b = cache.get(f"{pk}|{d}"), cache.get(f"{pk}|{d - dt.timedelta(days=2)}")
        if a is None or b is None: return "no SNODAS depth (outside the lower 48, glacier, or not fetched yet)"
        return a - b >= RISE_MM
    return g


def fog_publish():
    """Called at the end of the fog job (after ~03 UTC, when the next dawn's chances are new): replace the fog moments in
    feed/moments/<tile>.json, keep every other kind, and archive the calls for grading."""
    from . import moments as M, archive
    from .common import utcnow, write_json
    now = utcnow(); photos = (read_json(FEED / "spotphotos.json", {}) or {}).get("spots", {})
    new, msg = fog_moments(photos, now)
    for ms in new.values():
        for m in ms:
            lead = (dt.datetime.fromisoformat(m["t"].replace("Z", "+00:00")) - now).total_seconds() / 3600
            m["conf"] = M.conf_for(lead, "fog"); m["rv"] = M.RULES_V
    M.cloud_check(new); new = {k: v for k, v in new.items() if v}
    idx = read_json(FEED / "moments" / "index.json", {}) or {}
    for k in set(idx) | set(new):
        old = [m for m in ((read_json(FEED / "moments" / f"{k}.json", {}) or {}).get("moments") or []) if m.get("kind") != "fog"] if k in idx else []
        ms = sorted(old + new.get(k, []), key=lambda m: m["t"])
        if ms: write_json(f"moments/{k}.json", {"gen": iso(now), "moments": ms}); idx[k] = len(ms)
        elif k in idx: (FEED / "moments" / f"{k}.json").unlink(missing_ok=True); idx.pop(k)
    write_json("moments/index.json", dict(sorted(idx.items())))
    archive.append_jsonl("moments", [dict(m, tile=k, made=iso(now)) for k, ms in new.items() for m in ms], now.strftime("%Y-%m"))
    return f"{msg}; {sum(len(v) for v in new.values())} kept after the cloud check"
