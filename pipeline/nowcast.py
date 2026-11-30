"""0-3 h satellite nowcast (roadmap 2.3): cloud motion from consecutive GOES gap grids, and its grade against airports.

The gap grid (pipeline/goes.py, feed/goes_grid.json) holds, per 0.25-degree cell, the tenth covered by cloud topping out
below 4 km (blocks low sun: d9) and by cloud topping out at 6 km or higher (cirrus/high cloud, a colour canvas: h9).
Motion: each 16 x 16 cell block (4 degrees) of the low grid is matched against the previous scan shifted by up to
MAXS cells either way; the best shift (if clearly better than none, on a block with some cloud edges) gives a vector
in cells per hour. A nowcast for lead L hours samples the current grid upstream, at position - v * L.
Grade (MEASURED truth): every airport report in feed/obsnow (broken or overcast below 6,500 ft = blocked) is compared
with grids made 1, 2 and 3 h earlier: persistence (the old grid as it was) and advection (moved by its vectors).
Brier scores accumulate in data/nowcast/skill.json; the grid says "advect": true only when advection beats
persistence at every lead on >= MIN_N reports each, and only then does the app sample upstream.
Webcams aren't used for this grade yet: camtruth measures colour, not where the cloud is."""
import datetime as dt, json, math
import numpy as np
from .common import soft_fail, FEED, DATA, utcnow, iso

DIR = DATA / "nowcast"
BS, MAXS = 16, 3
MIN_N = 2000
LEADS = (1, 2, 3)
KEEP_H = 4


# ---------- pure helpers ----------
def grid_array(d9, nx, ny):
    return np.frombuffer(d9.encode(), np.uint8).reshape(ny, nx).astype(np.int8) - 48


