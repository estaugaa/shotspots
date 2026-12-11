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
from . import archive, gatherings, winter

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
    snow_c = {}   # high summit id -> (peak, spot id, spot name, lat, lon): the most photographed spot with it on the skyline
    month = now.strftime("%Y-%m")
    for k in read_json(FEED / "deep" / "index.json", []) or []:
        cards = (read_json(FEED / "deep" / f"{k}.json", {}) or {}).get("spots") or {}
        seeds = {s["id"]: s for s in (seed_cache.setdefault(k, (read_json(FEED / "seed" / f"{k}.json", {}) or {}).get("spots", [])))}
        la, lo = map(int, k.split("_")); clat, clon = la + 0.5, lo + 0.5
        peaks = _peaks_near(k, seed_cache)
        high = [p for p in peaks if p["ele"] >= winter.SNOW_MIN_ELE]
        if high:
            for sid, c in cards.items():
                s = seeds.get(sid)
                if not s: continue
                w = (photos.get(sid) or [0])[0]
                for _, pid, *_ in skyline_peaks(c, s["lat"], s["lon"], high):
                    if pid not in snow_c or w > snow_c[pid][0]:
                        snow_c[pid] = (w, (next(p for p in high if p["id"] == pid), sid, s["name"], s["lat"], s["lon"]))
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
                            "chance": ch, "station": st, "grade": "airport low cloud at sunrise/sunset (" + ("morning" if morning else "evening") + ")", "ev": "r" if morning else "s",
                            "lat": e["lat"], "lon": e["lon"], "_cc": True})
        # aurora: forecast Kp in darkness at the tile centre, only where a researched spot has a low northern horizon
        # (<= 3 deg from 330 to 30 deg), and kept only if the cloud forecast for that hour is under 70% (cloud_check, below)
        need = kp_need(clat, clon)
        north = sorted(((photos.get(i) or [0])[0], i) for i, c in cards.items() if c.get("hz") and i in seeds
                       and max(c["hz"][a % 360] for a in range(330, 391)) <= 30)
        if need <= 9 and north:
            nights = {}
            for m, v, kind in kp:
                if kind == "observed" or m * 60 < t0: continue
                i = int((m * 60 - t0) // STEP)
                if 0 <= i < len(u) and sun_alt_c[i] < -12 and v >= need + KP_MARGIN:
                    day = dt.datetime.fromtimestamp(m * 60 - 12 * 3600, dt.timezone.utc).strftime("%Y-%m-%d")
                    if v > nights.get(day, (0, 0))[0]: nights[day] = (v, m)
            for day, (v, m) in nights.items():
                when = dt.datetime.fromtimestamp(m * 60, dt.timezone.utc); ch, st = clear_chance(climo, clat, clon, when, "s")
                i = int((m * 60 - t0) // STEP); ma, _ = ephem.altaz(G["moon"][0][i], G["moon"][1][i], G["gast"][i], clat, clon)
                bright = float(G["illum"][i]) >= 0.6 and float(ma) > 5
                sid = north[-1][1]; sp = seeds[sid]
                moments.append({"kind": "aurora", "t": iso(when), "spot": sid, "title": f"Aurora possible low in the north (Kp {v:g} forecast)",
                                "detail": f"from {sp['name']} (open to the north): this area needs about Kp {need:g} for aurora on camera low on the northern horizon"
                                          + ("; a bright moon is up" if bright else ""), "kp": v, "need": need, "lat": sp["lat"], "lon": sp["lon"],
                                "chance": ch, "station": st, "grade": "SWPC observed Kp, and the evening and next-morning airport low cloud", "ev": "n", "_cc": True})
        # meteor showers: peak night in the window
        for name, mo, d, zhr in SHOWERS:
            for yr in (now.year, now.year + 1):
                pk = dt.datetime(yr, mo, d, 9, tzinfo=dt.timezone.utc)   # ~2 AM Pacific, ~4-5 AM Eastern on the peak morning
                if t0 <= pk.timestamp() < t1:
                    i = int((pk.timestamp() - t0) // STEP); il = round(float(G["illum"][i]) * 100)
                    ch, st = clear_chance(climo, clat, clon, pk, "s")
                    moments.append({"kind": "meteors", "t": iso(pk), "spot": None, "title": f"{name} meteor shower peak (up to ~{zhr}/h in a dark sky)",
                                    "detail": f"moon {il}% lit" + ("; moonlight washes out the fainter ones" if il >= 50 else ""), "chance": ch, "station": st,
                                    "grade": "the evening and next-morning airport low cloud (proxy for the night)", "ev": "n", "lat": clat, "lon": clon, "_cc": True})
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
                                "grade": "the evening and next-morning airport low cloud (proxy for the night)", "ev": "n", "lat": clat, "lon": clon, "_cc": True})
        for m in moments:
            lead = (dt.datetime.fromisoformat(m["t"].replace("Z", "+00:00")) - now).total_seconds() / 3600
            m["conf"] = conf_for(lead, m["kind"]); m["rv"] = RULES_V
        moments.sort(key=lambda m: m["t"])
        if moments: tiles[k] = moments
    cloud_check(tiles)
    tiles = {k: v for k, v in tiles.items() if v}
    try:   # fresh snow then clearing on high summits (pipeline/winter.py); its own summit cloud check
        st_, smsg = winter.snow_moments({k: (*v[1], v[0]) for k, v in snow_c.items()}, now, climo, clear_chance)
        for k, ms in st_.items():
            for m in ms:
                lead = (dt.datetime.fromisoformat(m["t"].replace("Z", "+00:00")) - now).total_seconds() / 3600
                m["conf"] = conf_for(lead, "snow"); m["rv"] = RULES_V
            tiles[k] = sorted(tiles.get(k, []) + ms, key=lambda m: m["t"])
    except Exception as e: soft_fail("moments: fresh snow", e); smsg = "snow failed"
    try:   # bird gatherings (pipeline/gatherings.py): eBird counts well above the hotspot's normal; no cloud check, birds don't need a clear sky
        gt, gmsg = gatherings.moments(now)
        for k, ms in gt.items():
            for m in ms: m["rv"] = RULES_V
            tiles[k] = sorted(tiles.get(k, []) + ms, key=lambda m: m["t"])
    except Exception as e: soft_fail("moments: bird gatherings", e); gmsg = "birds failed"
    archive_rows = [dict(m, tile=k, made=iso(now)) for k, ms in tiles.items() for m in ms]
    for f in glob.glob(str(OD / "*_*.json")):
        if os.path.basename(f)[:-5] not in tiles: os.remove(f)
    for k, ms in tiles.items(): write_json(f"moments/{k}.json", {"gen": iso(now), "moments": ms})
    write_json("moments/index.json", {k: len(v) for k, v in sorted(tiles.items())})
    archive.append_jsonl("moments", archive_rows, month)
    g = grade()
    by = {}
    for ms in tiles.values():
        for m in ms: by[m["kind"]] = by.get(m["kind"], 0) + 1
    return f"{sum(by.values())} moments in {len(tiles)} tiles ({', '.join(f'{k} {v}' for k, v in sorted(by.items()))}); graded: {g}; {gmsg}; {smsg}"


CLOUD_MAX = 70   # % total cloud forecast at the hour: at or above it a moment is dropped
KP_MARGIN = 1.0  # forecast Kp must reach the area's need + this: the Kp was reached 16% of the time at margin 0, 66% at 1, ~100% at 2+ (Dec 7, 596 graded)
RULES_V = 3      # rules version stamped on every moment; grades and the app's show/hide use only the current version
                 # (1: Nov 30; 2: Dec 3 aurora north view + cloud; 3: Dec 7 cloud check for every moment, Kp margin)


def cloud_check(tiles):
    """Drop moments (aurora, alignments, meteors, Milky Way: those marked _cc) whose hour has >= CLOUD_MAX % cloud in the
    Open-Meteo forecast (best match, 7 days), in batches of 50; a moment whose forecast can't be read is dropped too.
    Every graded miss so far was cloud: alignments seen 36-41% where the week's climatology is under 40% clear, ~65% above
    (Dec 7, 470 graded); aurora 261 of 409 misses cloud with the Kp reached."""
    import requests, time
    want = [(k, m) for k, ms in tiles.items() for m in ms if m.get("_cc")]
    mode = {id(m): m.pop("_cc") for _, m in want}   # True: total cloud; "above": mid and high only (a spot above the fog)
    checked, beyond = {id(m) for _, m in want}, set()
    if not want: return
    cc = {}
    for i in range(0, len(want), 50):
        chunk = want[i:i + 50]
        p = {"latitude": ",".join(f"{m['lat']:.3f}" for _, m in chunk), "longitude": ",".join(f"{m['lon']:.3f}" for _, m in chunk),
             "hourly": "cloud_cover,cloud_cover_mid,cloud_cover_high", "forecast_days": 8, "timezone": "UTC"}   # 8: the week from a 16 UTC run
        try:
            r = requests.get("https://api.open-meteo.com/v1/forecast", params=p, timeout=60); r.raise_for_status(); j = r.json()
            for (k, m), loc in zip(chunk, j if isinstance(j, list) else [j]):
                h = loc.get("hourly") or {}; hr = m["t"][:13]
                if h.get("time") and hr > h["time"][-1][:13]: beyond.add(id(m))
                for i_, t in enumerate(h.get("time", [])):
                    if t[:13] != hr: continue
                    if mode[id(m)] is True: c = h["cloud_cover"][i_]
                    else:
                        lay = [(h.get(f"cloud_cover_{x}") or [None] * (i_ + 1))[i_] for x in ("mid", "high")]
                        c = None if None in lay else max(lay)
                    if c is not None: cc[id(m)] = c
        except Exception as e:
            soft_fail("moments: cloud forecast", e)
        time.sleep(1)
    for k in tiles:
        keep = []
        for m in tiles[k]:
            if id(m) in beyond: m["detail"] += "; past the cloud forecast's range"   # read, but not that far ahead: kept unchecked
            elif id(m) in checked:
                c = cc.get(id(m))
                if c is None or c >= CLOUD_MAX: continue
                m["cloud"] = c; m["detail"] += f"; {c}% {'mid and high ' if mode[id(m)] == 'above' else ''}cloud forecast then"
            keep.append(m)
        tiles[k] = keep


def _skill_rows(since):
    rows = {}
    for r in archive.read("skill", since=since):
        if r.get("model") != "best_match": continue
        rows.setdefault((r["date"], r["kind"]), []).append((float(r["lat"]), float(r["lon"]), archive.num(r.get("o_low"))))
    return rows


SHOW_MIN_GRADED, SHOW_MIN_HIT = 15, 50   # a kind is shown in the app once this many are graded and at least this % were seen
GRADE_KM = {"align": 60, "snow": 60}                 # nearest airport: sun/moon alignments need the local sky; night moments take 100 km
GRADE_KM_NIGHT = 100


def night_obs(days_back=3):
    """Alaska's airport reports (IEM ASOS, AK_ASOS network) for the last few days -> data/moments/night_obs.json
    {station: [lat, lon, {unix hour: low cloud %}]}, kept 60 days. The nationwide cloud archive (skill.py) is lower-48 and
    sunrise/sunset only, and every aurora call graded so far was in Alaska (Dec 3: 354 calls, nearest report 1,400+ km)."""
    import csv, io, requests
    from .skill import _layers
    p = DATA / "moments" / "night_obs.json"; keep = read_json(p, {}) or {}
    now = utcnow(); sts = now - dt.timedelta(days=days_back)
    q = {"network": "AK_ASOS", "data": "skyc1,skyc2,skyc3,skyc4,skyl1,skyl2,skyl3,skyl4", "tz": "Etc/UTC", "format": "onlycomma", "latlon": "yes",
         "missing": "M", "report_type": "3", "sts": sts.strftime("%Y-%m-%dT%H:%MZ"), "ets": now.strftime("%Y-%m-%dT%H:%MZ")}
    try:
        r = requests.get("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py", params=q, timeout=180,
                         headers={"User-Agent": "ShotSpots/1.0 (github.com/estaugaa/shotspots)"}); r.raise_for_status()
        for row in csv.DictReader(io.StringIO(r.text)):
            L = _layers(row)
            if L is None: continue
            t = dt.datetime.strptime(row["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc)
            st = keep.setdefault(row["station"], [round(float(row["lat"]), 3), round(float(row["lon"]), 3), {}])
            st[2][str(int(t.timestamp() // 3600))] = L[0]
    except Exception as e:
        soft_fail("moments: Alaska airport reports", e)
    cut = int((now - dt.timedelta(days=60)).timestamp() // 3600)
    for v in keep.values(): v[2] = {h: c for h, c in v[2].items() if int(h) >= cut}
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(keep, separators=(",", ":")))
    return keep


def _obs_low_at(obs, t, lat, lon, maxkm=100):
    """Mean low cloud within 90 min of t at the nearest station (within maxkm) that reported then; None if none."""
    h0 = int(t.timestamp() // 3600); best = None
    for la, lo, hrs in obs.values():
        d = km(lat, lon, la, lo)
        if d > maxkm or (best and d >= best[0]): continue
        v = [hrs[str(h)] for h in (h0 - 1, h0, h0 + 1) if str(h) in hrs]
        if v: best = (d, sum(v) / len(v))
    return best[1] if best else None


def _nearest_low(sky, date, kind, lat, lon, maxkm):
    c = [(km(lat, lon, a, b), low) for a, b, low in sky.get((date, kind), []) if low is not None]
    c = [x for x in c if x[0] <= maxkm]
    return min(c)[1] if c else None


def grade(days=45):
    """Grade archived moments that are 1-45 days past (each once, the latest prediction made for it).
    Times are local solar (UTC + longitude/15): a sunrise or sunset moment is checked against that day's report at the
    nearest airport; a night moment (ev 'n') against the evening before and the morning after (seen if their mean low
    cloud is under 50%); aurora also needs SWPC's observed Kp >= the area's need within 6 h. Per kind: predicted, graded,
    hit %, mean forecast chance, why the rest weren't graded, and show (>= SHOW_MIN_GRADED graded, >= SHOW_MIN_HIT % seen)."""
    now = utcnow(); since = (now - dt.timedelta(days=days)).strftime("%Y-%m")
    recs = archive.read_jsonl("moments", since=since)
    last = {}
    for r in recs:   # the same moment is predicted daily until it happens: keep the last prediction
        key = (r["tile"], r["kind"], r["t"], r.get("spot"), r["title"].split(" (")[0])
        if key not in last or r["made"] > last[key]["made"]: last[key] = r
    sky = _skill_rows((now - dt.timedelta(days=days + 1)).strftime("%Y-%m"))
    kps = {int(k): v for k, v in (read_json(DATA / "moments" / "kp.json", {}) or {}).items()}
    try: nobs = night_obs()
    except Exception as e: soft_fail("moments: night reports", e); nobs = {}
    out, old = {}, {}
    gb = gatherings.grader()
    from . import momsat
    satv = momsat.load(); pairs = {"day": [], "night": []}; sat_only = []
    gf = winter.fog_grader()
    try: gs = winter.snow_grader([r for r in last.values() if r["kind"] == "snow"], now)
    except Exception as e: soft_fail("moments: SNODAS grading", e); gs = lambda r: "SNODAS unavailable"
    for r in last.values():
        t = dt.datetime.fromisoformat(r["t"].replace("Z", "+00:00"))
        if not (now - dt.timedelta(days=days) <= t <= now - dt.timedelta(hours=12)): continue
        if r["kind"] == "birds" and t > now - dt.timedelta(days=gatherings.STAY_DAYS + 1): continue
        if r["kind"] == "snow" and t > now - dt.timedelta(days=2): continue   # SNODAS posts a day or so late   # the stay days and a day for late checklists
        o = (out if r.get("rv", 1) == RULES_V else old.setdefault(r.get("rv", 1), {})).setdefault(r["kind"], {"n": 0, "graded": 0, "seen": 0, "chance_sum": 0, "chance_n": 0, "why": {}, "src": {}})
        o["n"] += 1
        la, lo = map(int, r["tile"].split("_"))
        lat, lon = (r["lat"], r["lon"]) if r.get("lat") is not None else (la + 0.5, lo + 0.5)
        if r["kind"] == "birds":   # graded by later eBird reports from the hotspot, not the sky
            hit = gb(r)
            if not isinstance(hit, bool): o["why"][hit] = o["why"].get(hit, 0) + 1; continue
            if not hit: o["why"]["miss: gone"] = o["why"].get("miss: gone", 0) + 1
            o["graded"] += 1; o["seen"] += 1 if hit else 0
            x = o["src"].setdefault("eBird", {"graded": 0, "seen": 0}); x["graded"] += 1; x["seen"] += 1 if hit else 0; continue
        if r["kind"] == "fog":   # valley fog reported at the airport that dawn (the fog model's log)
            hit = gf(r)
            if not isinstance(hit, bool): o["why"][hit] = o["why"].get(hit, 0) + 1; continue
            _count(o, r, hit, "airport fog report", "miss: no fog"); continue
        if r["kind"] == "snow":   # SNODAS first: no fresh snow is a miss whatever the sky did
            sn = gs(r)
            if not isinstance(sn, bool): o["why"][sn] = o["why"].get(sn, 0) + 1; continue
            if not sn: _count(o, r, False, "SNODAS", "miss: no fresh snow (SNODAS)"); continue
        local = t + dt.timedelta(hours=lon / 15)
        if r.get("ev") == "n" or r["kind"] in ("aurora", "meteors", "milkyway"):   # night (older records said "s")
            ev = _nearest_low(sky, (local - dt.timedelta(hours=12)).strftime("%Y-%m-%d"), "sunset", lat, lon, GRADE_KM_NIGHT)
            mo = _nearest_low(sky, (local + dt.timedelta(hours=12)).strftime("%Y-%m-%d"), "sunrise", lat, lon, GRADE_KM_NIGHT)
            lows = [x for x in (ev, mo) if x is not None]
            at = _obs_low_at(nobs, t, lat, lon)
            if at is not None: lows = [at]   # a report at the moment's own hour beats the evening/morning proxy
        else:
            x = _nearest_low(sky, local.strftime("%Y-%m-%d"), "sunrise" if r.get("ev") == "r" else "sunset", lat, lon, GRADE_KM.get(r["kind"], GRADE_KM_NIGHT))
            lows = [x] if x is not None else []
        sv = satv.get(momsat.mkey(r))
        cls = ("day" if momsat.is_day(sv) else "night") if sv else None
        if not lows:
            if sv: sat_only.append((r, o, t, sv["low4"] < 50, cls))   # decided once the agreement is known (below)
            else: o["why"]["no airport report near"] = o["why"].get("no airport report near", 0) + 1
            continue
        clear = sum(lows) / len(lows) < 50
        if sv: pairs[cls].append((clear, sv["low4"] < 50, sv["low2"] < 50))
        _tally(o, r, t, clear, "airport", kps)
    agree = {c: _agreement(p) for c, p in pairs.items()}
    for r, o, t, clear, cls in sat_only:
        if agree[cls]["on"]: _tally(o, r, t, clear, "satellite", kps)
        else:   # published apart (by_source 'satellite, not counted'), never in the kind's hit rate or show flag
            k = f"no airport near; satellite not used at {cls}"; o["why"][k] = o["why"].get(k, 0) + 1
            _tally(o.setdefault("apart", {"graded": 0, "seen": 0, "chance_sum": 0, "chance_n": 0, "why": {}, "src": {}}), r, t, clear, f"satellite at {cls}, not counted", kps)
    gb.save()
    res = {}
    for k, v in out.items():
        hp = round(v["seen"] / v["graded"] * 100) if v["graded"] else None
        res[k] = {"predicted": v["n"], "graded": v["graded"], "hit_pct": hp, "mean_chance": round(v["chance_sum"] / v["chance_n"]) if v["chance_n"] else None,
                  "by_source": {s_: {"graded": x["graded"], "hit_pct": round(x["seen"] / x["graded"] * 100) if x["graded"] else None} for s_, x in sorted({**v["src"], **v.get("apart", {}).get("src", {})}.items())},
                  "why": v["why"], "show": bool(v["graded"] >= SHOW_MIN_GRADED and hp is not None and hp >= SHOW_MIN_HIT)}
    older = {f"v{v}": {k: {"graded": x["graded"], "hit_pct": round(x["seen"] / x["graded"] * 100) if x["graded"] else None} for k, x in ks.items()} for v, ks in sorted(old.items())}
    write_json("moments/grades.json", {"gen": iso(now), "days": days, "rules": RULES_V, "kinds": res, "older_rules": older, "sat_agreement": agree,
                                       "show_rule": f"shown once {SHOW_MIN_GRADED}+ made under the current rules (v{RULES_V}) are graded and {SHOW_MIN_HIT}%+ were seen",
                                       "note": "seen = low cloud under 50% at the nearest airport at that sunrise/sunset (alignments, 60 km), or for night moments the report at that hour where there is one (Alaska) and otherwise the mean of the evening before and morning after (100 km); aurora also needs SWPC's observed Kp at or above the area's need. Where no airport is near, the GOES satellite scan nearest the moment (lower 48, cloud tops below 4 km on under half of a ~30 km box) is used, by day and by night separately and only while it agrees with airports where both exist (sat_agreement); until then its hit rate is published apart ('satellite at day/night, not counted') and never counts toward hit_pct or show. Geometry is not graded: a clear sky is counted as seen. Above the fog: seen if the airport reported fog at that dawn (the fog top and the sky above aren't graded). Fresh snow then clearing: SNODAS depth at the summit up 3+ cm over the 48 h, and then the airport sky as for alignments. Bird gatherings: seen if an eBird report from the hotspot that day or the next 2 had at least half the called count. MEASURED against MEASURED (airport, satellite) and MODELED."})
    return ", ".join(f"{k} {v['hit_pct']}% of {v['graded']}/{v['predicted']}{' shown' if v['show'] else ''}" for k, v in sorted(res.items())) or "nothing past yet"


AGREE_PAIRS, AGREE_MIN, KAPPA_MIN = 100, 80, 0.5   # satellite grades a class (day/night) only with this many pairs, % agreement and Cohen's kappa


def _agreement(p):
    """Satellite (cloud tops below 4 km on under half the box = clear) vs airport (low cloud under 50%) where both exist."""
    n = len(p)
    if not n: return {"pairs": 0, "agree_pct": None, "kappa": None, "low2_agree_pct": None, "on": False}
    a = sum(x == y for x, y, _ in p) / n; a2 = sum(x == z for x, _, z in p) / n
    px, py = sum(x for x, _, _ in p) / n, sum(y for _, y, _ in p) / n
    pe = px * py + (1 - px) * (1 - py); kappa = (a - pe) / (1 - pe) if pe < 1 else 0.0
    return {"pairs": n, "agree_pct": round(100 * a), "kappa": round(kappa, 2), "low2_agree_pct": round(100 * a2),
            "airport_clear_pct": round(100 * px), "sat_clear_pct": round(100 * py),
            "on": bool(n >= AGREE_PAIRS and 100 * a >= AGREE_MIN and kappa >= KAPPA_MIN)}


def _count(o, r, hit, src, miss):
    if not hit: o["why"][miss] = o["why"].get(miss, 0) + 1
    o["graded"] += 1; o["seen"] += 1 if hit else 0
    x = o["src"].setdefault(src, {"graded": 0, "seen": 0}); x["graded"] += 1; x["seen"] += 1 if hit else 0
    if r.get("chance") is not None: o["chance_sum"] += r["chance"]; o["chance_n"] += 1


def _tally(o, r, t, clear, src, kps):
    """Count one graded moment (aurora also needs the observed Kp)."""
    if r["kind"] == "aurora":
        m0 = int(t.timestamp() // 60); obs = [v for m, v in kps.items() if abs(m - m0) <= 360]
        if not obs: o["why"]["no observed Kp"] = o["why"].get("no observed Kp", 0) + 1; return
        kp_ok = max(obs) >= r.get("need", 9)
        hit = clear and kp_ok
        if not hit: o["why"]["miss: cloud" if not clear else "miss: Kp fell short"] = o["why"].get("miss: cloud" if not clear else "miss: Kp fell short", 0) + 1
    else:
        hit = clear
        if not hit: o["why"]["miss: cloud"] = o["why"].get("miss: cloud", 0) + 1
    o["graded"] += 1; o["seen"] += 1 if hit else 0
    x = o["src"].setdefault(src, {"graded": 0, "seen": 0}); x["graded"] += 1; x["seen"] += 1 if hit else 0
    if r.get("chance") is not None: o["chance_sum"] += r["chance"]; o["chance_n"] += 1
