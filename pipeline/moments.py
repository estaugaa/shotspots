"""Moments engine (roadmap 4.1): for every 1-degree tile with researched spots, the coming week's unique moments, each
with a chance, a confidence and the source that will grade it. MODELED. Daily (scheduler).

Kinds (first set):
  align    the sun or moon rising or setting behind a named peak that forms the skyline from a researched spot. Geometry
           from the spot's 10 m terrain horizon (feed/deep, pipeline/deepnat.py) and the peak's summit height; the body
           crosses the horizon profile within 0.6 deg of the peak's azimuth. Moon only when >= 40% lit and the sun is
           below +3 deg. One per peak, body and day (the most photographed spot that sees it).
  aurora   NOAA SWPC 3-day Kp forecast during darkness >= the Kp the tile needs for aurora low on the northern horizon
           on camera, from its geomagnetic latitude (Kp_need = (66 - maglat) / 2.2: about 6.5 around Portland, 5 at 55 deg).
  meteors  a major shower's peak night within the week, with the moon's illumination.
  milkyway the week's best night for the Milky Way core: hours with the core >= 10 deg up, the sun below -18 deg and the
           moon down or under 20% lit (needs >= 1 h).
Chance: the share of clear mornings (sunrise moments) or evenings (the rest) that week at the nearest airport within 80 km
(10-year climatology, feed/climo, pipeline/climonat.py). Confidence: geometry and calendar are certain, so it is the
weather's: high within a day, medium to 3 days, low after (aurora: low past a day, the Kp forecast's own skill).
Grading (grade(), same job): each moment is archived (data/archive/moments/<YYYY-MM>.jsonl.gz) and, once past, checked
against the airport's observed low cloud at that sunrise/sunset (data/archive/skill, pipeline/skill.py; low cloud < 50%
= seen; night moments use the evening report as a proxy) and, for aurora, against SWPC's observed Kp. Hit rates by kind
go to feed/moments/grades.json.
Output: feed/moments/<tile>.json {gen, moments: [...]}, feed/moments/index.json {tile: count}.
"""
import datetime as dt, glob, json, math, os, re
import numpy as np
from .common import FEED, DATA, read_json, write_json, log, iso, utcnow, km, http, soft_fail
from . import archive

OD = FEED / "moments"
DAYS, STEP = 7, 60
PEAK_KM = (2.0, 80.0)
SKYLINE_TOL, AZ_TOL = 0.4, 0.6       # deg: peak top within this of the horizon profile; body within this of the peak's azimuth
R_EFF = 6371.0 / 0.87                # earth radius with standard refraction (km)
SHOWERS = [  # name, peak month, peak day, ZHR
    ("Quadrantids", 1, 3, 110), ("Lyrids", 4, 22, 18), ("Eta Aquariids", 5, 6, 50), ("Southern Delta Aquariids", 7, 30, 25),
    ("Perseids", 8, 12, 100), ("Orionids", 10, 21, 20), ("Leonids", 11, 17, 15), ("Geminids", 12, 14, 150)]
MAG_POLE = (80.8, -72.7)             # geomagnetic north pole (dipole), 2025
SUMMIT = re.compile(r"Summit ([\d,]+) m")


def maglat(lat, lon):
    p, l = math.radians(MAG_POLE[0]), math.radians(MAG_POLE[1])
    a, b = math.radians(lat), math.radians(lon)
    return math.degrees(math.asin(math.sin(a) * math.sin(p) + math.cos(a) * math.cos(p) * math.cos(b - l)))


def kp_need(lat, lon):
    return round((66.0 - maglat(lat, lon)) / 2.2, 1)


def bearing(lat1, lon1, lat2, lon2):
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    return (math.degrees(math.atan2(math.sin(dl) * math.cos(p2), math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl))) + 360) % 360


def peak_angle(obs_m, peak_m, d_km):
    """Apparent elevation angle (deg) of a summit, with earth curvature and standard refraction."""
    drop = d_km * d_km / (2 * R_EFF) * 1000.0
    return math.degrees(math.atan2(peak_m - obs_m - drop, d_km * 1000.0))


