"""Boat-only spots: starter spots on an island with no drivable road (roadmap 7.7 / 7.10).

The app's road times come from OSRM, which routes to the nearest road: Baker Island Light, Bear Island Light and Egg Rock
Light (Acadia) read as 8-20 min drives and led the Dec 23 sunrise list; testers saw the same at Boca Chita (Biscayne).
For every starter tile: OpenStreetMap islands (place=island/islet) that hold a spot; an island with no drivable road
(residential and up, incl. unclassified) makes its spots boat-only. Islands with a road are left alone (Mount Desert
Island has roads and a bridge; ferry-only islands with roads are not caught). Big islands are checked through Overpass's
area of the island (Isle Royale, Santa Cruz Island: no roads); if Overpass has no area for one, it is left alone.

Writes feed/boatonly.json {"gen", "spots": {id: island name}, "tiles_done", "tiles"}; state in data/boatonly_state.json.
Each run has a time budget and queues the next (.more) until every tile is done; re-run monthly (tools/scheduler.py).
    python -m pipeline boatonly
"""
import json, time
from .common import FEED, DATA, read_json, write_json, log, iso, utcnow, soft_fail
from .seed import _overpass

STATE = DATA / "boatonly_state.json"
BUDGET = 35 * 60
ROADS = "^(motorway|trunk|primary|secondary|tertiary|unclassified|residential)(_link)?$"
ANY = "^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|service|track|living_street)(_link)?$"
VERSION = 2   # v2 (Dec 24): a road of any kind crossing the shoreline (bridge, causeway) means reachable: Castle Island
              # (Boston), Whiskey Island (Cleveland), Hermit Island (ME) have only service/campground roads
BIG = 0.09   # deg^2 of island bounding box above which roads are counted through Overpass's area, not fetched


def _rings(el):
    """Edges of an island outline as lists of (lat, lon); relations: all outer members (even-odd over them is fine)."""
    if el["type"] == "way":
        return [[(p["lat"], p["lon"]) for p in el.get("geometry") or []]]
    return [[(p["lat"], p["lon"]) for p in m.get("geometry") or []] for m in el.get("members") or [] if m.get("role") in ("outer", "") and m.get("geometry")]


def _inside(rings, la, lo):
    c = False
    for r in rings:
        for (a1, o1), (a2, o2) in zip(r, r[1:] + r[:1]):
            if (o1 > lo) != (o2 > lo) and la < (a2 - a1) * (lo - o1) / ((o2 - o1) or 1e-12) + a1:
                c = not c
    return c


def _bbox(rings):
    pts = [p for r in rings for p in r]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def _has_road(el, rings, bb):
    s, w, n, e = bb
    if (n - s) * (e - w) > BIG:
        aid = (2400000000 if el["type"] == "way" else 3600000000) + el["id"]
        res = _overpass(f'[out:json][timeout:120];area(id:{aid})->.a;way[highway~"{ROADS}"](area.a);out count;')
        cnt = [x for x in res if x.get("type") == "count"]
        if not cnt:
            return True   # no area for this island in Overpass: can't tell, leave it alone
        return int(cnt[0]["tags"].get("ways", 0)) > 0
    res = _overpass(f'[out:json][timeout:120];way[highway~"{ROADS}"]({s},{w},{n},{e});out center;')
    return any(_inside(rings, x["center"]["lat"], x["center"]["lon"]) for x in res if x.get("center"))


