"""Historical training set #2 (MODELED forecasts): HRRR cloud layers 12-40 h ahead at every airport sunrise and sunset
since March 2024, from NOAA's HRRR archive on AWS (noaa-hrrr-bdp-pds, public). The previous-runs archive (histfc.py)
has total cloud only; this gives low / mid / high cloud at real lead times, for the low-deck probability and the layer
blend. Paired later with airport truth (histfc.py, same events) and GOES truth (goeshist.py).

For each date D the 12 UTC run of D-1 is read (forecasts out to 48 h): only the four cloud fields of each needed forecast
hour are downloaded, by byte range from the .idx (LCDC low, MCDC middle, HCDC high, TCDC entire atmosphere, ~0.6 MB
each), and decoded with ecCodes (installed for this job only: libeccodes + the eccodes package, job.yml). Values are the
nearest grid point (3 km) to each airport.
Output: data/hist/hrrr/<YYYY-MM>.csv.gz (date, sid, kind, lead, low, mid, high, tcc). Chains itself (.more) until it has
reached the end date; ~25 MB a day of downloads.

    python -m pipeline hrrrhist
"""
import csv, gzip, json, re, time, datetime as dt
from .common import http, soft_fail, log, utcnow, DATA
from .sunlite import sun_times
from .histfc import stations, START

B = "https://noaa-hrrr-bdp-pds.s3.amazonaws.com"
OUT = DATA / "hist" / "hrrr"
STATE = DATA / "hist" / "hrrrhist_state.json"
FIELDS = {"LCDC:low cloud layer": "low", "MCDC:middle cloud layer": "mid", "HCDC:high cloud layer": "high", "TCDC:entire atmosphere": "tcc"}
COLS = ["date", "sid", "kind", "lead", "low", "mid", "high", "tcc"]
BUDGET_MIN = 300


def events(st, day):
    """(sid, kind, valid hour as datetime) for every sunrise/sunset on a date (UTC)."""
    out = []
    for sid, (lat, lon) in st.items():
        for kind, t in zip(("sunrise", "sunset"), sun_times(lat, lon, day) or (None, None)):
            if t:
                out.append((sid, kind, (t + dt.timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)))
    return out


def _ranges(idx_text):
    """{field: (start, end)} byte ranges for the wanted messages."""
    lines = [l.split(":") for l in idx_text.strip().splitlines()]
    out = {}
    for i, p in enumerate(lines):
        key = f"{p[3]}:{p[4]}"
        if key in FIELDS:
            end = int(lines[i + 1][1]) - 1 if i + 1 < len(lines) else ""
            out[FIELDS[key]] = (int(p[1]), end)
    return out


class Grid:
    def __init__(self):
        self.ix = None

    def values(self, msg, st):
        import eccodes, numpy as np
        h = eccodes.codes_new_from_message(msg)
        try:
            if self.ix is None:   # grid is fixed: find each airport's nearest point once
                la = eccodes.codes_get_array(h, "latitudes"); lo = eccodes.codes_get_array(h, "longitudes")
                lo = np.where(lo > 180, lo - 360, lo); self.ix = {}
                for sid, (a, b) in st.items():
                    d = (la - a) ** 2 + ((lo - b) * np.cos(np.radians(a))) ** 2; i = int(d.argmin())
                    self.ix[sid] = i if d[i] < 0.05 ** 2 else None
            v = eccodes.codes_get_values(h)
            return {sid: (None if i is None else round(float(v[i]))) for sid, i in self.ix.items()}
        finally:
            eccodes.codes_release(h)


def _write(month, rows):
    OUT.mkdir(parents=True, exist_ok=True); p = OUT / f"{month}.csv.gz"; old = []
    if p.exists():
        old = list(csv.DictReader(gzip.open(p, "rt")))
    seen = {(r["date"], r["sid"], r["kind"]) for r in rows}
    old = [r for r in old if (r["date"], r["sid"], r["kind"]) not in seen]
    with gzip.open(p, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS); w.writeheader(); w.writerows(old + rows)


def run():
    t0 = time.time(); left = lambda: BUDGET_MIN - (time.time() - t0) / 60
    st = stations()
    try:
        state = json.load(open(STATE))
    except Exception:
        state = {}
    day = dt.date.fromisoformat(state["next"]) if state.get("next") else START
    end = utcnow().date() - dt.timedelta(days=3)
    grid, buf, days = Grid(), {}, 0
    while day <= end and left() > 15:
        run_t = dt.datetime.combine(day - dt.timedelta(days=1), dt.time(12), dt.timezone.utc)
        ev = events(st, day); by_lead = {}
        for sid, kind, valid in ev:
            lead = int((valid - run_t).total_seconds() // 3600)
            if 12 <= lead <= 48:
                by_lead.setdefault(lead, []).append((sid, kind))
        rows = {}
        try:
            for lead, who in sorted(by_lead.items()):
                base = f"{B}/hrrr.{run_t:%Y%m%d}/conus/hrrr.t12z.wrfsfcf{lead:02d}.grib2"
                rg = _ranges(http(base + ".idx", timeout=60).text)
                vals = {}
                for name, (a, b) in rg.items():
                    msg = http(base, headers={"Range": f"bytes={a}-{b}"}, timeout=120).content
                    vals[name] = grid.values(msg, st)
                for sid, kind in who:
                    rows[(sid, kind)] = {"date": str(day), "sid": sid, "kind": kind, "lead": lead,
                                         **{n: vals.get(n, {}).get(sid) for n in ("low", "mid", "high", "tcc")}}
        except Exception as e:
            soft_fail("hrrrhist: day", e)   # a missing run: skip the day, keep going
        buf.setdefault(day.strftime("%Y-%m"), []).extend(rows.values())
        day += dt.timedelta(days=1); days += 1
        if day.day == 1 or day > end or left() <= 15:
            for m, rs in buf.items():
                _write(m, rs)
            buf = {}
            STATE.parent.mkdir(parents=True, exist_ok=True)
            json.dump({"next": str(day), "end": str(end), "stations": len(st)}, open(STATE, "w"))
    for m, rs in buf.items():
        _write(m, rs)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"next": str(day), "end": str(end), "stations": len(st)}, open(STATE, "w"))
    if day <= end:
        open(".more", "w").write("1")
    return f"{days} days added this run, up to {day - dt.timedelta(days=1)}; {'more to do' if day <= end else 'complete'} ({len(st)} airports)"