def skyline_peaks(card, lat, lon, peaks):
    """Peaks that form the skyline from a spot: [(name, id, az, angle, km)]."""
    hz = card.get("hz"); el = card.get("el")
    if not hz or el is None: return []
    out = []
    for p in peaks:
        d = km(lat, lon, p["lat"], p["lon"])
        if not PEAK_KM[0] <= d <= PEAK_KM[1]: continue
        az = bearing(lat, lon, p["lat"], p["lon"]); a = peak_angle(el + 1.7, p["ele"], d)
        h = hz[int(round(az)) % 360] / 10.0
        if a >= 0.5 and abs(a - h) <= SKYLINE_TOL: out.append((p["name"], p["id"], round(az, 1), round(a, 2), round(d, 1)))
    return out


HOLD = 20   # samples (min): a crossing counts only if the body stays on each side this long, so grazing the skyline
            # (rise/set pairs minutes apart) and brief daytime passes behind a nearby summit are not moments


def crossings(alt, az, hz, hold=HOLD):
    """Indices and kind ('rise'/'set') where a body crosses the terrain horizon and stays across, with the azimuth there."""
    h = np.asarray(hz, dtype=float)[np.round(az).astype(int) % 360] / 10.0
    above = alt > h
    out = []
    for k in np.where(above[1:] != above[:-1])[0]:
        k = int(k) + 1
        if k < hold or k + hold > len(above): continue
        if (above[k - hold:k] == above[k]).any() or (above[k:k + hold] != above[k]).any(): continue   # not steady on both sides
        out.append((k, "rise" if above[k] else "set", float(az[k])))
    return out


def align_events(card, lat, lon, peaks, G, mask_moon):
    """Sun/moon rising or setting behind a skyline peak from this spot, over the sampled week."""
    sky = skyline_peaks(card, lat, lon, peaks)
    if not sky: return []
    from . import ephem
    out = []
    for body in ("sun", "moon"):
        alt, az = ephem.altaz(*G[body][:2], G["gast"], lat, lon, G[body][2] if body == "moon" else None)
        alt = ephem.refract(alt)
        for k, ev, a in crossings(alt, az, card["hz"]):
            if body == "moon" and not mask_moon[k]: continue
            near = [(abs((a - paz + 180) % 360 - 180), name, pid, paz, pang, d) for name, pid, paz, pang, d in sky]
            near = [x for x in near if x[0] <= AZ_TOL]
            if near:   # several named points on one ridge line: the one the body is closest to
                off, name, pid, paz, pang, d = min(near)
                if True:
                    out.append({"off": round(off, 2), "body": body, "ev": ev, "u": int(G["u"][k]), "peak": name, "peak_id": pid, "az": round(a, 1), "peak_az": paz,
                                "angle": pang, "km": d, "illum": round(float(G["illum"][k]) * 100) if body == "moon" else None})
    return out


def _climo_index():
    idx = {}
    for f in glob.glob(str(FEED / "climo" / "*_*.json")):
        j = read_json(f, {}) or {}
        for sid, v in (j.get("stations") or {}).items(): idx[sid] = v
    return idx


