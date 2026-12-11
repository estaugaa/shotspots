"""Wildlife ranking onto measured truth (roadmap 3.3, Wildlife half): which measure of an eBird hotspot predicts how much
is seen there in the coming week?

Truth (MEASURED): species reported at the hotspot (eBird, historic observations per day) in the 7 days after an anchor
date. Candidates, all known at the anchor:
  alltime   the hotspot's all-time species count (what the starter-spot ranking leans on today, via its score)
  score     the starter-spot score itself (the app's current ordering of hotspots)
  recent7   species reported in the 7 days before the anchor
  lastyr    species reported in the same 7 days a year earlier (the place's normal for the season)
  blend     mean rank of recent7 and lastyr
Test: Spearman rank correlation with the truth across a fixed sample of hotspots, at two anchors (8 and 15 days ago),
each using only data before it. A candidate "wins" if it beats the current score by >= MARGIN at both anchors.
Species counts measure birders as well as birds (busier hotspots get more checklists); that is part of what a
photographer meets too, and it is the only nationwide record there is.

Run (needs EBIRD_KEY): job.yml job=wildscore (chains with .more; scheduler daily) -> feed/wildscore.json; anchors and rows
in data/wild/state.json, cached days in data/wild/days/<locId>.json; the recent-week feed in feed/wild/ once the test is complete.
"""
import datetime as dt, hashlib, json, time
import numpy as np
from .common import http, secret, soft_fail, write_json, FEED, DATA, utcnow, iso, log

N_HOTSPOTS = 150
MIN_SPECIES = 80
MARGIN = 0.05
DAYS = DATA / "wild" / "days"
API = "https://api.ebird.org/v2"


def sample_hotspots(n=N_HOTSPOTS):
    """Starter-spot birding hotspots (feed/seed tiles) with an eBird id and a real species list, a fixed spread."""
    hs = []
    for p in sorted((FEED / "seed").glob("*_*.json")):
        try:
            j = json.loads(p.read_text())
        except Exception as e:
            soft_fail("wildscore: seed tile unreadable", e)
            continue
        for s in (j.get("spots") if isinstance(j, dict) else j) or []:
            if s.get("ebird") and (s.get("species") or 0) >= MIN_SPECIES:
                hs.append({"loc": s["ebird"], "id": s["id"], "species": s["species"], "score": s.get("score") or 0, "state": s.get("state")})
    hs.sort(key=lambda h: hashlib.sha1(h["loc"].encode()).hexdigest())
    return hs[:n]


def species_on(loc, d, key, cache):
    """Species codes reported at hotspot loc on date d (eBird historic), cached."""
    k = d.isoformat()
    if k in cache:
        return set(cache[k])
    j = http(f"{API}/data/obs/{loc}/historic/{d.year}/{d.month}/{d.day}", params={"rank": "mrec", "detail": "simple"},
             headers={"X-eBirdApiToken": key}, timeout=60).json()
    codes = sorted({o["speciesCode"] for o in j if o.get("speciesCode")})
    cache[k] = codes
    time.sleep(0.25)
    return set(codes)


def window(loc, start, days, key, cache):
    out = set()
    for i in range(days):
        out |= species_on(loc, start + dt.timedelta(days=i), key, cache)
    return out


def spearman(x, y):
    from scipy.stats import spearmanr
    r = spearmanr(x, y).statistic
    return None if r != r else round(float(r), 3)


def rank_mean(*cols):
    from scipy.stats import rankdata
    return np.mean([rankdata(c) for c in cols], axis=0)


def evaluate(rows):
    """rows: per hotspot {alltime, score, recent7, lastyr, truth}. Spearman of each candidate with the truth."""
    t = [r["truth"] for r in rows]
    cand = {k: [r[k] for r in rows] for k in ("alltime", "score", "recent7", "lastyr")}
    cand["blend"] = list(rank_mean(cand["recent7"], cand["lastyr"]))
    return {"n": len(rows), "truth_mean": round(float(np.mean(t)), 1), "spearman": {k: spearman(v, t) for k, v in cand.items()}}


def verdict(results):
    """The candidates that beat the current score by MARGIN at every anchor, best first."""
    wins = []
    for k in ("recent7", "lastyr", "blend", "alltime"):
        if all(r["spearman"].get(k) is not None and r["spearman"].get("score") is not None
               and r["spearman"][k] >= r["spearman"]["score"] + MARGIN for r in results):
            wins.append((min(r["spearman"][k] for r in results), k))
    return [k for _, k in sorted(wins, reverse=True)]


STATE = DATA / "wild" / "state.json"
FEED_N_PER_TILE, FEED_MIN_SPECIES = 2, 150
FEED_DIR = FEED / "wild"


def _state():
    try:
        return json.loads(STATE.read_text())
    except FileNotFoundError:
        return {}
    except Exception as e:
        soft_fail("wildscore: state unreadable", e)
        return {}