def motion(prev, cur, hours, bs=BS, maxs=MAXS):
    """Per block (by, bx): (dx, dy) in cells per hour (x east, y south), or None. prev/cur: 2-D arrays of tenths."""
    ny, nx = cur.shape
    pp = np.pad(prev.astype(float), maxs, mode="edge")   # so edge blocks can look past the grid's border
    out = []
    for by in range(0, ny // bs):
        row = []
        for bx in range(0, nx // bs):
            y0, x0 = by * bs, bx * bs
            c = cur[y0:y0 + bs, x0:x0 + bs].astype(float)
            frac = (c >= 5).mean()
            if not 0.1 <= frac <= 0.9 or c.std() < 1.5:
                row.append(None); continue
            best, err0 = None, None
            for dy in range(-maxs, maxs + 1):
                for dx in range(-maxs, maxs + 1):
                    ys, xs = y0 - dy + maxs, x0 - dx + maxs   # cloud now at (y, x) was at (y - dy, x - dx)
                    e = np.abs(pp[ys:ys + bs, xs:xs + bs] - c).mean()
                    if dx == 0 and dy == 0: err0 = e
                    if best is None or e < best[0]: best = (e, dx, dy)
            if best is None or err0 is None or best[0] > 0.85 * err0:   # no shift clearly better than none: unknown
                row.append(None); continue
            row.append([round(best[1] / hours, 2), round(best[2] / hours, 2)])
        out.append(row)
    return out


def sample(arr, G, lat, lon, mv=None, lead_h=0.0):
    """Tenths at a point, optionally moved: the value upstream (position - v * lead) when mv is given."""
    x, y = (lon - G["w"]) / G["d"], (G["n"] - lat) / G["d"]
    if mv is not None and lead_h:
        by, bx = int(y // BS), int(x // BS)
        v = mv[by][bx] if 0 <= by < len(mv) and 0 <= bx < len(mv[by]) else None
        if v:
            x, y = x - v[0] * lead_h, y - v[1] * lead_h
    xi, yi = int(math.floor(x)), int(math.floor(y))
    if xi < 0 or yi < 0 or yi >= arr.shape[0] or xi >= arr.shape[1]:
        return None
    return int(arr[yi, xi])


def parse_t(s):
    """GOES time_coverage_end ("2026-11-30T17:46:17.7Z") or an ISO time -> aware UTC datetime."""
    t = dt.datetime.fromisoformat(s.rstrip("Z").split(".")[0].replace("+00:00", ""))
    return t.replace(tzinfo=dt.timezone.utc)


def observed_blocked(low_pct):
    return 1 if low_pct is not None and low_pct >= 60 else 0


def verdict(skill):
    ok = all(skill.get(str(L), {}).get("n", 0) >= MIN_N and skill[str(L)]["brier_advect"] < skill[str(L)]["brier_persist"] for L in LEADS)
    return bool(ok)


# ---------- with the GOES job ----------
def _read(p, default):
    try:
        return json.loads(p.read_text())
    except FileNotFoundError:
        return default
    except Exception as e:
        soft_fail(f"nowcast: {p.name} unreadable", e)
        return default


def update(G, d9, obs_iso):
    """Called by goes.run with the new low grid. Returns extra fields for goes_grid.json (mv, skill, advect)."""
    DIR.mkdir(parents=True, exist_ok=True)
    gdir = DIR / "grids"
    gdir.mkdir(exist_ok=True)
    geo = {k: G[k] for k in ("w", "n", "d")} | {"nx": G["nx"], "ny": G["ny"]}
    cur = grid_array(d9, G["nx"], G["ny"])
    t_cur = parse_t(obs_iso) if obs_iso else utcnow()
    # motion from the most recent earlier grid of the same shape, 10-90 min old
    past = sorted(gdir.glob("*.json"))
    mv = None
    for p in reversed(past):
        g = _read(p, {})
        if g.get("geo") != geo: continue
        h = (t_cur - dt.datetime.fromisoformat(g["obs"])).total_seconds() / 3600
        if 1 / 6 <= h <= 1.5:
            mv = motion(grid_array(g["d9"], G["nx"], G["ny"]), cur, h)
        break
    stamp = t_cur.strftime("%Y%m%dT%H%M")
    (gdir / f"{stamp}.json").write_text(json.dumps({"obs": t_cur.isoformat(), "geo": geo, "d9": d9, "mv": mv}, separators=(",", ":")))
    for p in past:   # keep the last few hours
        if p.stem < (t_cur - dt.timedelta(hours=KEEP_H)).strftime("%Y%m%dT%H%M"): p.unlink()
    skill = grade(gdir, geo)
    return {"mv": mv, "mv_block": BS, "skill": skill, "advect": verdict(skill)}


def grade(gdir, geo):
    """Score older grids against airport reports made 1-3 h after them (once per station report per grid)."""
    sk_path = DIR / "skill.json"
    S = _read(sk_path, {"seen": [], "leads": {}})
    seen = set(S.get("seen", []))
    rows = []
    for p in (FEED / "obsnow").glob("*.json"):
        rows += _read(p, {}).get("s", [])
    grids = []
    for p in sorted(gdir.glob("*.json")):
        g = _read(p, {})
        if g.get("geo") == geo:
            grids.append((dt.datetime.fromisoformat(g["obs"]), grid_array(g["d9"], geo["nx"], geo["ny"]), g.get("mv"), p.stem))
    G = {"w": geo["w"], "n": geo["n"], "d": geo["d"]}
    for sid, lat, lon, t_obs, low, mid, cover, wx in rows:
        try:
            to = dt.datetime.fromtimestamp(int(t_obs), dt.timezone.utc)
        except (TypeError, ValueError):
            continue
        y = observed_blocked(low)
        for tg, arr, mv, stem in grids:
            lead = (to - tg).total_seconds() / 3600
            L = next((L for L in LEADS if abs(lead - L) <= 0.5), None)
            key = f"{sid}|{t_obs}|{stem}"
            if L is None or key in seen: continue
            pp, pa = sample(arr, G, lat, lon), sample(arr, G, lat, lon, mv, lead)
            if pp is None or pa is None: continue
            seen.add(key)
            s = S["leads"].setdefault(str(L), {"n": 0, "sp": 0.0, "sa": 0.0, "moved": 0})
            s["n"] += 1
            s["sp"] += (pp / 10 - y) ** 2
            s["sa"] += (pa / 10 - y) ** 2
            s["moved"] += int(pa != pp)
    stems = {stem for *_, stem in grids}
    S["seen"] = sorted(k for k in seen if k.rsplit("|", 1)[1] in stems)   # forget grids that have aged out
    sk_path.write_text(json.dumps(S, separators=(",", ":")))
    return {L: {"n": s["n"], "brier_persist": round(s["sp"] / s["n"], 4), "brier_advect": round(s["sa"] / s["n"], 4), "moved": s["moved"]}
            for L, s in sorted(S["leads"].items()) if s["n"]}