def clear_chance(st, lat, lon, when, ev):
    """% clear at the nearest station within 80 km for that week (+-1 week pooled), 'r' sunrise or 's' sunset; None if unknown."""
    best, bd = None, 80.0
    for sid, v in st.items():
        d = km(lat, lon, v["lat"], v["lon"])
        if d < bd: best, bd = (sid, v), d
    if not best: return None, None
    v = best[1]; wk = min(51, (when.timetuple().tm_yday - 1) // 7); n = c = 0
    for w in (wk - 1, wk, wk + 1):
        i = ((w + 52) % 52) * 5; row = (v.get(ev) or [])[i:i + 5]
        if len(row) == 5: n += row[0]; c += row[1]
    return (round(c / n * 100) if n >= 20 else None), best[0]


def conf_for(lead_h, kind):
    if kind == "aurora": return "medium" if lead_h <= 24 else "low"
    return "high" if lead_h <= 24 else "medium" if lead_h <= 72 else "low"


def kp_forecast():
    """[(unix minute, kp, 'observed'|'estimated'|'predicted')] from SWPC; also kept in data/moments/kp.json for grading."""
    from .alerts import swpc
    rows = swpc().get("forecast") or []
    p = DATA / "moments" / "kp.json"; seen = read_json(p, {}) or {}
    for m, kp, kind in rows:
        if kind == "observed": seen[str(m)] = kp
    if seen:
        p.parent.mkdir(parents=True, exist_ok=True)
        cut = int(utcnow().timestamp() // 60) - 120 * 1440
        p.write_text(json.dumps({k: v for k, v in seen.items() if int(k) >= cut}, separators=(",", ":")))
    return rows


def _peaks_near(k, seed_cache):
    la, lo = map(int, k.split("_")); out = []
    for dla in (-1, 0, 1):
        for dlo in (-1, 0, 1):
            kk = f"{la + dla}_{lo + dlo}"
            if kk not in seed_cache: seed_cache[kk] = (read_json(FEED / "seed" / f"{kk}.json", {}) or {}).get("spots", [])
            for s in seed_cache[kk]:
                if s.get("kind") != "peak": continue
                m = SUMMIT.search(s.get("tip") or "")
                if m: out.append({"id": s["id"], "name": s["name"], "lat": s["lat"], "lon": s["lon"], "ele": float(m.group(1).replace(",", ""))})
    return out


def run():
    from . import ephem
    OD.mkdir(parents=True, exist_ok=True)
    now = utcnow(); t0 = int(now.timestamp() // 3600 * 3600); t1 = t0 + DAYS * 86400
    u, t = ephem.times_utc(t0, t1, STEP)
    G = {"u": u, "gast": ephem.gast_deg(t), "sun": ephem.radec("sun", t), "moon": ephem.radec("moon", t), "mwcore": ephem.radec("mwcore", t),
         "illum": np.asarray(ephem.moon_illum(t))}
    try: kp = kp_forecast()
    except Exception as e: soft_fail("moments: SWPC Kp", e); kp = []
    climo = _climo_index(); photos = (read_json(FEED / "spotphotos.json", {}) or {}).get("spots", {})
    seed_cache, tiles, archive_rows = {}, {}, []
    month = now.strftime("%Y-%m")
    for k in read_json(FEED / "deep" / "index.json", []) or []:
        cards = (read_json(FEED / "deep" / f"{k}.json", {}) or {}).get("spots") or {}
        seeds = {s["id"]: s for s in (seed_cache.setdefault(k, (read_json(FEED / "seed" / f"{k}.json", {}) or {}).get("spots", [])))}
        la, lo = map(int, k.split("_")); clat, clon = la + 0.5, lo + 0.5
        peaks = _peaks_near(k, seed_cache)
        sun_alt_c, _ = ephem.altaz(*G["sun"][:2], G["gast"], clat, clon)
        moon_ok = (G["illum"] >= 0.4) & (sun_alt_c < 3)
        moments = []
        # alignments: one per peak, body and rise/set in the week: the day the body is closest to the summit's azimuth,
        # from the most photographed spot that sees it (near the solstices the sun sits at one azimuth for days)
        best = {}
        for sid, c in cards.items():
            s = seeds.get(sid)
            if not s or not peaks: continue
            for e in align_events(c, s["lat"], s["lon"], peaks, G, moon_ok):
                day = dt.datetime.fromtimestamp(e["u"], dt.timezone.utc).strftime("%Y-%m-%d")
                key = (e["peak_id"], e["body"], e["ev"]); w = (photos.get(sid) or [0])[0]
                rank = (round(e["off"] / 0.2), -w)   # azimuth first (0.2 deg steps), then photographers
                if key not in best or rank < best[key][0]: best[key] = (rank, dict(e, spot=sid, spot_name=s["name"], lat=s["lat"], lon=s["lon"]))
        for _, e in best.values():
            when = dt.datetime.fromtimestamp(e["u"], dt.timezone.utc); morning = (when.hour + when.minute / 60 + e["lon"] / 15) % 24 < 12   # local solar time
            ch, st = clear_chance(climo, e["lat"], e["lon"], when, "r" if morning else "s")
            body = "Sun" if e["body"] == "sun" else f"Moon ({e['illum']}% lit)"
            moments.append({"kind": "align", "t": iso(when), "spot": e["spot"], "title": f"{body} {'rises' if e['ev'] == 'rise' else 'sets'} behind {e['peak']}",
                            "detail": f"from {e['spot_name']}: {e['peak']} {e['km']} km away at {e['peak_az']} deg, {e['angle']} deg up; the {e['body']} crosses the skyline at {e['az']} deg",
                            "chance": ch, "station": st, "grade": "airport low cloud at sunrise/sunset (" + ("morning" if morning else "evening") + ")", "ev": "r" if morning else "s"})
        # aurora: forecast Kp in darkness at the tile centre
        need = kp_need(clat, clon)
        if need <= 9:
            nights = {}
            for m, v, kind in kp:
                if kind == "observed" or m * 60 < t0: continue
                i = int((m * 60 - t0) // STEP)
                if 0 <= i < len(u) and sun_alt_c[i] < -12 and v >= need:
                    day = dt.datetime.fromtimestamp(m * 60 - 12 * 3600, dt.timezone.utc).strftime("%Y-%m-%d")
                    if v > nights.get(day, (0, 0))[0]: nights[day] = (v, m)
            for day, (v, m) in nights.items():
                when = dt.datetime.fromtimestamp(m * 60, dt.timezone.utc); ch, st = clear_chance(climo, clat, clon, when, "s")
                moments.append({"kind": "aurora", "t": iso(when), "spot": None, "title": f"Aurora possible low in the north (Kp {v:g} forecast)",
                                "detail": f"this area needs about Kp {need:g} for aurora on camera low on the northern horizon", "kp": v, "need": need,
                                "chance": ch, "station": st, "grade": "SWPC observed Kp and the airport's evening low cloud", "ev": "s"})
        # meteor showers: peak night in the window
        for name, mo, d, zhr in SHOWERS:
            for yr in (now.year, now.year + 1):
                pk = dt.datetime(yr, mo, d, 9, tzinfo=dt.timezone.utc)   # ~2 AM Pacific, ~4-5 AM Eastern on the peak morning
                if t0 <= pk.timestamp() < t1:
                    i = int((pk.timestamp() - t0) // STEP); il = round(float(G["illum"][i]) * 100)
                    ch, st = clear_chance(climo, clat, clon, pk, "s")
                    moments.append({"kind": "meteors", "t": iso(pk), "spot": None, "title": f"{name} meteor shower peak (up to ~{zhr}/h in a dark sky)",
                                    "detail": f"moon {il}% lit" + ("; moonlight washes out the fainter ones" if il >= 50 else ""), "chance": ch, "station": st,
                                    "grade": "the airport's evening low cloud (proxy for the night)", "ev": "s"})
        # Milky Way core: best night of the week at the tile centre
        ca, _ = ephem.altaz(*G["mwcore"][:2], G["gast"], clat, clon)
        ma, _ = ephem.altaz(*G["moon"][:2], G["gast"], clat, clon, G["moon"][2])
        good = (ca >= 10) & (sun_alt_c < -18) & ((ma < 0) | (G["illum"] < 0.2))
        if good.any():
            days = (u - 12 * 3600) // 86400; bestd = None
            for dd in np.unique(days[good]):
                h = float(good[days == dd].sum()) * STEP / 3600
                if h >= 1 and (bestd is None or h > bestd[1]): bestd = (dd, h)
            if bestd:
                i = int(np.where(good & (days == bestd[0]))[0][0]); when = dt.datetime.fromtimestamp(int(u[i]), dt.timezone.utc)
                ch, st = clear_chance(climo, clat, clon, when, "s")
                moments.append({"kind": "milkyway", "t": iso(when), "spot": None, "title": f"Milky Way core: {bestd[1]:.1f} h of dark sky with the core up",
                                "detail": "core 10 deg or more above the horizon, sun below -18 deg, no bright moon", "chance": ch, "station": st,
                                "grade": "the airport's evening low cloud (proxy for the night)", "ev": "s"})
        for m in moments:
            lead = (dt.datetime.fromisoformat(m["t"].replace("Z", "+00:00")) - now).total_seconds() / 3600
            m["conf"] = conf_for(lead, m["kind"])
        moments.sort(key=lambda m: m["t"])
        if moments:
            tiles[k] = moments
            archive_rows += [dict(m, tile=k, made=iso(now)) for m in moments]
    for f in glob.glob(str(OD / "*_*.json")):
        if os.path.basename(f)[:-5] not in tiles: os.remove(f)
    for k, ms in tiles.items(): write_json(f"moments/{k}.json", {"gen": iso(now), "moments": ms})
    write_json("moments/index.json", {k: len(v) for k, v in sorted(tiles.items())})
    archive.append_jsonl("moments", archive_rows, month)
    g = grade()
    by = {}
    for ms in tiles.values():
        for m in ms: by[m["kind"]] = by.get(m["kind"], 0) + 1
    return f"{sum(by.values())} moments in {len(tiles)} tiles ({', '.join(f'{k} {v}' for k, v in sorted(by.items()))}); graded: {g}"


def _skill_rows(since):
    rows = {}
    for r in archive.read("skill", since=since):
        if r.get("model") != "best_match": continue
        rows.setdefault((r["date"], r["kind"]), []).append((float(r["lat"]), float(r["lon"]), archive.num(r.get("o_low"))))
    return rows


def grade(days=45):
    """Grade archived moments that are 1-45 days past (each once, the latest prediction made for it)."""
    now = utcnow(); since = (now - dt.timedelta(days=days)).strftime("%Y-%m")
    recs = archive.read_jsonl("moments", since=since)
    last = {}
    for r in recs:   # the same moment is predicted daily until it happens: keep the last prediction
        key = (r["tile"], r["kind"], r["t"], r.get("spot"), r["title"].split(" (")[0])
        if key not in last or r["made"] > last[key]["made"]: last[key] = r
    sky = _skill_rows((now - dt.timedelta(days=days + 1)).strftime("%Y-%m"))
    kps = {int(k): v for k, v in (read_json(DATA / "moments" / "kp.json", {}) or {}).items()}
    out = {}
    for r in last.values():
        t = dt.datetime.fromisoformat(r["t"].replace("Z", "+00:00"))
        if not (now - dt.timedelta(days=days) <= t <= now - dt.timedelta(hours=12)): continue
        o = out.setdefault(r["kind"], {"n": 0, "graded": 0, "seen": 0, "chance_sum": 0, "chance_n": 0})
        o["n"] += 1
        la, lo = map(int, r["tile"].split("_"))
        lat, lon = (r.get("lat"), r.get("lon")) if r.get("lat") else (la + 0.5, lo + 0.5)
        local = t - dt.timedelta(hours=8 if lon < -110 else 6)
        date = (local if r.get("ev") == "r" else local - dt.timedelta(hours=6)).strftime("%Y-%m-%d")   # a night moment after midnight: the evening before
        cand = [(km(lat, lon, a, b), low) for a, b, low in sky.get((date, "sunrise" if r.get("ev") == "r" else "sunset"), []) if low is not None]
        cand = [c for c in cand if c[0] <= 60]
        if not cand: continue
        low = min(cand)[1]; clear = low < 50
        if r["kind"] == "aurora":
            m0 = int(t.timestamp() // 60); obs = [v for m, v in kps.items() if abs(m - m0) <= 360]
            if not obs: continue
            hit = clear and max(obs) >= r.get("need", 9)
        else:
            hit = clear
        o["graded"] += 1; o["seen"] += 1 if hit else 0
        if r.get("chance") is not None: o["chance_sum"] += r["chance"]; o["chance_n"] += 1
    res = {k: {"predicted": v["n"], "graded": v["graded"], "hit_pct": round(v["seen"] / v["graded"] * 100) if v["graded"] else None,
               "mean_chance": round(v["chance_sum"] / v["chance_n"]) if v["chance_n"] else None} for k, v in out.items()}
    write_json("moments/grades.json", {"gen": iso(now), "days": days, "kinds": res,
                                       "note": "hit = the sky was clear at the nearest airport (low cloud under 50%) at that sunrise/sunset, or the evening's for night moments; aurora also needs SWPC's observed Kp at or above the area's need. MEASURED against MODELED."})
    return ", ".join(f"{k} {v['graded']}/{v['predicted']}" for k, v in sorted(res.items())) or "nothing past yet"
