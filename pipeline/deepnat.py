"""Full research for the best starter spots NATIONWIDE (the test-region version is pipeline/deepspots.py).

Per 1-degree seed tile, the top TOP_PER_TILE starter spots by measured quality (birding hotspots, refuges, landmarks
and gardens excluded) get:
  * a 10 m terrain horizon (observer at the highest ground within 30 m, terrain closer than 40 m ignored), stored as a
    compact 1-degree profile; the app computes daily "sun clears the ridge" times from it (app/terrainsun.js)
  * which way it faces (east/west sectors open to the low sun)
  * the walk from the nearest parking (OpenStreetMap), distance, climb and effort
  * a short tip built from those
Since Nov 30 (roadmap 1.5) every other starter spot with photo evidence (distinct Commons photographers > 0 in
feed/spotphotos.json) gets the horizon and facing too, and since Dec 6 every other view spot as well (photographed first);
not birding hotspots, refuges or caves, which are areas or underground. Existing cards are kept; only missing spots are worked out, and spots with no elevation data are listed in the tile's
"miss" so they aren't retried every run.
Output: feed/deep/<tile>.json {gen, v, spots: {id: card}, miss: [ids]} and feed/deep/index.json. Tiles are done
most-photographed first; each run has a time budget, saves finished spots as it goes and queues the next (.more) until
every tile is done. Re-done when VERSION changes.
"""
import json, math, time, glob, os
from .common import FEED, DATA, read_json, log, iso, utcnow
from .deepspots import _quality, _sector_open, SKIP

TOP_PER_TILE, VERSION = 15, 1
PHOTO_SKIP = {"hotspot", "refuge", "cave"}
OD = FEED / "deep"


PHOTOS = {}


def _tiles_ranked():
    global PHOTOS
    PHOTOS = (read_json(FEED / "spotphotos.json", {}) or {}).get("spots", {})   # [who, ...]: distinct Commons photographers at the spot
    tiles = []
    for f in glob.glob(str(FEED / "seed" / "*_*.json")):
        k = os.path.basename(f)[:-5]
        tile = read_json(f, {}) or {}
        views = read_json(FEED / "seedviews" / f"{k}.json", {}) or {}
        pops = read_json(FEED / "seedpop" / f"{k}.json", {}) or {}
        stands = read_json(FEED / "stands" / f"{k}.json", {}) or {}
        cand = sorted(((_quality(x, views.get(x["id"]), pops.get(x["id"]), stands.get(x["id"])), x) for x in tile.get("spots", []) if x.get("kind") not in SKIP),
                      key=lambda t: -t[0])
        pick, out = [], []
        for q, x in cand:
            if any(abs(x["lat"] - y["lat"]) < 0.002 and abs(x["lon"] - y["lon"]) < 0.0025 for y in pick): continue
            pick.append(x); out.append((q, x))
            if len(pick) >= TOP_PER_TILE: break
        seen = {x["id"] for x in pick}
        # every other view spot (photographed ones first, then by measured quality): from Dec 6 not only those with
        # photographers, since a third of the week's picks at Washougal and Denver were lakes, falls and peaks with none
        # and so had only 1 of 4 data-depth parts measured (app/depth.js, app/sure.js)
        extra = sorted((x for x in tile.get("spots", []) if x["id"] not in seen and x.get("kind") not in PHOTO_SKIP),
                       key=lambda x: (-((PHOTOS.get(x["id"]) or [0])[0] > 0), -_quality(x, views.get(x["id"]), pops.get(x["id"]), stands.get(x["id"]))))
        if out or extra: tiles.append((sum(q for q, _ in out), k, [x for _, x in out] + extra))
    tiles.sort(key=lambda t: -t[0])
    return tiles


def _card(s, h_alt, h0, trail):
    c, tip = {}, []
    alt2 = list(h_alt)
    e, w = _sector_open(alt2, 60, 125), _sector_open(alt2, 235, 300)
    c["light"] = "both" if e and w else "sunrise" if e else "sunset" if w else "blocked"
    if s.get("kind") in ("peak", "lookout") and c["light"] != "blocked": c["light"] = "both"
    c["hz"] = [int(round(max(alt2[2 * i], alt2[2 * i + 1]) * 10)) for i in range(360)]   # 1-degree profile, tenths of a degree
    c["el"] = round(h0 - 1.7)
    if trail and trail.get("kind") == "walk" and trail.get("m") is not None:
        mi = trail["m"] / 1609; up = trail.get("up_m") or 0
        c["eff"] = "short" if mi < 0.5 and up < 60 else "moderate" if mi < 2 and up < 250 else "hike"
        c["mi"], c["up"] = round(mi, 1), round(up * 3.281)
        park = (trail.get("park") or {}).get("name") or "the nearest parking"
        walk = "A short walk" if c["eff"] == "short" else f"{c['mi']} mi"
        tip.append(f"{walk} from {park}" + (f", {c['up']} ft of climb" if c["up"] >= 100 else "") + ".")
    elif trail and trail.get("kind") == "drive":
        c["eff"] = "short"; tip.append("You can shoot from the car or right beside it.")
    tip.append({"sunrise": "Open to the east: a sunrise spot.", "sunset": "Open to the west: a sunset spot.", "both": "Open to both sunrise and sunset.",
                "blocked": "Terrain hides the low sun: best for warm light on the scene, or in soft light."}[c["light"]])
    c["tip"] = " ".join(tip)
    return c