def run(budget_min=240):
    """Backtest across runs: anchors are fixed on the first run (data/wild/state.json) so every run adds hotspots to the
    same test; eBird answers are cached in data/wild/days/. Chains itself (.more) until N_HOTSPOTS are done, then
    publishes the result and, daily, the recent-week feed."""
    key = secret("EBIRD_KEY")
    if not key:
        return "no EBIRD_KEY"
    t_end = time.time() + budget_min * 60
    st = _state()
    if not st.get("anchors"):
        today = utcnow().date()
        st = {"anchors": [(today - dt.timedelta(days=15)).isoformat(), (today - dt.timedelta(days=8)).isoformat()], "rows": {}}
    anchors = [dt.date.fromisoformat(a) for a in st["anchors"]]
    DAYS.mkdir(parents=True, exist_ok=True)
    rows = st.setdefault("rows", {})   # loc -> {anchor: row}
    failed = st.setdefault("failed", {})   # loc -> tries; a hotspot eBird keeps refusing is dropped after 2
    for h in sample_hotspots():
        if h["loc"] in rows or failed.get(h["loc"], 0) >= 2:
            continue
        if time.time() > t_end:
            break
        cp = DAYS / f"{h['loc']}.json"
        try:
            cache = json.loads(cp.read_text()) if cp.exists() else {}
        except Exception as e:
            soft_fail("wildscore: cache unreadable", e)
            cache = {}
        try:
            rows[h["loc"]] = {a.isoformat(): {"loc": h["loc"], "alltime": h["species"], "score": h["score"],
                                               "recent7": len(window(h["loc"], a - dt.timedelta(days=7), 7, key, cache)),
                                               "lastyr": len(window(h["loc"], a - dt.timedelta(days=365), 7, key, cache)),
                                               "truth": len(window(h["loc"], a, 7, key, cache))} for a in anchors}
        except Exception as e:
            soft_fail(f"wildscore: {h['loc']}", e)
            failed[h["loc"]] = failed.get(h["loc"], 0) + 1
        cp.write_text(json.dumps(cache, separators=(",", ":")))
        STATE.write_text(json.dumps(st, separators=(",", ":")))   # progress survives a cut-off run
    done = len(rows)
    target = min(N_HOTSPOTS, len(sample_hotspots())) - sum(1 for v in failed.values() if v >= 2)
    results = [{"anchor": a.isoformat(), **evaluate([r[a.isoformat()] for r in rows.values()])} for a in anchors] if done >= 20 else []
    wins = verdict(results) if done >= target else []
    write_json("wildscore.json", {"gen": iso(utcnow()), "hotspots": done, "target": target, "complete": done >= target, "anchors": results,
                                  "winners": wins, "margin": MARGIN,
                                  "note": "Spearman rank correlation with species reported in the following 7 days (eBird, MEASURED); a winner beats the current starter-spot score by the margin at every anchor. Winners are named only once the sample is complete."})
    msg = f"{done}/{target} hotspots; " + "; ".join(f"{r['anchor']}: " + ", ".join(f"{k} {v}" for k, v in r["spearman"].items()) for r in results)
    if done < target:
        open(".more", "w").write("1")
        return msg + "; building"
    if time.time() < t_end:
        try:
            msg += "; " + recent_feed(key, t_end)
        except Exception as e:
            soft_fail("wildscore: recent-week feed", e)
    return msg + f"; winners: {wins or 'none'}"


def recent_feed(key, t_end):
    """Species reported in the last 7 days at the larger hotspots (top FEED_N_PER_TILE per 1-degree tile with >=
    FEED_MIN_SPECIES all-time): feed/wild/<tile>.json {loc: [species7, date]} + index.json. One eBird request each.
    MEASURED. Not used by the app's ranking until the backtest's winner holds on the full sample."""
    import math
    tiles = {}
    for p in sorted((FEED / "seed").glob("*_*.json")):
        try:
            j = json.loads(p.read_text())
        except Exception as e:
            soft_fail("wildscore: seed tile unreadable", e)
            continue
        hs = [s for s in ((j.get("spots") if isinstance(j, dict) else j) or []) if s.get("ebird") and (s.get("species") or 0) >= FEED_MIN_SPECIES]
        for s in sorted(hs, key=lambda s: -s["species"])[:FEED_N_PER_TILE]:
            tiles.setdefault(f"{math.floor(s['lat'])}_{math.floor(s['lon'])}", []).append(s)
    FEED_DIR.mkdir(parents=True, exist_ok=True)
    n = 0
    today = utcnow().date().isoformat()
    for k, hs in tiles.items():
        if time.time() > t_end:
            break
        out = {}
        for s in hs:
            try:
                j = http(f"{API}/data/obs/{s['ebird']}/recent", params={"back": 7}, headers={"X-eBirdApiToken": key}, timeout=60).json()
                out[s["ebird"]] = [len({o["speciesCode"] for o in j if o.get("speciesCode")}), today, s["id"]]
                n += 1
                time.sleep(0.25)
            except Exception as e:
                soft_fail("wildscore: recent-week hotspot", e)
        if out:
            (FEED_DIR / f"{k}.json").write_text(json.dumps({"gen": iso(utcnow()), "h": out}, separators=(",", ":")))
    idx = sorted(p.stem for p in FEED_DIR.glob("*_*.json"))
    (FEED_DIR / "index.json").write_text(json.dumps({"gen": iso(utcnow()), "tiles": idx}, separators=(",", ":")))
    return f"recent-week feed: {n} hotspots in {len(tiles)} tiles"
