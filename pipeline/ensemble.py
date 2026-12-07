"""Ensemble chance of colour (ROADMAP 2.1), graded at webcams before it may touch a score.

Each night (inside job=leadgrade) for a stable sample of sky-seeing road cameras and each sunrise/sunset 0-72 h ahead,
the ECMWF 51-member ensemble (Open-Meteo ensemble API, free; the only free ensemble with low/mid/high cloud) is read at
the camera and at 60 and 150 km toward the sun. Per member, the same rules as the app's sky model (app/app.js skyCalc):
  gap     cloud toward the sun = max(low at 60 km, low at 150 km, 0.6 x mid at 150 km) <= 30%
  colour  a gap, and 15-75% mid/high cloud overhead (max(mid, 0.9 x high)) to catch the light, and under 60% low overhead
p_gap and p_colour are the share of members (MODELED) -> data/archive/ensfc/<month>.csv.gz.

Grading (MEASURED truth): Spearman of p_colour with the camera's warm-sky share near the event, overall and relative to
each camera's median (tinted lenses cancel out), by lead day; next to it the same for the app's own deterministic sky
score at those cameras (data/archive/predcams, written nightly by tools/scoretest.py --live) on the same events.
"use" turns true only when the ensemble beats the app's score on the same events by 0.05+ relative rho with 300+
events over 10+ days; until then the app shows the chance (labelled MODELED) and does not score with it.
"""
import datetime as dt, math, statistics, time, zlib
import requests
from .common import soft_fail, log, utcnow
from .sunlite import sun_az
from . import archive

URL = "https://ensemble-api.open-meteo.com/v1/ensemble"
MODEL, N_CAMS, KMS = "ecmwf_ifs025", 60, (60, 150)
FIELDS = ["date", "cam", "kind", "hour", "made", "lead", "n", "p_gap", "p_colour", "canvas", "block"]
USE_N, USE_DAYS, USE_GAIN = 300, 10, 0.05


def dest(lat, lon, az, km):
    """Point km along bearing az (degrees) from lat/lon (spherical earth)."""
    R = 6371.0; d = km / R; b = math.radians(az); la = math.radians(lat); lo = math.radians(lon)
    la2 = math.asin(math.sin(la) * math.cos(d) + math.cos(la) * math.sin(d) * math.cos(b))
    lo2 = lo + math.atan2(math.sin(b) * math.sin(d) * math.cos(la), math.cos(d) - math.sin(la) * math.sin(la2))
    return round(math.degrees(la2), 2), round(math.degrees(lo2), 2)


def member_chance(cam, near, far):
    """cam/near/far: {"low": [...], "mid": [...], "high": [...]} member values at one hour. -> p_gap, p_colour, means."""
    n = gap = col = 0; cs, bs = [], []
    for i in range(len(cam["low"])):
        vals = (cam["low"][i], cam["mid"][i], cam["high"][i], near["low"][i], far["low"][i], far["mid"][i])
        if any(v is None for v in vals): continue
        cl, cm, ch, nl, fl, fm = vals
        block = max(nl, fl, 0.6 * fm); canvas = max(cm, 0.9 * ch)
        n += 1; g = block <= 30; gap += g; col += g and 15 <= canvas <= 75 and cl < 60
        cs.append(canvas); bs.append(block)
    if not n: return None
    return {"n": n, "p_gap": round(gap / n, 3), "p_colour": round(col / n, 3), "canvas": round(statistics.fmean(cs)), "block": round(statistics.fmean(bs))}


def _members(h, var, n):
    return [v[n] if v else None for v in (h.get(k) for k in sorted(x for x in h if x == var or x.startswith(var + "_member")))]


