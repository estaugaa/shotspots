"""Bird gatherings for the moments engine (roadmap 4.1 with 3.2): a public eBird hotspot where a congregating species was
just reported in numbers well above that hotspot's normal for the time of year.

Now:     eBird 'recent observations of a species' for the whole US (one request per species, last BACK days), public
         hotspots only, a count at least the species' MIN and reported in the last FRESH days.
Normal:  the same hotspot on BASE_DATES dates (this week -7, 0, +7 days) in each of the last BASE_YEARS years, from eBird's
         'historic observations on a date' for that location. A date with any report there is a visit; the species
         missing that day counts 0. Normal = the median over visits; at least MIN_VISITS visits or no call is made.
         Gathering = count >= RATIO x normal (and >= MIN).
Graded:  did the birds stay? The hotspot's reports on the moment's day and the 2 days after (same endpoint): seen if a
         visit reported at least half the called count; missed if visits reported fewer or none; ungraded if nobody
         reported from there. Shown in the app only once graded like the other kinds (moments.grade).
Every eBird day per location is cached in data/moments/birdhist/ (counts of the target species only), so a hotspot's
past years are fetched once. MEASURED (observer reports); the normal is MODELED from them.
Uses the EBIRD_KEY secret; without it nothing is called."""
import datetime as dt, json, math, statistics
from .common import http, read_json, iso, utcnow, secret, soft_fail, DATA

API = "https://api.ebird.org/v2"
# eBird species code: (name, plural, smallest count worth a trip). Species that gather in photogenic numbers.
SPECIES = {
    "baleag": ("Bald Eagle", "Bald Eagles", 25),
    "sancra": ("Sandhill Crane", "Sandhill Cranes", 400),
    "whocra": ("Whooping Crane", "Whooping Cranes", 15),
    "snogoo": ("Snow Goose", "Snow Geese", 2000),
    "rosgoo": ("Ross's Goose", "Ross's Geese", 1000),
    "gwfgoo": ("Greater White-fronted Goose", "Greater White-fronted Geese", 1000),
    "brant": ("Brant", "Brant", 1000),
    "tunswa": ("Tundra Swan", "Tundra Swans", 300),
    "truswa": ("Trumpeter Swan", "Trumpeter Swans", 100),
    "amwpel": ("American White Pelican", "American White Pelicans", 300),
    "rosspo1": ("Roseate Spoonbill", "Roseate Spoonbills", 60),
    "blkski": ("Black Skimmer", "Black Skimmers", 500),
}
BACK, FRESH = 7, 3
BASE_YEARS, BASE_DATES, MIN_VISITS, RATIO = 5, (-7, 0, 7), 4, 3.0
MAX_CALLS = 1500             # eBird requests per run for history (the rest waits for the next run; the cache keeps them)
MAX_CANDIDATES = 200         # biggest counts first
CACHE = DATA / "moments" / "birdhist"
STAY_FRAC, STAY_DAYS = 0.5, 3


class Budget:
    def __init__(self, n): self.n = n


def _key(): return secret("EBIRD_KEY")


def _get(path, params, key):
    return http(API + path, params=params, headers={"X-eBirdApiToken": key}, tries=2, timeout=60).json()


def day_counts(loc, date, key, cache, budget):
    """{species code: count} reported at the location on that date (target species only), {} = visited with none of
    them, None = no report that day. Cached; past dates never change much, so they are fetched once."""
    d = date.strftime("%Y-%m-%d"); c = cache.setdefault(loc, {})
    if d in c: return c[d]
    if budget.n <= 0: raise LookupError("budget")
    budget.n -= 1
    rows = _get(f"/data/obs/{loc}/historic/{date.year}/{date.month}/{date.day}", {"rank": "create", "detail": "simple", "cat": "species"}, key)
    if not rows: v = None
    else:
        v = {}
        for o in rows:
            if o.get("locId", loc) != loc or o.get("speciesCode") not in SPECIES: continue
            v[o["speciesCode"]] = max(v.get(o["speciesCode"], 0), int(o.get("howMany") or 0))
    if (dt.date.today() - date).days > 3: c[d] = v   # recent days may still get checklists
    return v


def normal_for(loc, code, today, key, cache, budget):
    """(median count, visits) for the species at the location around this date in past years."""
    vals = []
    for y in range(1, BASE_YEARS + 1):
        for off in BASE_DATES:
            try: base = today.replace(year=today.year - y) + dt.timedelta(days=off)
            except ValueError: base = today.replace(year=today.year - y, day=28) + dt.timedelta(days=off)
            v = day_counts(loc, base, key, cache, budget)
            if v is not None: vals.append(v.get(code, 0))
    return (statistics.median(vals) if vals else None), len(vals)


def _load_cache(locs):
    return {l: read_json(CACHE / f"{l}.json", {}) or {} for l in locs}


