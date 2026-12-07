"""eBird notable (rare) sightings nationwide, so the app never asks a user for an eBird key (roadmap 6.4).

One request per state (eBird's region endpoint, last 3 days), deduplicated per species and place, split into 1-degree
tiles: feed/ebird/<lat>_<lon>.json (rows as the app shows them) and feed/ebird/index.json (which tiles exist).
Uses the EBIRD_KEY GitHub secret. Until it exists the job writes index.json with on=false and the app says the feed
isn't on yet; it switches on by itself the first run after the secret is added. MEASURED (observer reports;
'ok' = reviewed and accepted by an eBird reviewer)."""
import math
from .common import http, write_json, utcnow, iso, secret, soft_fail, FEED

STATES = ["AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME",
          "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI",
          "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "PR"]
DIR = FEED / "ebird"
BACK = 3


def tile_of(lat, lon):
    return f"{math.floor(lat)}_{math.floor(lon)}"


def rows_from(obs):
    """eBird observations -> the app's rows, one per species and place (eBird repeats a bird for every checklist)."""
    seen, out = set(), []
    for o in obs:
        if o.get("lat") is None or o.get("lng") is None:
            continue
        k = (o.get("speciesCode"), o.get("locId"))
        if k in seen:
            continue
        seen.add(k)
        out.append({"n": o.get("comName"), "loc": (o.get("locName") or "")[:90], "lat": round(o["lat"], 4), "lon": round(o["lng"], 4),
                    "t": o.get("obsDt"), "cnt": o.get("howMany"), "sub": o.get("subId"), "ok": bool(o.get("obsReviewed") and o.get("obsValid"))})
    return out


def tiles(rows):
    t = {}
    for r in rows:
        t.setdefault(tile_of(r["lat"], r["lon"]), []).append(r)
    return t


def run():
    key = secret("EBIRD_KEY")
    if not key:
        write_json("ebird/index.json", {"gen": iso(utcnow()), "on": False, "tiles": [], "note": "waiting for the EBIRD_KEY secret"})
        return "skipped: no EBIRD_KEY secret yet (switches on by itself once it is added)"
    obs, failed = [], 0
    for st in STATES:
        try:
            obs += http(f"https://api.ebird.org/v2/data/obs/US-{st}/recent/notable", params={"back": BACK, "detail": "simple"},
                        headers={"X-eBirdApiToken": key}, timeout=60).json()
        except Exception as e:
            failed += 1; soft_fail("ebird: state notables", e)
    if failed == len(STATES):
        raise RuntimeError("eBird refused every state (key wrong or service down)")
    T = tiles(rows_from(obs))
    for k, v in T.items():
        write_json(f"ebird/{k}.json", {"rows": v})
    for p in DIR.glob("*_*.json"):   # tiles with nothing notable this time
        if p.stem not in T:
            p.unlink()
    write_json("ebird/index.json", {"gen": iso(utcnow()), "on": True, "back": BACK, "tiles": sorted(T), "n": sum(len(v) for v in T.values()),
                                   "states_failed": failed})
    return f"{sum(len(v) for v in T.values())} notable sightings in {len(T)} tiles ({failed} states failed)"