def capture(cams, now=None):
    """cams: {cam: (lat, lon)}. Saves one row per camera, event and lead day."""
    from .leadgrade import _events
    now = now or utcnow()
    ids = sorted(cams, key=lambda x: zlib.crc32(x.encode()))[:N_CAMS]
    plan, pts = [], {}
    for c in ids:
        lat, lon = cams[c]
        for kind, ev, hr, lead in _events(lat, lon, now):
            az = sun_az(lat, lon, ev)
            p = [(round(lat, 2), round(lon, 2))] + [dest(lat, lon, az, k) for k in KMS]
            for x in p: pts.setdefault(x, None)
            plan.append((c, kind, ev, hr, lead, p))
    keys = list(pts); hourly = {}
    for i in range(0, len(keys), 10):   # 25 points with 51 members x 3 layers timed out (Dec 6: 10 timeouts, 43 min)
        chunk = keys[i:i + 10]
        q = {"latitude": ",".join(str(a) for a, _ in chunk), "longitude": ",".join(str(b) for _, b in chunk),
             "hourly": "cloud_cover_low,cloud_cover_mid,cloud_cover_high", "models": MODEL, "forecast_days": 4, "timezone": "UTC"}
        j = None
        for k in range(2):
            try:
                r = requests.get(URL, params=q, timeout=60)
                if r.ok: j = r.json(); break
                if r.status_code == 429: time.sleep(61)
                else: log.warning("ensemble: HTTP %s", r.status_code); time.sleep(5)
            except Exception as e:
                soft_fail("ensemble: request", e); time.sleep(5)
        if not j: continue
        if isinstance(j, dict): j = [j]
        for x, loc in zip(chunk, j): hourly[x] = loc.get("hourly") or {}
        time.sleep(2)
    rows = []
    for c, kind, ev, hr, lead, p in plan:
        hs = [hourly.get(x) for x in p]
        if not all(hs): continue
        idx = [{t[:13]: n for n, t in enumerate(h.get("time", []))}.get(hr) for h in hs]
        if any(n is None for n in idx): continue
        at = [{v: _members(h, f"cloud_cover_{v}", n) for v in ("low", "mid", "high")} for h, n in zip(hs, idx)]
        m = member_chance(*at)
        if not m: continue
        rows.append({"date": ev.date().isoformat(), "cam": c, "kind": kind, "hour": hr, "made": now.strftime("%Y-%m-%dT%H:%M"), "lead": lead, **m})
    archive.append("ensfc", FIELDS, rows, lambda r: r["date"], lambda r: (r["cam"], r["hour"], str(r["lead"])))
    return len(ids), len(rows)


def grade(cam_truth, since, now=None):
    """cam_truth: {(cam, kind): [(t, grey, warm)]} as leadgrade.truth gives. App's own score from predcams on the same events."""
    from .leadgrade import spearman
    now = now or utcnow()
    ts = lambda s: dt.datetime.fromisoformat(s[:19]).replace(tzinfo=dt.timezone.utc)
    q = {}
    for rec in archive.read_jsonl("predcams", since):
        for r in rec.get("rows") or []:
            if (r.get("sk") or {}).get("q") is not None and rec["at"] < r["start"]:
                k = (r["cam"], r["kind"], r["peak"][:13])
                if k not in q or rec["at"] > q[k][0]: q[k] = (rec["at"], r["sk"]["q"])
    ev = []
    for r in archive.read("ensfc", since, "date"):
        t = dt.datetime.strptime(r["hour"], "%Y-%m-%dT%H").replace(tzinfo=dt.timezone.utc)
        if t > now - dt.timedelta(hours=3): continue
        fr = [w for tt, _, w in cam_truth.get((r["cam"], r["kind"]), []) if abs((tt - t).total_seconds()) <= 5400]
        if not fr: continue
        qq = next((q[k][1] for k in ((r["cam"], r["kind"], (t + dt.timedelta(hours=d)).strftime("%Y-%m-%dT%H")) for d in (0, -1, 1)) if k in q), None)
        ev.append({"cam": r["cam"], "date": r["date"], "lead": int(r["lead"]), "p": float(r["p_colour"]), "q": qq, "warm": statistics.fmean(fr)})
    med = {}
    for e in ev: med.setdefault(e["cam"], []).append(e["warm"])
    for e in ev: e["rel"] = e["warm"] - statistics.median(med[e["cam"]]) if len(med[e["cam"]]) >= 3 else None
    def block(es):
        rel = [e for e in es if e["rel"] is not None]; both = [e for e in rel if e["q"] is not None]
        return {"n": len(es), "days": len({e["date"] for e in es}), "rho_p_colour": spearman([e["p"] for e in es], [e["warm"] for e in es]),
                "rho_rel_p_colour": spearman([e["p"] for e in rel], [e["rel"] for e in rel]),
                "n_both": len(both), "rho_rel_both_ens": spearman([e["p"] for e in both], [e["rel"] for e in both]),
                "rho_rel_both_app": spearman([e["q"] for e in both], [e["rel"] for e in both])}
    out = {"all": block(ev), "by_lead": {str(L): block([e for e in ev if e["lead"] == L]) for L in (1, 2, 3)}}
    a = out["all"]; ge, ga = a["rho_rel_both_ens"], a["rho_rel_both_app"]
    out["use"] = bool(a["n_both"] >= USE_N and a["days"] >= USE_DAYS and ge is not None and ga is not None and ge >= ga + USE_GAIN)
    out["note"] = "p_colour (ECMWF ensemble, MODELED) vs webcam warm sky (MEASURED); 'use' only when it beats the app's own sky score on the same events"
    return out