def _save_cache(cache):
    CACHE.mkdir(parents=True, exist_ok=True)
    for l, c in cache.items():
        if c: (CACHE / f"{l}.json").write_text(json.dumps(c, separators=(",", ":"), sort_keys=True))


def candidates(key, now):
    """Recent big counts at public hotspots: [(count, code, obs)] biggest first, one per species and hotspot."""
    out = {}
    for code, (_, _, mn) in SPECIES.items():
        try: rows = _get(f"/data/obs/US/recent/{code}", {"back": BACK, "hotspot": "true", "maxResults": 10000}, key)
        except Exception as e: soft_fail(f"birds: recent {code}", e); continue
        for o in rows:
            n = int(o.get("howMany") or 0)
            if n < mn or o.get("locationPrivate") or o.get("lat") is None: continue
            try: when = dt.datetime.strptime(o["obsDt"][:10], "%Y-%m-%d").date()
            except Exception: continue
            if (now.date() - when).days > FRESH: continue
            k = (code, o["locId"])
            if k not in out or n > out[k][0]: out[k] = (n, code, o)
    return sorted(out.values(), key=lambda x: -x[0] / SPECIES[x[1]][2])[:MAX_CANDIDATES]


def morning_after(now, lon):
    """08:00 local solar time on the next morning (the moment's time in the timeline)."""
    local = now + dt.timedelta(hours=lon / 15)
    d = (local + dt.timedelta(days=1)).date() if local.hour >= 8 else local.date()
    return dt.datetime(d.year, d.month, d.day, 8, tzinfo=dt.timezone.utc) - dt.timedelta(hours=lon / 15)


def tile_of(lat, lon):
    return f"{math.floor(lat)}_{math.floor(lon)}"


def moments(now=None):
    """Gathering moments by 1-degree tile. Returns ({tile: [moment]}, summary)."""
    key = _key()
    if not key: return {}, "birds: no EBIRD_KEY"
    now = now or utcnow(); today = now.date()
    cand = candidates(key, now)
    cache = _load_cache({o["locId"] for _, _, o in cand}); budget = Budget(MAX_CALLS)
    tiles, waiting, few, made = {}, 0, 0, 0
    for n, code, o in cand:
        try: med, visits = normal_for(o["locId"], code, today, key, cache, budget)
        except LookupError: waiting += 1; continue
        except Exception as e: soft_fail("birds: history", e); continue
        if visits < MIN_VISITS: few += 1; continue
        if n < RATIO * max(med, 1): continue
        name, plural, _ = SPECIES[code]
        t = morning_after(now, o["lng"])
        seen = o["obsDt"][:10]; age = (today - dt.date.fromisoformat(seen)).days
        usual = f"usually {med:g} this week" if med >= 1 else "usually none this week"
        tiles.setdefault(tile_of(o["lat"], o["lng"]), []).append({
            "kind": "birds", "t": iso(t), "spot": None, "loc": o["locId"], "species": code, "count": n, "normal": med, "visits": visits,
            "title": f"{name} gathering at {o['locName'][:70]} ({n:,} reported; {usual})",
            "detail": f"eBird report {seen}; normal = median of {visits} past-year visits within a week of this date. Gatherings move: check the latest before going",
            "url": f"https://ebird.org/hotspot/{o['locId']}", "lat": round(o["lat"], 4), "lon": round(o["lng"], 4),
            "grade": f"later eBird reports from the hotspot that day and the next {STAY_DAYS - 1}: at least half the count still there",
            "ev": "d", "conf": "medium" if age <= 1 else "low"})
        made += 1
    _save_cache(cache)
    return tiles, f"birds {made} of {len(cand)} big counts ({few} with too few past visits, {waiting} waiting for history)"


def check(r, key, cache, budget):
    """Grade one archived gathering: True/False, or a reason string when it can't be graded."""
    t = dt.datetime.fromisoformat(r["t"].replace("Z", "+00:00")); local = (t + dt.timedelta(hours=r["lon"] / 15)).date()
    visits = []
    for i in range(STAY_DAYS):
        try: v = day_counts(r["loc"], local + dt.timedelta(days=i), key, cache, budget)
        except LookupError: return "waiting for eBird history"
        if v is not None: visits.append(v.get(r["species"], 0))
    if not visits: return "no eBird report from there"
    return max(visits) >= STAY_FRAC * r["count"]


def grader():
    """A grading function for moments.grade(), sharing one cache and request budget across the run."""
    key = _key(); cache = {}; budget = Budget(MAX_CALLS)

    def g(r):
        if not key: return "no EBIRD_KEY"
        if r["loc"] not in cache: cache.update(_load_cache([r["loc"]]))
        try: return check(r, key, cache, budget)
        except Exception as e: soft_fail("birds: grading", e); return "eBird error"
    g.save = lambda: _save_cache(cache)
    return g