def run():
    idx = read_json(FEED / "seed" / "index.json", {"tiles": {}})
    st = read_json(STATE, {"done": [], "spots": {}})
    if st.get("v") != VERSION:   # rule changed: redo every tile
        st = {"done": [], "spots": {}, "v": VERSION}
    done, found = set(st["done"]), dict(st["spots"])
    todo = [k for k in idx["tiles"] if k not in done]
    if not todo:   # a full pass is done: start a fresh one 30 days after it finished (islands and spots change)
        if time.time() - st.get("finished", 0) < 30 * 86400:
            log.info("boatonly: full pass done %s, next in 30 days", time.strftime("%Y-%m-%d", time.gmtime(st.get("finished", 0))))
            return found
        done, todo = set(), list(idx["tiles"])
    finished = st.get("finished", 0)
    # coast first: tiles with the most coast/lighthouse/beach spots (where boat-only spots are) get done in the first runs
    def coast(k):
        try: return -sum(1 for x in read_json(FEED / "seed" / f"{k}.json", {"spots": []})["spots"] if x.get("kind") in ("lighthouse", "beach") or "coast" in (x.get("cats") or []))
        except Exception: return 0
    todo.sort(key=coast)
    t0 = time.time()
    for k in todo:
        if time.time() - t0 > BUDGET:
            open(".more", "w").write("1"); break
        sp = read_json(FEED / "seed" / f"{k}.json", {"spots": []})["spots"]
        try:
            la0, lo0 = (int(x) for x in k.split("_"))
            s, w, n, e = la0, lo0, la0 + 1, lo0 + 1
            if sp:
                isl = _overpass(f'[out:json][timeout:180];(way[place~"^(island|islet)$"]({s},{w},{n},{e});relation[place~"^(island|islet)$"]({s},{w},{n},{e}););out geom;')
                shapes = []
                for el in isl:
                    rings = [r for r in _rings(el) if len(r) >= 3]
                    if rings:
                        bb = _bbox(rings); shapes.append((((bb[2] - bb[0]) * (bb[3] - bb[1])), el, rings, bb))
                shapes.sort(key=lambda x: x[0])   # smallest island first: an islet inside a bay of a bigger island
                hits = {}
                for x in sp:
                    hit = next((sh for sh in shapes if sh[3][0] <= x["lat"] <= sh[3][2] and sh[3][1] <= x["lon"] <= sh[3][3] and _inside(sh[2], x["lat"], x["lon"])), None)
                    if hit:
                        hits.setdefault((hit[1]["type"], hit[1]["id"]), (hit, []))[1].append(x)
                # small islands: one road query for all of them (a coast tile can hold hundreds of islets); big: area count
                small = [h for h, _ in hits.values() if h[0] <= BIG]
                roads = []
                if small:
                    q = "".join(f'way[highway~"{ANY}"]({h[3][0]},{h[3][1]},{h[3][2]},{h[3][3]});' for h in small[:400])
                    roads = [((r.get("tags") or {}).get("highway", ""), [(p["lat"], p["lon"]) for p in r["geometry"]]) for r in _overpass(f"[out:json][timeout:180];({q});out geom;") if r.get("geometry")]
                import re as _re
                main = _re.compile(ROADS)
                def reachable(h):
                    s_, w_, n_, e_ = h[3]
                    for hw, pts in roads:
                        if not any(s_ <= a <= n_ and w_ <= b <= e_ for a, b in pts):
                            continue
                        ins = [_inside(h[2], a, b) for a, b in pts]
                        if any(ins) and (not all(ins) or main.match(hw)):   # crosses the shore, or a proper road on it
                            return True
                    return False
                for key, (h, xs) in hits.items():
                    if h[0] <= BIG:
                        has = reachable(h)
                    else:
                        has = _has_road(h[1], h[2], h[3])
                    if not has:
                        for x in xs:
                            found[x["id"]] = (h[1].get("tags") or {}).get("name") or "an island"
            done.add(k)
        except Exception as e:
            soft_fail(f"boatonly tile {k}", e)
        write_json("boatonly.json", {"gen": iso(utcnow()), "spots": found, "tiles_done": len(done), "tiles": len(idx["tiles"])})
        STATE.write_text(json.dumps({"done": sorted(done), "spots": found, "finished": finished, "v": VERSION}))
    else:
        finished = time.time(); STATE.write_text(json.dumps({"done": sorted(done), "spots": found, "finished": finished, "v": VERSION}))
        log.info("boatonly: all %d tiles done", len(done))
    log.info("boatonly: %d boat-only spots after %d/%d tiles", len(found), len(done), len(idx["tiles"]))
    for i, (sid, nm) in enumerate(found.items()):
        if i < 25: log.info("  %s on %s", sid, nm)
    return found