def _with_route(c, tr):
    """Add the walk from parking to a finished card and rebuild its tip."""
    c = dict(c); c["rt"] = 1
    face = {"sunrise": "Open to the east: a sunrise spot.", "sunset": "Open to the west: a sunset spot.", "both": "Open to both sunrise and sunset.",
            "blocked": "Terrain hides the low sun: best for warm light on the scene, or in soft light."}.get(c.get("light"), "")
    walk = ""
    if tr and tr.get("kind") == "walk" and tr.get("m") is not None:
        mi = tr["m"] / 1609; up = tr.get("up_m") or 0
        c["eff"] = "short" if mi < 0.5 and up < 60 else "moderate" if mi < 2 and up < 250 else "hike"
        c["mi"], c["up"] = round(mi, 1), round(up * 3.281)
        park = (tr.get("park") or {}).get("name") or "the nearest parking"
        walk = ("A short walk" if c["eff"] == "short" else f"{c['mi']} mi") + f" from {park}" + (f", {c['up']} ft of climb" if c["up"] >= 100 else "") + "."
    elif tr and tr.get("kind") == "drive":
        c["eff"] = "short"; walk = "You can shoot from the car or right beside it."
    c["tip"] = " ".join(x for x in (walk, face) if x)
    return c


def routes(budget_min=120):
    """Walking routes from the nearest parking for researched cards that don't have one yet (patient: full retries)."""
    from . import trails
    t0 = time.time(); n = tried = 0
    for k in read_json(OD / "index.json", []) or []:
        path = OD / f"{k}.json"; j = read_json(path, {}) or {}; cards = j.get("spots") or {}
        todo = [i for i, c in cards.items() if not c.get("rt")]
        if not todo: continue
        byid = {x["id"]: x for x in (read_json(FEED / "seed" / f"{k}.json", {}) or {}).get("spots", [])}
        for i in todo:
            if time.time() - t0 > budget_min * 60:
                path.write_text(json.dumps(j, separators=(",", ":"))); open(".more", "w").write("1")
                return f"{n} routes added ({tried} tried); time budget reached"
            s_ = byid.get(i); tried += 1
            if not s_: cards[i] = dict(cards[i], rt=1); continue
            try:
                tr = trails.route(s_, trails.fetch(s_["lat"], s_["lon"])); time.sleep(1.5)
            except Exception as e:
                log.info("deeproutes %s: %s", i, e); continue   # retried next run
            cards[i] = _with_route(cards[i], tr); n += 1 if tr else 0
        j["spots"] = cards; path.write_text(json.dumps(j, separators=(",", ":")))
    return f"{n} routes added ({tried} tried); all researched spots have been tried"


def _quick_overpass(lat, lon):
    """One try, short timeout, first two mirrors (trails.fetch defaults allow minutes per spot)."""
    from . import trails
    return trails.fetch(lat, lon, timeout=45, tries=1, mirrors=trails.MIRRORS[:2])


def run(budget_min=120):
    from . import terrain
    OD.mkdir(parents=True, exist_ok=True)
    t0 = time.time(); ranked = _tiles_ranked()
    done = {k for k in (read_json(OD / "index.json", []) or [])}
    todo = []
    for q, k, ss in ranked:
        j = (read_json(OD / f"{k}.json", {}) or {}) if k in done else {}
        old = (j.get("spots") or {}) if j.get("v") == VERSION else {}
        miss = set(j.get("miss") or []) if j.get("v") == VERSION else set()
        need = [s for s in ss if s["id"] not in old and s["id"] not in miss]
        if need or k not in done: todo.append((k, need, old, miss))
    nt = ns = 0; stop = False
    from concurrent.futures import ThreadPoolExecutor
    def grids(s):   # elevation downloads, 6 at a time (the slow part)
        try: return s["id"], terrain.spot_grids(s["lat"], s["lon"], s["id"])
        except Exception as e: log.warning("deepnat dem %s: %s", s["id"], e); return s["id"], None
    def save(k, cards, miss):
        (OD / f"{k}.json").write_text(json.dumps({"gen": iso(utcnow()), "v": VERSION, "spots": cards, "miss": sorted(miss)}, separators=(",", ":")))
        done.add(k); (OD / "index.json").write_text(json.dumps(sorted(done)))
    for k, need, cards, miss in todo:
        if time.time() - t0 > budget_min * 60: stop = True; break
        la, lo = map(int, k.split("_"))
        try:
            far = terrain.far_for(la + 0.5, lo + 0.5, f"tile_{k}", terrain.far_grid() if terrain.in_far(la + 0.5, lo + 0.5) else None)
        except Exception as e:
            log.warning("deepnat far %s: %s", k, e); far = None
        cards = dict(cards)
        for i in range(0, len(need), 30):   # batches, saved as they finish: a big city tile can hold hundreds
            if time.time() - t0 > budget_min * 60: stop = True; break
            batch = need[i:i + 30]
            with ThreadPoolExecutor(6) as ex: G = dict(ex.map(grids, batch))
            for s in batch:
                if not G.get(s["id"]): miss.add(s["id"]); continue
                try:
                    near, mid = G[s["id"]]
                    alt, bd, h0 = terrain.horizon(s["lat"], s["lon"], [g for g in (near, mid, far) if g is not None], edge=True)
                except Exception as e:
                    log.warning("deepnat terrain %s: %s", s["id"], e); miss.add(s["id"]); continue
                cards[s["id"]] = _card(s, [float(x) for x in alt], h0, None); ns += 1   # walking routes: routes() (job deeproutes)
            save(k, cards, miss)
            for f in glob.glob(str(terrain.CACHE / "dem" / "*.npy")):   # DEM cache would fill the runner's disk
                if "far_full" not in f: os.remove(f)
        if not need: save(k, cards, miss)
        if stop: break
        nt += 1
    if stop: open(".more", "w").write("1")
    left = len(todo) - nt
    mins = (time.time() - t0) / 60
    return f"{nt} tiles ({ns} spots) researched this run in {mins:.0f} min; {len(ranked) - left} of {len(ranked)} tiles done, {left} left"
