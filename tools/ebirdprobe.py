"""Probe eBird API 2.0 behaviour for the bird-gathering moments (runs on Actions via diag.yml; output in ux/, never the key)."""
import json, os, sys, collections
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pipeline.common import http, secret

K = {"X-eBirdApiToken": secret("EBIRD_KEY") or ""}
B = "https://api.ebird.org/v2"
out = {}


def get(name, url, params=None):
    try:
        r = http(B + url, params=params, headers=K, tries=2, timeout=90)
        j = r.json()
        out[name] = {"status": r.status_code, "n": len(j) if isinstance(j, list) else None, "keys": sorted(j[0]) if isinstance(j, list) and j and isinstance(j[0], dict) else None,
                     "sample": j[:3] if isinstance(j, list) else str(j)[:400]}
        return j
    except Exception as e:
        out[name] = {"error": str(e)[:300]}
        return None


sg = get("snogoo_US_recent", "/data/obs/US/recent/snogoo", {"back": 14, "maxResults": 10000}) or []
if sg:
    locs = collections.Counter(o["locId"] for o in sg)
    out["snogoo_US_recent"]["unique_locs"] = len(locs); out["snogoo_US_recent"]["max_rows_per_loc"] = max(locs.values())
    out["snogoo_US_recent"]["hotspots"] = sum(1 for o in sg if not o.get("locationPrivate"))
    out["snogoo_US_recent"]["top_counts"] = sorted(((o.get("howMany") or 0), o["locId"], o["locName"], o["obsDt"]) for o in sg)[-8:]
get("snogoo_US_recent_hot", "/data/obs/US/recent/snogoo", {"back": 14, "hotspot": "true", "maxResults": 10000})
be = get("baleag_US_recent", "/data/obs/US/recent/baleag", {"back": 14, "maxResults": 10000}) or []
if be: out["baleag_US_recent"]["unique_locs"] = len({o["locId"] for o in be})
top = [o["locId"] for o in sorted(sg, key=lambda o: -(o.get("howMany") or 0))[:5]] if sg else ["L162768"]
get("historic_loc_direct", f"/data/obs/{top[0]}/historic/2025/12/08", {"rank": "create", "detail": "simple"})
st = sg[0]["locId"] if sg else "L162768"
h = get("historic_US_r5", "/data/obs/US/historic/2025/12/08", {"r": ",".join(top), "rank": "create"})
if h: out["historic_US_r5"]["locs"] = collections.Counter(o["locId"] for o in h).most_common()
h2 = get("historic_US_r5_mrec", "/data/obs/US/historic/2025/12/08", {"r": ",".join(top), "rank": "mrec"})
get("historic_loc_cat", f"/data/obs/{top[0]}/historic/2024/12/08", {"cat": "species"})
get("lists_loc_date", f"/product/lists/{top[0]}/2025/12/08", {"maxResults": 200})
get("lists_loc_recent", f"/product/lists/{top[0]}", {"maxResults": 50})
get("hotspot_info", f"/ref/hotspot/info/{top[0]}")
os.makedirs("ux", exist_ok=True)
json.dump(out, open("ux/ebirdprobe.json", "w"), indent=1, default=str)
print(json.dumps({k: {kk: v.get(kk) for kk in ("status", "n", "unique_locs", "max_rows_per_loc", "error")} for k, v in out.items()}, indent=1))
